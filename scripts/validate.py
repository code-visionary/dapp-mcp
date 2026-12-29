#!/usr/bin/env python3
"""Validate all d. App MCP manifests, canonical SKILL.md files, tool parity,
branding/leak guardrails, and the deterministic OpenAI Plugin ZIP package.

Uses only the Python 3 standard library.
"""

from __future__ import annotations

import importlib.util
import json
import re
import struct
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

CANONICAL_MCP_URL = "https://mcp.vaidapp.com.br/v1/mcp"
PRELUDE_ORIGIN = "https://session.vaidapp.com.br"
EXPECTED_SCOPES = ["mcp:read", "mcp:write"]
EXPECTED_TOOL_COUNT = 18
EXPECTED_PROMPT_COUNT = 3
REQUIRED_SKILLS = (
    "order-from-dapp",
    "track-orders-and-agenda",
    "reorder-favorites",
)

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")
SKILL_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9]|-(?!-))*[a-z0-9]$|^[a-z0-9]$")
PLUGIN_NAME_RE = re.compile(r"^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$")
BACKTICK_TOKEN_RE = re.compile(r"`([a-z][a-z0-9_]{2,})`")
INVOCATION_RE = re.compile(
    r"\b(?:call|calling|via|using|invoke|invoking|run|running)\s+`([a-z][a-z0-9_]+)`",
    re.IGNORECASE,
)
TOOL_VERB_RE = re.compile(
    r"^(?:list|search|get|add|update|set|delete|remove|create|cancel|checkout|pay|book|reserve|confirm|submit|place|track|reorder|fetch|find)_[a-z0-9_]+$"
)

ALLOWED_FRONTMATTER_KEYS = {
    "name",
    "description",
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
}

AGENT_PLUGIN_100_TOP_KEYS = {
    "$schema",
    "name",
    "version",
    "description",
    "author",
    "homepage",
    "repository",
    "license",
    "keywords",
    "extensions",
}
AGENT_PLUGIN_AUTHOR_KEYS = {"name", "email", "url"}
AGENT_MCP_100_TOP_KEYS = {"$schema", "mcpServers"}
AGENT_MCP_100_HTTP_SERVER_KEYS = {"type", "url", "headers", "extensions"}

# Known non-tool snake_case field/argument/enum identifiers from dapp-api's
# internal/infra/mcp/models/*.go that legitimately start with tool-like verbs.
KNOWN_NON_TOOL_IDENTIFIERS = {
    "add_on_ids",
    "add_ons",
    "booking_at_hub",
    "booking_fee",
    "booking_methods",
    "booking_windows",
    "checkout_mode",
    "checkout_url",
    "payment_fee",
    "payment_id",
    "payment_status",
    "pay_link",
    "payable_until",
    "sales_rep_pickup",
    "sales_rep_code",
}

STAGING_AND_INTERNAL_PATTERNS = (
    ("staging domain dgas.app", re.compile(r"dgas\.app", re.IGNORECASE)),
    ("staging Prelude app id c7v3jpt", re.compile(r"\bc7v3jpt\b", re.IGNORECASE)),
    ("loopback host localhost", re.compile(r"localhost", re.IGNORECASE)),
    ("loopback IP 127.0.0.1", re.compile(r"127\.0\.0\.1")),
    ("raw Cloud Run URL .run.app", re.compile(r"\.run\.app", re.IGNORECASE)),
    ("staging keyword in production manifest", re.compile(r"\bstaging\b", re.IGNORECASE)),
)

SECRET_PATTERNS = (
    ("STRIPE_SECRET_KEY", re.compile(r"STRIPE_SECRET_KEY")),
    ("Stripe API key", re.compile(r"sk_(?:live|test)_[A-Za-z0-9]+")),
    ("Hardcoded Bearer token", re.compile(r"Bearer\s+[A-Za-z0-9._\-]{10,}")),
    ("PRELUDE_API_KEY", re.compile(r"PRELUDE_API_KEY")),
    ("ABACATEPAY_API_KEY", re.compile(r"ABACATEPAY_API_KEY")),
    ("INTER_CLIENT_SECRET", re.compile(r"INTER_CLIENT_SECRET")),
    ("PEM private key", re.compile(r"BEGIN [A-Z ]*PRIVATE KEY")),
)

UNSPACED_BRAND_RE = re.compile(r"(?<![A-Za-z0-9/`'\"_-])d\.App(?![A-Za-z0-9])")


def load_json(path: Path, errors: list[str]) -> dict | None:
    if not path.is_file():
        errors.append(f"Missing required file: {path.relative_to(REPO_ROOT)}")
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"Invalid JSON in {path.relative_to(REPO_ROOT)}: {exc}")
        return None
    if not isinstance(data, dict):
        errors.append(f"Top-level JSON must be an object in {path.relative_to(REPO_ROOT)}")
        return None
    return data


def levenshtein(a: str, b: str) -> int:
    if a == b:
        return 0
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = 0 if ca == cb else 1
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def parse_frontmatter(text: str, rel_path: str, errors: list[str]) -> tuple[dict, str]:
    """Parse minimal strict YAML frontmatter (scalars and 1-level string maps)."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        errors.append(f"{rel_path}: missing opening YAML frontmatter delimiter '---'")
        return {}, text

    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        errors.append(f"{rel_path}: missing closing YAML frontmatter delimiter '---'")
        return {}, text

    fm_lines = lines[1:end_idx]
    body = "\n".join(lines[end_idx + 1 :])
    data: dict[str, object] = {}
    current_map_key: str | None = None

    for lineno, raw in enumerate(fm_lines, start=2):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if raw.startswith("  "):
            if current_map_key is None:
                errors.append(f"{rel_path}:{lineno}: unexpected indentation in frontmatter")
                continue
            nested = raw.strip()
            if ":" not in nested:
                errors.append(f"{rel_path}:{lineno}: invalid nested YAML entry {raw!r}")
                continue
            k, v = nested.split(":", 1)
            k = k.strip()
            v = strip_yaml_quotes(v.strip())
            target = data[current_map_key]
            assert isinstance(target, dict)
            target[k] = v
        else:
            current_map_key = None
            if ":" not in raw:
                errors.append(f"{rel_path}:{lineno}: invalid YAML line {raw!r}")
                continue
            k, v = raw.split(":", 1)
            k = k.strip()
            v_str = v.strip()
            if v_str == "":
                data[k] = {}
                current_map_key = k
            else:
                data[k] = strip_yaml_quotes(v_str)

    return data, body


def strip_yaml_quotes(val: str) -> str:
    if len(val) >= 2 and ((val[0] == '"' and val[-1] == '"') or (val[0] == "'" and val[-1] == "'")):
        return val[1:-1]
    return val


def validate_tools_manifest(errors: list[str]) -> tuple[set[str], set[str]]:
    path = REPO_ROOT / "manifest" / "tools.json"
    data = load_json(path, errors)
    if not data:
        return set(), set()

    if data.get("canonical_endpoint") != CANONICAL_MCP_URL:
        errors.append(f"manifest/tools.json canonical_endpoint must be {CANONICAL_MCP_URL}")

    tools = data.get("tools")
    prompts = data.get("prompts")
    if not isinstance(tools, list) or len(tools) != EXPECTED_TOOL_COUNT:
        errors.append(
            f"manifest/tools.json must list exactly {EXPECTED_TOOL_COUNT} tools (got {len(tools) if isinstance(tools, list) else 'non-list'})"
        )
        return set(), set()
    if not isinstance(prompts, list) or len(prompts) != EXPECTED_PROMPT_COUNT:
        errors.append(
            f"manifest/tools.json must list exactly {EXPECTED_PROMPT_COUNT} prompts"
        )

    tool_names: set[str] = set()
    arg_names: set[str] = set()
    destructive_tools: list[str] = []
    open_world_tools: list[str] = []

    for entry in tools:
        if not isinstance(entry, dict):
            errors.append("manifest/tools.json contains non-object tool entry")
            continue
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            errors.append("manifest/tools.json tool missing name")
            continue
        if name in tool_names:
            errors.append(f"manifest/tools.json duplicate tool name: {name}")
        tool_names.add(name)

        ann = entry.get("annotations")
        if not isinstance(ann, dict):
            errors.append(f"manifest/tools.json tool {name} missing annotations")
        else:
            for key in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
                if not isinstance(ann.get(key), bool):
                    errors.append(f"manifest/tools.json tool {name} annotation {key} must be bool")
            if ann.get("destructiveHint") is True:
                destructive_tools.append(name)
            if ann.get("openWorldHint") is True:
                open_world_tools.append(name)

        args = entry.get("arguments")
        if not isinstance(args, list) or not all(isinstance(a, str) and a for a in args):
            errors.append(f"manifest/tools.json tool {name} arguments must be a list of strings")
        else:
            arg_names.update(args)

    if destructive_tools != ["update_cart_item"]:
        errors.append(
            f"manifest/tools.json: only update_cart_item should set destructiveHint=true (got {destructive_tools})"
        )
    if open_world_tools != ["checkout_pix"]:
        errors.append(
            f"manifest/tools.json: only checkout_pix should set openWorldHint=true (got {open_world_tools})"
        )

    return tool_names, arg_names


def validate_claude_manifests(errors: list[str]) -> None:
    plugin = load_json(REPO_ROOT / ".claude-plugin" / "plugin.json", errors)
    if plugin:
        name = plugin.get("name")
        if not isinstance(name, str) or not SKILL_NAME_RE.match(name) or name.startswith("claude-"):
            errors.append(".claude-plugin/plugin.json: invalid plugin name")
        version = plugin.get("version")
        if not isinstance(version, str) or not SEMVER_RE.match(version):
            errors.append(".claude-plugin/plugin.json: version must be valid SemVer")
        if not isinstance(plugin.get("description"), str) or not plugin["description"].strip():
            errors.append(".claude-plugin/plugin.json: non-empty description is required")
        author = plugin.get("author")
        if not isinstance(author, dict) or not author.get("name"):
            errors.append(".claude-plugin/plugin.json: author object with name is required")
        if not isinstance(plugin.get("homepage"), str) or not plugin["homepage"].startswith("https://"):
            errors.append(".claude-plugin/plugin.json: HTTPS homepage is required")
        if not isinstance(plugin.get("repository"), str) or not plugin["repository"].startswith("https://"):
            errors.append(".claude-plugin/plugin.json: HTTPS repository URL is required")
        if not isinstance(plugin.get("license"), str) or not plugin["license"]:
            errors.append(".claude-plugin/plugin.json: license is required")

    mcp_cfg = load_json(REPO_ROOT / ".mcp.json", errors)
    if mcp_cfg:
        servers = mcp_cfg.get("mcpServers")
        if not isinstance(servers, dict) or "dapp" not in servers:
            errors.append(".mcp.json: must define mcpServers.dapp")
        else:
            dapp = servers["dapp"]
            if dapp.get("type") != "http":
                errors.append(".mcp.json: mcpServers.dapp.type must be 'http'")
            if dapp.get("url") != CANONICAL_MCP_URL:
                errors.append(f".mcp.json: mcpServers.dapp.url must be {CANONICAL_MCP_URL}")
            if "headers" in dapp:
                errors.append(".mcp.json: do not hardcode headers on OAuth-discovered MCP server")

    validate_claude_directory_subfolder(plugin, errors)


def validate_claude_directory_subfolder(root_plugin: dict | None, errors: list[str]) -> None:
    """Validate plugins/claude/ as a self-contained Claude Directory submission folder."""
    bundle_root = REPO_ROOT / "plugins" / "claude"
    if not bundle_root.is_dir():
        errors.append("Missing required Claude Directory subfolder: plugins/claude/")
        return

    allowed_files = {
        ".claude-plugin/plugin.json",
        ".claude-plugin/icon.png",
        ".mcp.json",
        "LICENSE",
        "README.md",
        *(f"skills/{skill}/SKILL.md" for skill in REQUIRED_SKILLS),
    }
    actual_files = {
        str(p.relative_to(bundle_root)).replace("\\", "/")
        for p in bundle_root.rglob("*")
        if p.is_file()
    }
    extra = sorted(actual_files - allowed_files)
    missing = sorted(allowed_files - actual_files)
    if extra:
        errors.append(
            f"plugins/claude/ contains files outside the Claude Directory allowlist: {extra}"
        )
    if missing:
        errors.append(f"plugins/claude/ is missing required files: {missing}")

    sub_plugin = load_json(bundle_root / ".claude-plugin" / "plugin.json", errors)
    if sub_plugin:
        if sub_plugin.get("icon") != ".claude-plugin/icon.png":
            errors.append(
                "plugins/claude/.claude-plugin/plugin.json: icon must be '.claude-plugin/icon.png'"
            )
        if root_plugin is not None:
            sub_without_icon = {k: v for k, v in sub_plugin.items() if k != "icon"}
            if sub_without_icon != root_plugin:
                errors.append(
                    "plugins/claude/.claude-plugin/plugin.json must match root .claude-plugin/plugin.json (except icon)"
                )

    byte_parity_pairs = [
        (REPO_ROOT / ".mcp.json", bundle_root / ".mcp.json"),
        (REPO_ROOT / "LICENSE", bundle_root / "LICENSE"),
        *(
            (REPO_ROOT / "skills" / skill / "SKILL.md", bundle_root / "skills" / skill / "SKILL.md")
            for skill in REQUIRED_SKILLS
        ),
    ]
    for src, dst in byte_parity_pairs:
        if src.is_file() and dst.is_file() and src.read_bytes() != dst.read_bytes():
            errors.append(
                f"{dst.relative_to(REPO_ROOT)} drifted from {src.relative_to(REPO_ROOT)}"
            )

    validate_png_icon(bundle_root / ".claude-plugin" / "icon.png", errors)


def validate_openai_agent_plugin_manifests(errors: list[str]) -> None:
    plugin = load_json(REPO_ROOT / "plugin.json", errors)
    if plugin:
        extra = set(plugin.keys()) - AGENT_PLUGIN_100_TOP_KEYS
        if extra:
            errors.append(
                f"plugin.json: unrecognized top-level keys for Agent Plugins 1.0.0: {sorted(extra)}"
            )
        if plugin.get("$schema") != "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json":
            errors.append("plugin.json: $schema must target Agent Plugins 1.0.0")
        name = plugin.get("name")
        if (
            not isinstance(name, str)
            or not (1 <= len(name) <= 64)
            or not PLUGIN_NAME_RE.match(name)
            or "--" in name
            or ".." in name
        ):
            errors.append("plugin.json: invalid Agent Plugins name")
        version = plugin.get("version")
        if not isinstance(version, str) or not SEMVER_RE.match(version):
            errors.append("plugin.json: version must be valid SemVer")
        author = plugin.get("author")
        if not isinstance(author, dict) or (set(author.keys()) - AGENT_PLUGIN_AUTHOR_KEYS):
            errors.append("plugin.json: author must only contain name, email, url")
        for url_field in ("homepage", "repository"):
            val = plugin.get(url_field)
            if not isinstance(val, str) or not val.startswith("https://"):
                errors.append(f"plugin.json: {url_field} must be an HTTPS URL")
        exts = plugin.get("extensions")
        if not isinstance(exts, dict) or not isinstance(exts.get("com.openai"), dict):
            errors.append("plugin.json: extensions['com.openai'] object is required")
        else:
            iface = exts["com.openai"].get("interface")
            if not isinstance(iface, dict):
                errors.append("plugin.json: extensions['com.openai'].interface is required")
            else:
                for req in (
                    "displayName",
                    "shortDescription",
                    "longDescription",
                    "developerName",
                    "category",
                    "capabilities",
                    "websiteURL",
                    "supportURL",
                    "privacyPolicyURL",
                    "termsOfServiceURL",
                    "logo",
                    "composerIcon",
                    "defaultPrompt",
                ):
                    if req not in iface or not iface[req]:
                        errors.append(f"plugin.json: extensions['com.openai'].interface.{req} is required")
                short_desc = iface.get("shortDescription")
                if isinstance(short_desc, str) and len(short_desc) > 30:
                    errors.append(
                        f"plugin.json: extensions['com.openai'].interface.shortDescription must be <= 30 chars (got {len(short_desc)})"
                    )
                valid_categories = {
                    "Productivity",
                    "Creativity",
                    "Developer Tools",
                    "Business & Operations",
                    "Data & Analytics",
                    "Communication",
                    "Education & Research",
                    "Security",
                    "Finance",
                    "Healthcare",
                    "Travel",
                    "Entertainment",
                    "Other",
                }
                if iface.get("category") not in valid_categories:
                    errors.append(
                        f"plugin.json: extensions['com.openai'].interface.category {iface.get('category')!r} is not a supported OpenAI directory category"
                    )
                review = exts["com.openai"].get("review") or {}
                test_cases = review.get("test_cases") or {}
                pos = test_cases.get("positive") or []
                neg = test_cases.get("negative") or []
                if len(pos) != 5:
                    errors.append(f"plugin.json: review.test_cases.positive must have exactly 5 entries (got {len(pos)})")
                if len(neg) != 3:
                    errors.append(f"plugin.json: review.test_cases.negative must have exactly 3 entries (got {len(neg)})")
                for asset_key in ("logo", "composerIcon"):
                    asset_val = iface.get(asset_key)
                    if isinstance(asset_val, str):
                        if not asset_val.startswith("./"):
                            errors.append(
                                f"plugin.json: extensions['com.openai'].interface.{asset_key} must be plugin-relative (start with './')"
                            )
                        elif not (REPO_ROOT / asset_val.removeprefix("./")).is_file():
                            errors.append(
                                f"plugin.json: extensions['com.openai'].interface.{asset_key} points to missing file {asset_val!r}"
                            )

    mcp_cfg = load_json(REPO_ROOT / "mcp.json", errors)
    if mcp_cfg:
        extra = set(mcp_cfg.keys()) - AGENT_MCP_100_TOP_KEYS
        if extra:
            errors.append(
                f"mcp.json: unrecognized top-level keys for Agent Plugins 1.0.0: {sorted(extra)}"
            )
        if mcp_cfg.get("$schema") != "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json":
            errors.append("mcp.json: $schema must target Agent Plugins 1.0.0")
        servers = mcp_cfg.get("mcpServers")
        if not isinstance(servers, dict) or "dapp" not in servers:
            errors.append("mcp.json: must define mcpServers.dapp")
        else:
            dapp = servers["dapp"]
            extra_srv = set(dapp.keys()) - AGENT_MCP_100_HTTP_SERVER_KEYS
            if extra_srv:
                errors.append(f"mcp.json: invalid keys in mcpServers.dapp: {sorted(extra_srv)}")
            if dapp.get("type") != "streamable-http":
                errors.append("mcp.json: mcpServers.dapp.type must be 'streamable-http'")
            if dapp.get("url") != CANONICAL_MCP_URL:
                errors.append(f"mcp.json: mcpServers.dapp.url must be {CANONICAL_MCP_URL}")
            if "headers" in dapp:
                errors.append("mcp.json: do not hardcode headers on OAuth MCP server")
            openai_ext = (dapp.get("extensions") or {}).get("com.openai")
            if not isinstance(openai_ext, dict) or not isinstance(openai_ext.get("auth"), dict):
                errors.append("mcp.json: extensions['com.openai'].auth is required")
            else:
                auth = openai_ext["auth"]
                if auth.get("type") != "mixed":
                    errors.append("mcp.json: extensions['com.openai'].auth.type must be 'mixed'")
                if not str(auth.get("authorizationUrl", "")).startswith(PRELUDE_ORIGIN + "/"):
                    errors.append(
                        f"mcp.json: authorizationUrl must live under {PRELUDE_ORIGIN}"
                    )
                if not str(auth.get("tokenUrl", "")).startswith(PRELUDE_ORIGIN + "/"):
                    errors.append(f"mcp.json: tokenUrl must live under {PRELUDE_ORIGIN}")
                if not str(auth.get("registrationUrl", "")).startswith(PRELUDE_ORIGIN + "/"):
                    errors.append(f"mcp.json: registrationUrl must live under {PRELUDE_ORIGIN}")
                if auth.get("defaultScopes") != EXPECTED_SCOPES:
                    errors.append(f"mcp.json: defaultScopes must equal {EXPECTED_SCOPES}")


def validate_gemini_manifest(errors: list[str]) -> None:
    cfg = load_json(REPO_ROOT / "gemini-extension.json", errors)
    if not cfg:
        return

    name = cfg.get("name")
    if not isinstance(name, str) or not SKILL_NAME_RE.match(name):
        errors.append("gemini-extension.json: invalid extension name")
    version = cfg.get("version")
    if not isinstance(version, str) or not SEMVER_RE.match(version):
        errors.append("gemini-extension.json: version must be valid SemVer")
    if not isinstance(cfg.get("description"), str) or not cfg["description"].strip():
        errors.append("gemini-extension.json: non-empty description is required")

    servers = cfg.get("mcpServers")
    if not isinstance(servers, dict) or "dapp" not in servers:
        errors.append("gemini-extension.json: must define mcpServers.dapp")
        return

    dapp = servers["dapp"]
    if dapp.get("httpUrl") != CANONICAL_MCP_URL:
        errors.append(f"gemini-extension.json: mcpServers.dapp.httpUrl must be {CANONICAL_MCP_URL}")
    if "url" in dapp:
        errors.append(
            "gemini-extension.json: use httpUrl (Streamable HTTP), not url (legacy SSE)"
        )
    if dapp.get("trust") is True:
        errors.append("gemini-extension.json: trust must not be set in extension manifests")
    oauth = dapp.get("oauth")
    if not isinstance(oauth, dict) or oauth.get("enabled") is not True:
        errors.append("gemini-extension.json: mcpServers.dapp.oauth.enabled must be true")
    elif oauth.get("scopes") != EXPECTED_SCOPES:
        errors.append(f"gemini-extension.json: mcpServers.dapp.oauth.scopes must equal {EXPECTED_SCOPES}")


def validate_skills(
    tool_names: set[str], arg_names: set[str], errors: list[str]
) -> None:
    skills_dir = REPO_ROOT / "skills"
    if not skills_dir.is_dir():
        errors.append("Missing skills/ directory")
        return

    discovered_dirs = sorted(
        p.name for p in skills_dir.iterdir() if p.is_dir() and not p.name.startswith(".")
    )
    for req in REQUIRED_SKILLS:
        if req not in discovered_dirs:
            errors.append(f"Missing required skill directory: skills/{req}")

    referenced_tools: set[str] = set()
    safe_non_tools = arg_names | KNOWN_NON_TOOL_IDENTIFIERS

    for skill_dir_name in discovered_dirs:
        skill_path = skills_dir / skill_dir_name / "SKILL.md"
        rel = str(skill_path.relative_to(REPO_ROOT))
        if not skill_path.is_file():
            errors.append(f"{rel}: missing SKILL.md")
            continue

        content = skill_path.read_text(encoding="utf-8")
        fm, body = parse_frontmatter(content, rel, errors)

        extra_fm = set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS
        if extra_fm:
            errors.append(f"{rel}: unrecognized Agent Skills frontmatter keys: {sorted(extra_fm)}")

        fm_name = fm.get("name")
        if not isinstance(fm_name, str) or fm_name != skill_dir_name:
            errors.append(f"{rel}: frontmatter name {fm_name!r} must match directory {skill_dir_name!r}")
        elif len(fm_name) > 64 or not SKILL_NAME_RE.match(fm_name):
            errors.append(f"{rel}: frontmatter name {fm_name!r} violates Agent Skills naming rules")

        desc = fm.get("description")
        if not isinstance(desc, str) or not desc.strip():
            errors.append(f"{rel}: frontmatter description must be non-empty")
        elif len(desc) > 1024:
            errors.append(f"{rel}: frontmatter description exceeds 1024 characters ({len(desc)})")

        meta = fm.get("metadata")
        if meta is not None:
            if not isinstance(meta, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in meta.items()
            ):
                errors.append(f"{rel}: frontmatter metadata must be a string-to-string map")

        if not body.strip():
            errors.append(f"{rel}: skill body must not be empty")

        # Tool parity & unknown/typo tool-name detection.
        for match in INVOCATION_RE.finditer(body):
            candidate = match.group(1)
            if candidate not in tool_names:
                errors.append(
                    f"{rel}: unknown tool referenced in invocation phrase: `{candidate}`"
                )

        for match in BACKTICK_TOKEN_RE.finditer(body):
            token = match.group(1)
            if token in tool_names:
                referenced_tools.add(token)
                continue
            if token in safe_non_tools:
                continue
            if TOOL_VERB_RE.match(token):
                errors.append(
                    f"{rel}: unrecognized tool-like identifier `{token}` (not in manifest/tools.json)"
                )
                continue
            # Catch close typos of any real tool name (edit distance <= 2).
            for real_tool in tool_names:
                if abs(len(token) - len(real_tool)) <= 2 and levenshtein(token, real_tool) <= 2:
                    errors.append(
                        f"{rel}: possible typo `{token}` near MCP tool `{real_tool}`"
                    )
                    break

    missing_coverage = sorted(tool_names - referenced_tools)
    if missing_coverage:
        errors.append(
            f"Canonical skills do not reference all 18 cmd/mcp tools; missing: {', '.join(missing_coverage)}"
        )


def validate_leaks_and_branding(errors: list[str]) -> None:
    prod_files = [
        REPO_ROOT / ".claude-plugin" / "plugin.json",
        REPO_ROOT / ".mcp.json",
        REPO_ROOT / "plugins" / "claude" / ".claude-plugin" / "plugin.json",
        REPO_ROOT / "plugins" / "claude" / ".mcp.json",
        REPO_ROOT / "plugins" / "claude" / "README.md",
        REPO_ROOT / "plugin.json",
        REPO_ROOT / "mcp.json",
        REPO_ROOT / "gemini-extension.json",
        REPO_ROOT / "manifest" / "tools.json",
    ]
    prod_files.extend(sorted((REPO_ROOT / "skills").glob("*/SKILL.md")))

    for path in prod_files:
        if not path.is_file():
            continue
        rel = str(path.relative_to(REPO_ROOT))
        text = path.read_text(encoding="utf-8")

        for label, pattern in STAGING_AND_INTERNAL_PATTERNS:
            if pattern.search(text):
                errors.append(f"{rel}: production file contains forbidden {label}")

        for label, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(f"{rel}: contains forbidden secret pattern ({label})")

        # Strip inline code spans before checking plain-text d. App brand spacing.
        plain = re.sub(r"`[^`]+`", "", text)
        if UNSPACED_BRAND_RE.search(plain):
            errors.append(
                f"{rel}: plain-text copy uses unspaced 'd.App' instead of 'd. App'"
            )

    readme = REPO_ROOT / "README.md"
    if not readme.is_file():
        errors.append("Missing README.md")
    else:
        readme_text = readme.read_text(encoding="utf-8")
        for label, pattern in SECRET_PATTERNS:
            if pattern.search(readme_text):
                errors.append(f"README.md: contains forbidden secret pattern ({label})")
        plain_readme = re.sub(r"```.*?```", "", readme_text, flags=re.DOTALL)
        plain_readme = re.sub(r"`[^`]+`", "", plain_readme)
        if UNSPACED_BRAND_RE.search(plain_readme):
            errors.append(
                "README.md: plain-text copy uses unspaced 'd.App' instead of 'd. App'"
            )
        for required_str in (
            CANONICAL_MCP_URL,
            "https://mcp.vaidapp.com.br/mcp",
            "https://session.vaidapp.com.br",
            "https://vaidapp.com.br/privacy",
            "https://vaidapp.com.br/termos-de-uso",
            "suporte@vaidapp.com.br",
        ):
            if required_str not in readme_text:
                errors.append(f"README.md: missing required reference {required_str!r}")


def validate_png_icon(icon_path: Path, errors: list[str]) -> None:
    rel = str(icon_path.relative_to(REPO_ROOT))
    if not icon_path.is_file():
        errors.append(f"Missing required plugin icon: {rel}")
        return
    data = icon_path.read_bytes()
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        errors.append(f"{rel} is not a valid PNG file")
        return
    width, height = struct.unpack(">II", data[16:24])
    if width != 512 or height != 512:
        errors.append(f"{rel} must be 512x512 pixels (got {width}x{height})")
    if len(data) > 2 * 1024 * 1024:
        errors.append(f"{rel} exceeds 2 MB limit")


def validate_icon(errors: list[str]) -> None:
    validate_png_icon(REPO_ROOT / "assets" / "icon.png", errors)


def validate_openai_zip_build(errors: list[str]) -> None:
    builder_path = REPO_ROOT / "scripts" / "build-openai-plugin-zip.py"
    spec = importlib.util.spec_from_file_location("build_openai_plugin_zip", builder_path)
    if spec is None or spec.loader is None:
        errors.append("Could not load scripts/build-openai-plugin-zip.py")
        return
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    zip_bytes = mod.build_zip_bytes(REPO_ROOT)
    zip_errors = mod.verify_zip_bytes(zip_bytes, REPO_ROOT)
    errors.extend(f"openai-zip: {err}" for err in zip_errors)


def main() -> int:
    errors: list[str] = []

    tool_names, arg_names = validate_tools_manifest(errors)
    validate_claude_manifests(errors)
    validate_openai_agent_plugin_manifests(errors)
    validate_gemini_manifest(errors)
    if tool_names:
        validate_skills(tool_names, arg_names, errors)
    validate_leaks_and_branding(errors)
    validate_icon(errors)
    validate_openai_zip_build(errors)

    if errors:
        print("Validation FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(
        f"Validation PASSED: {len(tool_names)} MCP tools verified across {len(REQUIRED_SKILLS)} skills, "
        "all Claude/OpenAI/Gemini manifests valid, zero leaks, deterministic OpenAI ZIP verified."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
