#!/usr/bin/env python3
"""Build and verify a deterministic OpenAI ChatGPT / Dots Agent Plugin ZIP.

Uses only the Python 3 standard library. Produces a bit-for-bit reproducible
archive rooted directly at the plugin package boundary:

  assets/icon.png
  mcp.json
  plugin.json
  skills/<skill-name>/SKILL.md
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import struct
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO_ROOT / "dist" / "dapp-mcp-openai-plugin.zip"
FIXED_ZIP_TIMESTAMP = (2026, 1, 1, 0, 0, 0)
CANONICAL_MCP_URL = "https://mcp.vaidapp.com.br/v1/mcp"
PLUGIN_SCHEMA_URL = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
MCP_SCHEMA_URL = "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json"

REQUIRED_SKILLS = (
    "order-from-dapp",
    "reorder-favorites",
    "track-orders-and-agenda",
)

FORBIDDEN_ZIP_PATTERNS = (
    re.compile(r"dgas\.app", re.IGNORECASE),
    re.compile(r"\bc7v3jpt\b", re.IGNORECASE),
    re.compile(r"localhost", re.IGNORECASE),
    re.compile(r"127\.0\.0\.1"),
    re.compile(r"\.run\.app", re.IGNORECASE),
    re.compile(r"STRIPE_SECRET_KEY"),
    re.compile(r"sk_(?:live|test)_[A-Za-z0-9]+"),
    re.compile(r"Bearer\s+[A-Za-z0-9._\-]{10,}"),
    re.compile(r"BEGIN [A-Z ]*PRIVATE KEY"),
)


def collect_package_files(repo_root: Path) -> list[tuple[str, Path]]:
    """Return sorted (archive_path, source_path) entries for the OpenAI ZIP."""
    entries: list[tuple[str, Path]] = []

    for filename in ("plugin.json", "mcp.json", "assets/icon.png"):
        src = repo_root / filename
        if not src.is_file():
            raise FileNotFoundError(f"Missing required package file: {src}")
        entries.append((filename, src))

    skills_dir = repo_root / "skills"
    if not skills_dir.is_dir():
        raise FileNotFoundError(f"Missing skills directory: {skills_dir}")

    for child in sorted(skills_dir.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or child.name.startswith("."):
            continue
        skill_md = child / "SKILL.md"
        if not skill_md.is_file():
            raise FileNotFoundError(f"Skill directory missing SKILL.md: {child}")
        rel = f"skills/{child.name}/SKILL.md"
        entries.append((rel, skill_md))

    entries.sort(key=lambda item: item[0])
    return entries


def build_zip_bytes(repo_root: Path) -> bytes:
    """Build the OpenAI Plugin ZIP in memory with fixed metadata for determinism."""
    entries = collect_package_files(repo_root)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname, src in entries:
            data = src.read_bytes()
            # Normalize CRLF -> LF on text files for cross-platform determinism.
            if not arcname.endswith(".png"):
                data = data.replace(b"\r\n", b"\n")
            info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3  # Unix
            info.external_attr = 0o644 << 16
            zf.writestr(info, data)
    return buf.getvalue()


def verify_zip_bytes(zip_bytes: bytes, repo_root: Path) -> list[str]:
    """Validate OpenAI Plugin ZIP structure, manifests, checklist, and determinism."""
    errors: list[str] = []

    # 1. Determinism check: second independent build must match byte-for-byte.
    second_bytes = build_zip_bytes(repo_root)
    if hashlib.sha256(zip_bytes).hexdigest() != hashlib.sha256(second_bytes).hexdigest():
        errors.append("ZIP build is not deterministic across consecutive runs")

    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        bad_member = zf.testzip()
        if bad_member is not None:
            errors.append(f"Corrupt ZIP entry detected: {bad_member}")

        names = zf.namelist()
        if names != sorted(names):
            errors.append("ZIP entries are not sorted deterministically")

        # Root layout check: no wrapping parent directory, no hidden/traversal entries.
        for name in names:
            if name.startswith("/") or ".." in Path(name).parts:
                errors.append(f"Unsafe ZIP path: {name}")
            if any(part.startswith(".") for part in Path(name).parts):
                errors.append(f"Hidden file/directory leaked into OpenAI ZIP: {name}")

        expected_core = {"plugin.json", "mcp.json", "assets/icon.png"} | {
            f"skills/{skill}/SKILL.md" for skill in REQUIRED_SKILLS
        }
        missing = sorted(expected_core - set(names))
        if missing:
            errors.append(f"Missing required entries in OpenAI ZIP: {', '.join(missing)}")

        extra = sorted(set(names) - expected_core)
        if extra:
            errors.append(f"Unexpected extra entries in OpenAI ZIP: {', '.join(extra)}")

        # Validate plugin.json inside ZIP.
        if "plugin.json" in names:
            try:
                plugin = json.loads(zf.read("plugin.json").decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Invalid plugin.json inside ZIP: {exc}")
                plugin = None
            if isinstance(plugin, dict):
                if plugin.get("$schema") != PLUGIN_SCHEMA_URL:
                    errors.append(f"plugin.json $schema must be {PLUGIN_SCHEMA_URL}")
                if not isinstance(plugin.get("extensions"), dict) or not isinstance(
                    plugin["extensions"].get("com.openai"), dict
                ):
                    errors.append("plugin.json must define extensions['com.openai']")
                else:
                    iface = plugin["extensions"]["com.openai"].get("interface") or {}
                    if not str(iface.get("privacyPolicyURL", "")).startswith("https://"):
                        errors.append("plugin.json must include HTTPS extensions['com.openai'].interface.privacyPolicyURL")
                    if not str(iface.get("termsOfServiceURL", "")).startswith("https://"):
                        errors.append("plugin.json must include HTTPS extensions['com.openai'].interface.termsOfServiceURL")

        # Validate mcp.json inside ZIP (mandatory in initial OpenAI submission).
        if "mcp.json" in names:
            try:
                mcp_cfg = json.loads(zf.read("mcp.json").decode("utf-8"))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"Invalid mcp.json inside ZIP: {exc}")
                mcp_cfg = None
            if isinstance(mcp_cfg, dict):
                if mcp_cfg.get("$schema") != MCP_SCHEMA_URL:
                    errors.append(f"mcp.json $schema must be {MCP_SCHEMA_URL}")
                servers = mcp_cfg.get("mcpServers")
                if not isinstance(servers, dict) or not servers:
                    errors.append("mcp.json must declare at least one MCP server")
                else:
                    dapp = servers.get("dapp")
                    if not isinstance(dapp, dict):
                        errors.append("mcp.json must declare mcpServers.dapp")
                    else:
                        if dapp.get("type") != "streamable-http":
                            errors.append("mcp.json mcpServers.dapp.type must be 'streamable-http'")
                        if dapp.get("url") != CANONICAL_MCP_URL:
                            errors.append(
                                f"mcp.json mcpServers.dapp.url must be {CANONICAL_MCP_URL}"
                            )
                        if "headers" in dapp:
                            errors.append(
                                "mcp.json must not include static headers/credentials for OAuth server"
                            )

        # Validate assets/icon.png PNG header & square 512x512 dimensions.
        if "assets/icon.png" in names:
            png = zf.read("assets/icon.png")
            if len(png) < 24 or png[:8] != b"\x89PNG\r\n\x1a\n" or png[12:16] != b"IHDR":
                errors.append("assets/icon.png inside ZIP is not a valid PNG image")
            else:
                width, height = struct.unpack(">II", png[16:24])
                if width != 512 or height != 512:
                    errors.append(
                        f"assets/icon.png inside ZIP must be 512x512 (got {width}x{height})"
                    )

        # Scan every text file in ZIP for secrets or staging/internal URL leaks.
        for name in names:
            if name.endswith(".png"):
                continue
            text = zf.read(name).decode("utf-8")
            for pattern in FORBIDDEN_ZIP_PATTERNS:
                if pattern.search(text):
                    errors.append(
                        f"Forbidden secret or staging/internal URL matched {pattern.pattern!r} in ZIP member {name}"
                    )

    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build and verify the deterministic OpenAI ChatGPT / Dots Plugin ZIP."
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output ZIP path (default: {DEFAULT_OUTPUT.relative_to(REPO_ROOT)})",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Build in memory and run all verification checks without writing to disk.",
    )
    args = parser.parse_args(argv)

    zip_bytes = build_zip_bytes(REPO_ROOT)
    errors = verify_zip_bytes(zip_bytes, REPO_ROOT)
    if errors:
        for err in errors:
            print(f"ERROR: {err}", file=sys.stderr)
        return 1

    sha256 = hashlib.sha256(zip_bytes).hexdigest()
    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        entries = zf.namelist()

    if not args.check_only:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(zip_bytes)
        print(f"Built {args.output} ({len(zip_bytes)} bytes, sha256={sha256})")
    else:
        print(f"Verified OpenAI Plugin ZIP in memory ({len(zip_bytes)} bytes, sha256={sha256})")

    for entry in entries:
        print(f"  - {entry}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
