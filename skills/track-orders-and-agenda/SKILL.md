---
name: track-orders-and-agenda
description: Track a customer's d. App orders, payment status, active unpaid PIX Copia e Cola codes, deliveries, Express delivery ETAs, pickups, and service bookings. Use when the customer asks where their order is, wants their PIX code resent, checks payment confirmation, or reviews upcoming deliveries, pickups, or appointments on d. App (in Portuguese or English).
license: MIT
metadata:
  author: code-visionary
  version: "1.0.0"
  mcp-server: https://mcp.vaidapp.com.br/v1/mcp
---

# Track Orders and Agenda on d. App

Give the customer an accurate, customer-safe status view of their d. App orders, pending PIX payments, deliveries, pickups, and scheduled service bookings.

## Step 1 — Identify Scope and Fetch Orders

1. If the customer asks about orders, payments, or a specific `order_id`:
   - Call `list_orders` with optional filters (`status`: `created`, `processing`, `completed`, `cancelled`, `expired`; `hub_id`; `cart_id`; `limit`; `offset`) when locating recent or matching orders.
   - Call `get_order` (`order_id`) for the selected order to retrieve `order`, `payment`, and linked `fulfillments[]`.
2. If the customer asks about an unpaid cart that has not checked out yet, call `get_checkout_link` (`cart_id`) to check status and return the storefront link without creating a charge.

**Done when:** every relevant order's status, payment state, and linked fulfillments are loaded.

## Step 2 — Surface Payment Status and Unpaid PIX Resend

1. Report `order.status`, `order.total_amount.formatted`, `payment.status`, `payment.paid`, `payment.method`, and `payment.paid_at` (when settled).
2. **Active unpaid PIX payment:** When `payment.paid` is `false` and `payment.pix_copia_e_cola` is present:
   - Provide `payment.pix_copia_e_cola` in a copyable code block alongside `payment.expires_at` and `order.order_url`.
   - Remind the customer that payment is still pending until they authorize it in their own banking app.
3. **Expired PIX, card switch, or cancellation:**
   - If the unpaid PIX charge expired or the customer wants to switch to credit/debit card, share `order.order_url` so they can finish on `https://shop.vaidapp.com.br`.
   - Credit/debit card tokens and card management are never available in MCP — never ask for card numbers, CVVs, or card details.
   - Explain clearly that paid-order cancellations or refunds are handled via `order.order_url` or the d. App mobile app, not through MCP.

**Done when:** the customer knows whether payment is settled, pending (with a valid Copia e Cola code if active), or needs storefront action.

## Step 3 — Inspect Deliveries, Pickups, and Bookings (Agenda)

1. When the customer asks about deliveries, pickups, appointments, or a date range, call `list_agenda` with optional filters:
   - `kind`: `delivery` or `booking`
   - `status`: `pending`, `confirmed`, `on_the_way`, `ready_for_pickup`, `delivered`, `completed`, `cancelled`, or `expired`
   - `order_id`, `date_from`, and `date_to` (`YYYY-MM-DD`, hub-local dates)
   - `limit`, `offset`
2. Call `get_fulfillment` (`fulfillment_id`) when the customer wants full detail, frozen address snapshots, or the latest Express ETA on a single delivery or booking.

**Done when:** all requested deliveries, pickups, and bookings are retrieved with their latest status and timestamps.

## Step 4 — Present Timing and Next Steps Clearly

1. **Slotless Express delivery (`method: "express"`, ADR 0067):**
   - `start_date` and `end_date` are intentionally null.
   - Report `estimated_delivery` prominently when set by the hub; if null, explain that the hub sets the live arrival ETA once it confirms the order.
   - Surface lifecycle progress timestamps (`confirmed_at`, `started_at`, `completed_at`).
2. **Scheduled delivery and hub pickup (`method: "scheduled"`, `"pickup"`):**
   - Report the `start_date`–`end_date` window, current `status`, and relevant frozen address (`customer_address` for scheduled delivery or `hub_address` for pickup).
3. **Sales-rep pickup (`method: "sales_rep_pickup"`):**
   - Sales-rep pickup is slotless (`start_date` and `end_date` are null). Report current `status`, `ready_for_pickup_at` (when ready), and frozen `pickup_address`.
4. **Service bookings (`kind: "booking"`, `method: "in"` or `"out"`):**
   - Report `start_date`–`end_date`, `agenda_name` (assigned attendant, chair, or room when present), and whether service is at the hub (`hub_address`) or at the customer's address (`customer_address`).
5. Include canonical `order_url` and `agenda_url` links returned by the tools so the customer can open live tracking on `https://shop.vaidapp.com.br`.

**Done when:** the customer has a clear, human-readable summary of statuses, timings/ETAs, payment state, and direct storefront links.

## Language, Formatting, and Brand Rules

- Match the customer's language (`pt-BR` or `en-US`) and format all BRL values using `pt-BR` currency formatting (or copy `formatted` verbatim).
- Always write **d. App** with a space after the period in plain-text copy (never unspaced `d.App`).
- Treat missing or unauthorized IDs as simple not-found results without speculating about other accounts.
