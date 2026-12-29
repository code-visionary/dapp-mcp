# d. App for Claude

Connect Claude to **d. App** to discover local shops, products, and services in active Brazilian cities, build carts with variants and add-ons, choose slotless Express delivery, scheduled delivery, pickup, or booking slots, generate unpaid PIX QR codes and Copia e Cola strings (authorized by the customer in their own banking app), hand off card payments to `https://shop.vaidapp.com.br`, and track orders and agenda items.

## Remote MCP Server

- **Endpoint:** `https://mcp.vaidapp.com.br/v1/mcp` (Streamable HTTP)
- **Authentication:** OAuth 2.1 with PKCE (`S256`) via `https://session.vaidapp.com.br` (`mcp:read`, `mcp:write`)
- **Public discovery:** `list_cities`, `search_catalog`, `get_hub`, `get_hub_catalog`, and `get_product` work without signing in.

## Included Skills

- `order-from-dapp` — End-to-end discovery, variant and add-on selection, cart building, fulfillment setup, unpaid PIX QR checkout, and storefront card handoff.
- `track-orders-and-agenda` — Track order status, unpaid PIX codes, scheduled windows, Express delivery ETAs, and upcoming bookings.
- `reorder-favorites` — Reorder from a previous d. App order after verifying live availability and pricing.

## Links & Support

- **Website:** https://vaidapp.com.br
- **Storefront:** https://shop.vaidapp.com.br
- **Privacy Policy:** https://vaidapp.com.br/privacy
- **Terms of Service:** https://vaidapp.com.br/termos-de-uso
- **Support:** https://vaidapp.com.br/contato · suporte@vaidapp.com.br
