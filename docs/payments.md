# Card payments (Conekta)

Code: `apps/payments/` (`conekta.py` is the only file that talks to Conekta). Tests never call the real service: they use an in-memory stand-in (`apps/payments/testing.py`), and the real client is tested with its HTTP layer mocked.

## How a card trip is charged

1. The app turns the card into a token with Conekta's public key (`GET /api/pagos/config/` gives it). The card number never reaches our server, and the token is not stored.
2. `POST /api/ordenes/` with `metodo_pago: conekta_tarjeta` and `token_tarjeta` holds the order total on the card (pre-authorization). If the card is declined (`402 pago_rechazado`) or Conekta is unreachable (`503`), no searching order is created. Cash orders never touch Conekta.
3. Only orders with the amount held are offered to operators.
4. On completion the full total is captured. On cancellation: free while searching releases the hold; before pickup only the cancellation charge is captured; after loading the full total is captured.
5. Admins can refund a captured payment in full or in part: `POST /api/ordenes/:id/reembolsar/`. Always audited.

## Nothing is lost if Conekta is down

The decision (capture X, or release) is saved on the order in the same database transaction as the status change, then run right after it commits. If the call fails, the trip is still correctly finished and the action stays pending (`pago_pendiente`, with `pago_error`). It is retried by `python manage.py procesar_pagos_pendientes` (run it every few minutes; on Railway a scheduled job) or from Django admin ("Reintentar cobro o liberación pendiente"). A retry first reads Conekta's state, so a capture whose answer got lost is not charged twice. Failures are written to the audit log.

## Webhook

Address: `https://<api host>/api/pagos/conekta/webhook/` (add `?t=<CONEKTA_WEBHOOK_TOKEN>` if you set one). The notification is not trusted: we take only the order id from it and re-read the order from Conekta with our private key, so a forged call can do nothing but make us look. It also catches an authorization we lost track of (a timeout on our side) and releases it, and records refunds, chargebacks and expirations. Conekta unreachable returns 503 so Conekta retries.

## Setup

Railway variables on staging: `CONEKTA_PRIVATE_KEY`, `CONEKTA_PUBLIC_KEY` (test keys). Later the keys move to Central's Control Panel; they are environment variables for now. Never paste them in chat, a sheet or git.

## Still unverified against the live service

Conekta's public reference confirmed: capture (`POST /orders/{id}/capture` with `amount`), refunds (`POST /orders/{id}/refunds` with `amount` in cents and `reason`), cancel, the order statuses and the webhook event names. Not confirmed, because those pages were not readable from here:

- the create-order body (`pre_authorize: true` at order level, `charges[].payment_method.token_id`),
- the void endpoint (we try `/void`, then `/cancel` if it does not exist),
- HTTP Basic auth with the private key and the `Accept: application/vnd.conekta-v2.1.0+json` header,
- the webhook payload shape (`type`, `data.object.id` / `order_id`),
- that a capture of less than the held amount releases the rest,
- whether Conekta requires a customer phone (we send it when the client has one).

**To check all of that on staging:** set `CONEKTA_SMOKE_TEST=true` (and `API_DOCS=true`), sign in as a superusuario, and call `POST /api/pagos/prueba/` from `/api/docs/`. It pre-authorizes $10 and captures $5, then pre-authorizes $10 and releases it, using Conekta's test token, and reports every step. Then turn the switch off. Anything that fails there is fixed in `conekta.py` alone.

Also to do with Conekta's dashboard: add the webhook address, and subscribe to the order events (pre-authorized, paid, voided, canceled, refunded, partially refunded, charged back).

## Not built yet

PayPal, SPEI payouts to owners (weekly), saved cards, 3-D Secure handling in the app, and collecting cancellation charges when the client cancels a cash order.
