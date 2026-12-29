# d. App Customer MCP — Skills Pack & AI Platform Plugin Manifests

Canonical vendor-neutral Agent Skills (`SKILL.md`) and AI platform plugin manifests for the customer-facing **d. App** Model Context Protocol (MCP) server (`code-visionary/dapp-api` `cmd/mcp`).

> **Brand spelling note:** In plain-text copy, always write **d. App** with a space after the period so messaging and chat platforms do not auto-link `.app` to an unrelated domain.

## Production MCP Endpoint

- **Canonical version-pinned endpoint:** `https://mcp.vaidapp.com.br/v1/mcp`
- **Unversioned latest aliases (served directly, no redirects):**
  - `https://mcp.vaidapp.com.br`
  - `https://mcp.vaidapp.com.br/mcp`
- **Transport:** Stateless MCP Streamable HTTP (`POST` / `GET` / `DELETE`)
- **RFC 9728 Protected Resource Metadata:**
  - `https://mcp.vaidapp.com.br/.well-known/oauth-protected-resource/v1/mcp`
  - `https://mcp.vaidapp.com.br/.well-known/oauth-protected-resource/mcp`
  - `https://mcp.vaidapp.com.br/.well-known/oauth-protected-resource`

## OAuth 2.1 Authentication & Scopes

Authentication is powered by Prelude Auth as the OAuth 2.1 authorization server:

- **Authorization Server Issuer:** `https://session.vaidapp.com.br`
- **Discovery Metadata (RFC 8414):** `https://session.vaidapp.com.br/.well-known/oauth-authorization-server`
- **Grant & Client Support:** Authorization Code with mandatory PKCE (`S256`), Dynamic Client Registration (DCR, RFC 7591), and Client ID Metadata Documents (CIMD).
- **Login & Consent UI:** Hosted on `https://shop.vaidapp.com.br` (`/sign-in` and `/oauth/consent`).
- **Scopes:**
  - `mcp:read` — Read-only access to the signed-in customer's saved addresses, carts, orders, deliveries/bookings (agenda), and available fulfillment slots (plus optional personalization on discovery tools).
  - `mcp:write` — Create and edit active carts, choose delivery or booking fulfillment methods and slots, generate unpaid PIX QR / Copia e Cola checkouts (`checkout_pix`), and generate storefront checkout links (`get_checkout_link`).

### Payment Safety Boundary

- **PIX (`checkout_pix`):** Locks a ready cart after explicit customer confirmation of `expected_total_cent_amount` and mints an **unpaid** PIX QR code + `pix_copia_e_cola` string. Zero funds move until the customer explicitly authorizes payment inside their own banking app.
- **Credit & Debit Cards (`get_checkout_link`):** Card payments are disabled in MCP. `get_checkout_link` returns the canonical storefront checkout link (`https://shop.vaidapp.com.br/checkout/{cartId}`) so the customer pays securely on the storefront.
- **Restricted operations:** Account deletion, contact edits, wallet card management, and paid-order cancellations are excluded from MCP.

## Repository Contents

```text
.
├── .claude-plugin/
│   └── plugin.json                 # Claude & Claude Duet Plugin Bundle manifest
├── .mcp.json                       # Claude Plugin Bundle remote Streamable HTTP MCP config
├── assets/
│   └── icon.png                    # Official 512x512 d. App icon for directory listings
├── plugin.json                     # Agent Plugins 1.0.0 manifest with extensions["com.openai"]
├── mcp.json                        # Agent Plugins 1.0.0 Streamable HTTP MCP config for OpenAI ZIP
├── gemini-extension.json           # Google Gemini CLI / Enterprise extension manifest
├── manifest/
│   └── tools.json                  # Checked-in registry of all 18 cmd/mcp tools & 3 MCP prompts
├── skills/
│   ├── order-from-dapp/SKILL.md            # End-to-end discovery, cart, fulfillment, PIX / card checkout
│   ├── track-orders-and-agenda/SKILL.md    # Orders, unpaid PIX resend, deliveries, Express ETAs, bookings
│   └── reorder-favorites/SKILL.md          # Past-order inspection, live stock/price verification, reorder
├── scripts/
│   ├── build-openai-plugin-zip.py  # Deterministic OpenAI Plugin ZIP builder & verifier (Python stdlib)
│   └── validate.py                 # Full manifest, frontmatter, 18-tool parity, and leak validator
└── .github/workflows/ci.yml        # GitHub Actions CI validation & ZIP artifact build
```

## Platform Packaging & Usage

### 1. Anthropic Claude & Claude Duet (Plugin Bundle)

Submit the self-contained **`plugins/claude`** subfolder to `claude.ai/directory/manage` (contains only `.claude-plugin/plugin.json`, `.claude-plugin/icon.png`, `.mcp.json`, `skills/*/SKILL.md`, `README.md`, and `LICENSE`, keeping OpenAI/Gemini manifests and build scripts outside the Claude Directory bundle). The repository root also remains a valid local Claude Code plugin directory targeting `https://mcp.vaidapp.com.br/v1/mcp`.

Validate locally with the Claude CLI:

```bash
claude plugin validate plugins/claude --profile directory --strict
```

Test locally in Claude Code:

```bash
claude --plugin-dir plugins/claude
```

### 2. OpenAI ChatGPT & Dots (Plugin ZIP)

Build and verify the deterministic Agent Plugins 1.0.0 ZIP package (`plugin.json` + `mcp.json` + `assets/icon.png` + `skills/*/SKILL.md` directly at archive root, zero external dependencies):

```bash
python3 scripts/build-openai-plugin-zip.py
```

This writes `dist/dapp-mcp-openai-plugin.zip`, verifies reproducibility (identical SHA-256 across consecutive builds), confirms `mcp.json` is included and points to `https://mcp.vaidapp.com.br/v1/mcp`, and checks for secret or staging leaks.

To verify in memory without writing a file:

```bash
python3 scripts/build-openai-plugin-zip.py --check-only
```

### 3. Google Gemini CLI / Enterprise (`gemini-extension.json`)

Install directly as a Gemini CLI extension (auto-discovers `skills/*/SKILL.md` and connects via `httpUrl` with OAuth 2.1):

```bash
gemini extensions install https://github.com/code-visionary/dapp-mcp
```

Or link locally during development:

```bash
gemini extensions link .
```

For Google Gemini App + Google Search (**Connected Apps Platform**), configure the version-pinned remote MCP endpoint `https://mcp.vaidapp.com.br/v1/mcp` in Connected Console.

### 4. Meta Muse

Configure the Muse Connector Platform with the remote Streamable HTTP endpoint `https://mcp.vaidapp.com.br/v1/mcp` and OAuth 2.1 PKCE (`mcp:read`, `mcp:write`). Tool safety annotations (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`) are advertised directly by the server and mirrored in `manifest/tools.json`.

## Local Validation

Run the full validation suite (Python 3.10+ stdlib only, zero third-party packages):

```bash
python3 scripts/validate.py
```

The validator enforces:
1. Valid JSON and schema compliance for Claude (`.claude-plugin/plugin.json`, `.mcp.json`), OpenAI / Agent Plugins 1.0.0 (`plugin.json`, `mcp.json`), and Gemini (`gemini-extension.json`).
2. Valid Agent Skills YAML frontmatter across all `skills/*/SKILL.md` files.
3. Exact 18-tool parity against `manifest/tools.json` — verifies full coverage and flags any unknown or misspelled tool names inside `skills/`.
4. Bit-for-bit deterministic OpenAI Plugin ZIP build and archive content verification.
5. Zero staging/internal URL leaks, zero secrets, and consistent **d. App** plain-text brand spacing.

## Legal & Support

- **Website:** https://vaidapp.com.br
- **Customer Storefront:** https://shop.vaidapp.com.br
- **Privacy Policy:** https://vaidapp.com.br/privacy (PT-BR) · https://vaidapp.com.br/en/privacy (EN)
- **Terms of Service:** https://vaidapp.com.br/termos-de-uso (PT-BR) · https://vaidapp.com.br/en/terms-of-use (EN)
- **Customer Support:** suporte@vaidapp.com.br · https://vaidapp.com.br/contato (PT-BR) · https://vaidapp.com.br/en/contact (EN)

## License

MIT — see [LICENSE](LICENSE).
