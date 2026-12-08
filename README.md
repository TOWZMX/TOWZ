# TOWZ backend

Backend for the TOWZ on-demand tow-truck platform (Nuevo León, México). It serves three web apps (Cliente, Drive, Central) kept in the separate `towz-frontend` repository.

## Status

Planning. No application code yet. Decisions taken so far are in [`docs/development-decisions.md`](docs/development-decisions.md).

## Intended stack

Python and Django with Django REST Framework, PostgreSQL, Redis, running in Docker on Railway (staging and production). This is a working plan, not final: it is confirmed as the game plan is agreed.

## Rules

- Never commit secrets (keys, passwords, certificates, `.env` files). Configuration comes from environment variables.
- Certificates and keys for invoicing (CSD, `.cer`, `.key`) are never stored in this repository.
- Demo and seed data is for local and QA environments only, never production.
