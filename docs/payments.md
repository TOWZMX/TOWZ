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

## Checked against the live service

On 2026-12-08 the staging smoke test (`POST /api/pagos/prueba/`, test keys, Conekta's test token) passed every step: pre-authorizing with `pre_authorize: true` and `charges[].payment_method.token_id`, HTTP Basic auth with the private key, the `application/vnd.conekta-v2.1.0+json` header, capture of less than the held amount, and releasing a hold. A client with no phone number was accepted, so Conekta does not require one.

## Saved cards (approved 9 Dec 2026)

A client can keep cards on Conekta's side and pay with one tap. We keep only brand, last four digits and expiry (`TarjetaGuardada`) and the Conekta customer id (`ClienteConekta`). The number, the CVV and the one-time token are never stored or logged, and the audit entries hold only brand and last four.

- `GET /api/pagos/tarjetas/`: the client's own cards. `POST` with `{token}`: save a card from a one-time token. `DELETE /api/pagos/tarjetas/:id/`: remove it at Conekta and here. Clients with an account only; staff, operators and phone-only clients get 403. Rate limit `THROTTLE_TARJETAS` (20/min).
- At most 5 cards per client (`409 limite_de_tarjetas`). Saving the same card again keeps one copy (the extra source is deleted at Conekta).
- `POST /api/ordenes/` accepts `tarjeta_id` (a saved card) instead of `token_tarjeta`, or `token_tarjeta` with `guardar_tarjeta: true`. A token is single use, so a token with "save" is saved first and the saved card is charged. Without `guardar_tarjeta` the one-time flow is unchanged.
- The hold, capture, release, refund and webhook code is the same for both. A declined saved card gives `402 pago_rechazado` and no searching order, as before. A card saved just before a declined charge stays saved: the client can delete it.
- Errors: `tarjeta_no_existe` (404, also for someone else's card), `limite_de_tarjetas` and `tarjeta_no_permitida` (409), `pago_rechazado` (402), `pagos_no_disponibles` (503).
- Not verified against the live service: the customer body, the `payment_sources` answer, `POST /customers/:id/payment_sources`, `DELETE` of a source and a charge by `payment_source_id`. They follow Conekta's reference and are covered by mocked tests only. Run the check once with a test key: save a card with Conekta's test Visa, pay a small order with it, capture and refund.

## Still to confirm

- Refunds: the smoke test now also refunds $1 after the capture; run it once more after this deploy.
- Which release endpoint answered (`/void` or the `/cancel` fallback). Either works.
- What happens to the rest of a hold after a smaller capture (the smoke test now reads the order back to show it).
- The webhook payload shape. Once the webhook address is in Conekta's dashboard, run one real test trip and check Central's `ConektaEvento` list (Django admin): each notification is recorded with its type and what we did with it.

**To run the smoke test:** set `CONEKTA_SMOKE_TEST=true` (and `API_DOCS=true`), sign in as a superusuario, authorize the docs page with the access token, and call `POST /api/pagos/prueba/`. It pre-authorizes $10, captures $5 and refunds $1, then pre-authorizes $10 and releases it, and reports every step. Turn the switch off afterwards.

Also to do with Conekta's dashboard: add the webhook address, and subscribe to the order events (pre-authorized, paid, voided, canceled, refunded, partially refunded, charged back).

## Not built yet

PayPal, automated SPEI payouts (the weekly payout itself exists, the transfer is manual), 3-D Secure handling in the app, and collecting cancellation charges when the client cancels a cash order.

## Refund reason (found on staging, 2026-12-08)

Conekta rejects free-text or unknown `reason` values with HTTP 422 (`requested_by_customer` failed). The client now sends only a known code (default `requested_by_client`); the admin's free-text reason stays in our audit log. The smoke test tries the candidates and reports which one Conekta accepted. Conekta's docs do not list the values.

Confirmed on staging (2026-12-08, second run): preauthorize, capture of less than the hold, refund of $1 with `reason=requested_by_client`, and release all succeeded (`todo_ok: true`). Still open: the exact read-back states after refund and release, and the webhook payload.

Webhook confirmed on staging (2026-12-08): Conekta delivers `webhook_ping` (no order id) when the webhook is saved; stored as `ping`. Order event shape still to be seen on a real order.

Webhook order events confirmed on staging (9 Dec 2026): a real card trip produced `order.pre_authorized` (at the request) and `order.paid` (at completion) in Central's Conekta events list.

Weekly owner payouts are built: see `docs/payouts.md`.
