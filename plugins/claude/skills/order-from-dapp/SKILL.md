---
name: order-from-dapp
description: Guide a customer end-to-end through discovering local hubs, products, or services on d. App, choosing variants and add-ons, building a cart, selecting slotless Express delivery, scheduled delivery, pickup, or booking slots, and completing checkout via unpaid PIX QR code or storefront card handoff. Use when the customer wants to buy local goods, book a local service, browse hubs in their city, edit an active cart, or pay on d. App (in Portuguese or English).
license: MIT
metadata:
  author: code-visionary
  version: "1.0.0"
  mcp-server: https://mcp.vaidapp.com.br/v1/mcp
---

# Order from d. App

Help the customer discover local commerce in their city on d. App, build an accurate cart, configure fulfillment, and finish via PIX QR code or storefront card checkout.

## Step 1 — Resolve Location

1. When the customer is signed in (or when OAuth connects with `mcp:read`), call `list_addresses` so they can choose a saved address (`address_id`).
2. When browsing before signing in, or when no saved address matches, call `list_cities` (`query`, `state`, or paired `lat`/`lng`) to resolve `city_id`.
3. If the customer needs a brand-new address, explain that saved addresses are managed at `https://shop.vaidapp.com.br` or in the d. App mobile app, then continue discovery by `city_id` until they add it.

**Done when:** you hold a confirmed `address_id` or `city_id`.

## Step 2 — Discover Hubs, Products, and Services

1. Call `search_catalog` with `query`, `address_id` (preferred when signed in; returns `distance_meters` and per-hub `service` availability plus optional `radius_km`) or `city_id`, plus optional `kind` (`product` or `service`), `filters` (`property_id:value_id`), and `facets: true`.
2. Call `get_hub` (`hub` UUID or slug, including `address_id` when signed in) to inspect `delivery_methods`, `booking_methods`, `delivery_windows`, `booking_windows`, fees, and `service` availability.
   - If `service.delivery.status` or `service.booking.status` is `beyond_reach` or `not_offered`, warn the customer immediately and offer pickup, at-hub booking (`booking_at_hub`), or another hub.
   - If `status` is `out_of_area`, disclose `service.delivery.fee` (or `service.booking.fee`) up front.
3. Call `get_hub_catalog` (`hub`, optional `category_id`, `limit`, `offset`) to browse categories and units at the chosen hub.

**Done when:** the customer has chosen a hub and one or more candidate units.

## Step 3 — Inspect Variants, Options, and Add-Ons

1. Always call `get_product` (`unit` UUID or slug; include `hub` whenever `unit` is a slug) before adding any item to a cart.
2. Match the customer's chosen options to `variants[].id` by pairing `options[].property_id` and `options[].value_ids` with `variants[].option_value_ids` rather than guessing from localized text titles alone.
3. Check `variants[].availability_state` (`in_stock`, `low_stock`, `sold_out`, `backorder`), `remaining_quantity`, `max_quantity`, effective `price`, `base_price`/`is_discounted`, and optional `add_ons[]` (`id`, `name`, `price`). Share `shop_url` when useful.
4. Refuse to add `sold_out` variants; offer available alternatives or backorder only when `availability_state` is `backorder`.

**Done when:** every item to add has a confirmed `variant_id`, quantity, and `add_on_ids` list (empty if none).

## Step 4 — Build and Adjust the Cart

1. Check `list_carts` (`status: "active"`, optional `hub_id`) if the customer may already have an open cart at that hub.
2. After the customer confirms their choices, call `add_to_cart`:
   - Supply `variant_id`, `quantity`, optional `add_on_ids`, and either `cart_id` or `hub_id` (with optional `address_id` when opening a new cart).
   - Set `resume_expired: true` when resuming an expired cart (MCP `add_to_cart` never replaces another active cart); warn the customer if `will_reprice_on_resume` is `true`.
3. Use `update_cart_item` (`cart_id`, `item_id`, `quantity`, optional `add_on_ids`, optional `if_match_version`) to adjust quantities or remove a line (`quantity: 0`).
4. **Guided-cart rule (ADR 0042):** Check `cart.guided` on the cart payload.
   - Always include `if_match_version` set to `cart.version` when editing a guided cart; if `CART_VERSION_STALE` occurs, call `get_cart` and retry with the fresh version.
   - Customers may add items when `cart.guided.customer_can_add` is `true`, but reducing quantities or removing items returns `GUIDED_CART_REMOVAL_NEEDS_HUB` and requires hub approval via a change request on the storefront (`checkout_url`) or d. App mobile app. Explain this clearly (in Portuguese, refer to it as *venda pelo link* or *carrinho compartilhado com a loja*) and direct the customer to the link; never try to work around it.
   - Note that `cart.guided.open_change_requests > 0` blocks checkout until the hub responds.

**Done when:** all desired items and add-ons are in the active cart and confirmed by `get_cart` or the mutation response.

## Step 5 — Configure Address, Fulfillment Method, and Slots

1. Call `get_cart` (`cart_id` or `hub_id`) to inspect `address`, `fulfillment.delivery`, `fulfillment.booking`, and `fulfillment.delivery.express_eligibility`.
2. Set or change the saved delivery address with `set_cart_fulfillment` (`cart_id`, `address_id`).
3. **Slotless Express delivery (ADR 0067):**
   - If `fulfillment.delivery.express_eligibility.allowed` is `true` and the customer wants ASAP delivery, call `set_cart_fulfillment` with `cart_id`, `kind: "delivery"`, `method: "express"`, and **omit `slot_id`**. Explain that Express delivery has no fixed time slot — the hub sets `estimated_delivery` after confirming the order.
   - If `express_eligibility.allowed` is `false`, explain `express_eligibility.reason` (and `max_unit_lead_time_minutes` if present) and offer `scheduled` delivery or `pickup`.
4. **Sales-rep pickup (`method: "sales_rep_pickup"`):**
   - Sales-rep pickup is **slotless**. Call `set_cart_fulfillment` with `cart_id`, `kind: "delivery"`, `method: "sales_rep_pickup"`, `sales_rep_code`, and **omit `slot_id`** (supplying a `slot_id` fails with `CART_FULFILLMENT_MISMATCH`).
5. **Scheduled delivery, pickup, or bookings (slotted):**
   - Call `list_available_slots` with `hub_id`, `kind` (`delivery` or `booking`), `method` (`scheduled` or `pickup` for delivery; `in` or `out` for booking), `start_date` and `end_date` (`YYYY-MM-DD` or RFC3339, up to 31 days), and the cart's `unit_ids` and `variant_ids` so lead times, cutoffs, and durations are enforced.
   - For agenda-based booking hubs that return `agendas[]`, present the available attendants/chairs and include the chosen `agenda_id` to filter slots or reserve.
   - After the customer picks a slot, call `set_cart_fulfillment` with `cart_id`, `kind`, `method`, `slot_id`, and optional `agenda_id`.

**Done when:** required delivery/booking methods and slots are set on the cart with no blocking reach errors (`beyond_reach: false`).

## Step 6 — Validate Totals and Complete Checkout

1. Call `get_checkout_link` (`cart_id`) to validate readiness (`ready`, `blocking_reasons`, `missing_slot_kinds`) and retrieve exact BRL totals (`sub_total`, `delivery_fee`, `booking_fee`, `payment_fee`, `discount`, `total`). Resolve any `blocking_reasons` or `missing_slot_kinds` before checkout.
2. Present a clear order summary before any checkout call:
   - Hub name, line items (variant, quantity, add-ons), address and fulfillment method/window (or Express delivery), subtotal, delivery/booking/payment fees, discounts, and exact total in `BRL`.
   - Ask how the customer prefers to pay: **PIX** (instant QR code / Copia e Cola here in chat) or **credit/debit card** (secure checkout on `shop.vaidapp.com.br`).
3. **PIX checkout (`checkout_pix`):**
   - Call `checkout_pix` **only after** the customer explicitly confirms the exact BRL total and PIX payment.
   - Supply `cart_id`, `expected_total_cent_amount` set to `total.cent_amount` from `get_cart` or `get_checkout_link` (`0` for free zero-total carts), and optional `sales_rep_code`.
   - If `CART_TOTAL_CHANGED` is returned, call `get_cart`, show the updated total, and get fresh confirmation before calling `checkout_pix` again.
   - Handle `checkout_mode`:
     - `pix`: Display the scannable QR image (when returned), the copyable `pix.pix_copia_e_cola` code, `pix.expires_at`, and `order_url`. State clearly that **no money has been charged yet** — the customer authorizes payment by scanning the QR code or pasting the Copia e Cola code in their banking app.
     - `free`: Confirm the zero-total order is placed and share `order_url`.
     - `storefront_required`: Share `order_url` so the customer can complete or switch payment on the storefront.
4. **Credit or debit card handoff (`get_checkout_link`):**
   - Share `url` from `get_checkout_link` (`https://shop.vaidapp.com.br/checkout/{cartId}` for active carts, or `https://shop.vaidapp.com.br/orders/{orderId}` for locked carts).
   - Card payments are exclusively handled on the storefront; never ask for, accept, or repeat card numbers, CVVs, or expiration dates.

**Done when:** the customer has either a valid PIX QR / Copia e Cola payload + `order_url` (or `free` confirmation) or the storefront `url` for card payment.

## Language, Formatting, and Brand Rules

- Reply in the customer's language (`pt-BR` when the customer writes in Portuguese; `en-US` when in English).
- Format all Brazilian Real (`BRL`) amounts using `pt-BR` currency formatting (decimal comma and thousands dot, or copy the tool's `formatted` string verbatim — the MCP server already returns localized `BRL` strings).
- Always write **d. App** with a space after the period in plain-text copy (never unspaced `d.App`, which chat apps auto-link to an external `.app` domain).
- Use local-commerce phrasing ("comércio local", "sua cidade", "loja") and never claim autonomous card charging, paid-order cancellation, or account deletion inside MCP.
