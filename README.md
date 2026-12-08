# TOWZ front ends

Three web apps for the TOWZ on-demand tow-truck platform (Nuevo León, México). The backend lives in the separate `towz-backend` repository.

| Folder | App | Notes |
|---|---|---|
| `apps/cliente` | TOWZ Cliente | Mobile-first app for customers |
| `apps/drive` | TOWZ Drive | Owner portal and operator cabin |
| `apps/central` | TOWZ Central | Desktop dispatch and administration panel |

Each app is a separate Vite project (React, TypeScript, Tailwind) with its own `package.json`:

```bash
cd apps/<app>
npm install
npm run dev
```

## Status

This is the designer's delivered code, copied as received. No app talks to a backend yet; they run on browser storage. Any change to these apps needs the manager's approval before it is made.

## What is intentionally not here

- `.env` files and `public/towz-bootstrap.json`. They held real credentials. Copy `.env.example` to `.env` and `apps/drive/public/towz-bootstrap.example.json` to `towz-bootstrap.json` for local work only. Both are git-ignored.
- The designer's handoff notes (`traspaso/`). Several contain passwords, so they are kept out of git until they are cleaned.

## Rules

- Never commit secrets. If one was ever committed, rotate it.
- The demo seed is for local testing and QA only, never production.
