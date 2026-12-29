---
name: reorder-favorites
description: Reorder products or services from a customer's past d. App order by inspecting historical items, verifying live hub hours, stock, and current BRL prices, building a fresh cart, configuring delivery or booking fulfillment, and finishing with PIX QR checkout or a storefront card link. Use when the customer wants to buy the same thing again, repeat a previous order, or reorder from a favorite local shop on d. App (in Portuguese or English).
license: MIT
metadata:
  author: code-visionary
  version: "1.0.0"
  mcp-server: https://mcp.vaidapp.com.br/v1/mcp
---

# Reorder Favorites on d. App

Rebuild a customer's previous d. App order safely against live hub status, stock, and current prices before placing a new checkout.

## Step 1 — Locate the Past Order and Historical Items

1. Call `list_orders` (for example `status: "completed"`, or unfiltered if the customer is unsure, with optional `hub_id`) to identify the past order matching the customer's hint.
2. Call `get_order` (`order_id`) to read `order.cart_id`, `order.hub_id`, and the past fulfillment context.
3. Call `get_cart` with `cart_id: order.cart_id` (or `list_carts` with `status: "checked_out"` and `hub_id`) to inspect the original `line_items[]` (`unit_id`, `unit_name`, `variant_id`, `variant_title`, `quantity`, `add_ons[]`, `unit_price`) and `address`.

**Done when:** you have the exact historical hub, line items, variants, quantities, add-ons, and prior delivery/booking context.

## Step 2 — Verify Live Hub Hours, Address Reach, Stock, and Prices

1. Call `list_addresses` to confirm the active `address_id` to use (especially if the old cart's `address.deleted` is `true` or the customer wants a different saved address).
2. Call `get_hub` (`hub: order.hub_id`, `address_id`) to verify the hub is active, serves the chosen address (`service`), and inspect current `delivery_methods`, `booking_methods`, `delivery_windows`, and `booking_windows`.
3. For each item in the historical order, call `get_product` (`unit: line_item.unit_id`, `hub: order.hub_id`) to check live availability and current pricing:
   - Match the historical `variant_id` (or equivalent `option_value_ids` if the variant changed) and verify `availability_state` (`in_stock`, `low_stock`, `sold_out`, `backorder`) and `max_quantity`.
   - Check that each historical add-on still exists in `add_ons[]` and note current add-on prices.
   - If any item is sold out or discontinued, optionally call `get_hub_catalog` (`hub: order.hub_id`) to suggest close in-stock replacements.
4. Present a concise delta summary to the customer before modifying any cart:
   - Items ready to reorder with live BRL prices (explicitly flagging any price increase or decrease compared to the past order).
   - Any sold-out, discontinued, or quantity-capped items and suggested substitutes.
   - Hub availability/hours or delivery reach changes.

**Done when:** the customer confirms the exact items, variants, quantities, and add-ons to add to the new cart.

## Step 3 — Rebuild the Cart Cleanly

1. Call `list_carts` (`status: "active"`, `hub_id: order.hub_id`) to check whether the customer already has an open active cart at that hub. If an active cart already contains unrelated items (or is a guided cart with `cart.guided` set), ask the customer before adding to it.
2. Add each confirmed item with `add_to_cart`:
   - On the first item, supply `hub_id`, `address_id`, `variant_id`, `quantity`, and optional `add_on_ids` (or supply existing `cart_id` when reusing an active cart).
   - On subsequent items, include the returned `cart.id` as `cart_id`.
3. If the customer requests quantity or add-on adjustments while reviewing, call `update_cart_item` (`cart_id`, `item_id`, `quantity`, optional `add_on_ids`, optional `if_match_version`). Honor ADR 0042 on guided carts: value reductions require hub change-request approval on the storefront or mobile app.

**Done when:** the fresh active cart contains the customer's confirmed reorder items.

## Step 4 — Configure Fulfillment

1. Call `get_cart` (`cart_id`) to inspect `fulfillment` and `fulfillment.delivery.express_eligibility`.
2. Ensure the chosen saved address is attached via `set_cart_fulfillment` (`cart_id`, `address_id`).
3. **Slotless Express delivery (ADR 0067):** If `express_eligibility.allowed` is `true` and the customer wants ASAP delivery, call `set_cart_fulfillment` with `cart_id`, `kind: "delivery"`, `method: "express"`, and **omit `slot_id`**. Explain that the hub sets `estimated_delivery` after confirming the order.
4. **Scheduled delivery, pickup, or bookings:** Call `list_available_slots` (`hub_id`, `kind`, `method`, `start_date`, `end_date`, `unit_ids`, `variant_ids`, optional `agenda_id`), confirm the preferred slot (and attendant `agenda_id` if applicable) with the customer, and reserve it via `set_cart_fulfillment`.

**Done when:** delivery or booking fulfillment is configured and ready for checkout.

## Step 5 — Confirm Live Total and Finalize Payment

1. Call `get_checkout_link` (`cart_id`) to validate `ready: true` (resolving any `blocking_reasons` or `missing_slot_kinds`) and present the live BRL breakdown (`sub_total`, fees, `discount`, `total`).
2. Ask the customer whether they want to pay by **PIX** or **credit/debit card**:
   - **PIX (`checkout_pix`):** Only after explicit confirmation of the exact live BRL total, call `checkout_pix` with `cart_id` and `expected_total_cent_amount` set to `total.cent_amount` (`0` for free carts). On `CART_TOTAL_CHANGED`, re-read `get_cart`, present the new total, and confirm again before retrying. Present the QR image (if returned), `pix.pix_copia_e_cola`, `pix.expires_at`, and `order_url`, clarifying that payment is authorized inside the customer's banking app.
   - **Credit or debit card (`get_checkout_link`):** Share `url` (`https://shop.vaidapp.com.br/checkout/{cartId}`) so the customer pays securely on the storefront. Never ask for or accept card details.

**Done when:** the customer has their PIX QR / Copia e Cola payload + `order_url` (or `free` confirmation) or storefront checkout URL.

## Language, Formatting, and Brand Rules

- Reply in the customer's language (`pt-BR` or `en-US`) and format BRL currency using `pt-BR` formatting (or copy tool `formatted` strings verbatim).
- Always write **d. App** with a space after the period in plain-text copy (never unspaced `d.App`).
- Never reuse stale historical prices without checking `get_product` first.
