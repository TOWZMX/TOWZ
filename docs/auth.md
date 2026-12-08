# Authentication and roles

JWT: a short access token (15 minutes) and a rotating refresh token (30 days, old ones blacklisted). Errors carry a stable `codigo` the apps translate.

## Endpoints (`/api/`)

| Endpoint | Who | What |
|---|---|---|
| `POST auth/registro/` | public | Creates a `cliente`, sends the confirmation email. Same answer whether or not the email exists. |
| `POST auth/confirmar-correo/` | public | Token from the email link (valid 3 days). |
| `POST auth/reenviar-confirmacion/` | public | Resends it. |
| `POST auth/login/` | public | `correo`, `password`, `app` (`cliente`, `drive` or `central`). |
| `POST auth/social/google/` and `.../facebook/` | public | Provider token, verified on the server. Links to an existing account with the same verified email. |
| `POST auth/refresh/`, `auth/logout/` | token | Rotate and revoke. |
| `GET PATCH DELETE auth/me/` | self | Profile. DELETE erases personal data (ARCO) and keeps the dissociated records. Staff cannot self-delete. |
| `POST auth/cambiar-password/` | self | |
| `POST auth/olvide-password/`, `auth/restablecer-password/` | public | Reset link valid 1 hour, single use. |
| `GET usuarios/`, `GET usuarios/:id/` | staff | Directory. `servicio_cliente` and `consultor` get first name only. |
| `POST usuarios/`, `PATCH usuarios/:id/` | admin, superusuario | Create sends an invitation email, no password is typed by anyone. |

## Rules enforced

- Email confirmation is required before password login. Social sign-in counts as confirmed (the provider verified that email).
- Which app each role may open: `cliente` needs `acceso_app_cliente`; `drive` is for owners and operators, and a pending operator is refused until Central approves; `central` is for staff, and for viewers only with `acceso_portal_viewer`.
- Admin creates or assigns only roles below admin. Only a superusuario creates admin or another superusuario, and the maximum (default 2, editable) is enforced. Admins cannot edit admin or superusuario accounts. Nobody changes their own role or status.
- Surnames, phone, email, RFC, CLABE and license are not in the restricted serializer at all, so they cannot leak.
- Role and status changes, and account creation, are written to the audit log.
- Changing or resetting a password, or deleting the account, revokes every earlier refresh token (all other sessions end). To revoke everything at once in an emergency, change `DJANGO_SECRET_KEY`: tokens are signed with it. Never paste or screenshot login responses: the refresh token is a 30-day key.
- Login, registration and email endpoints are throttled. The counters live in each server process for now; move them to Redis before running several instances.

## Settings to supply later

Google client ID, Facebook app ID and secret, and an email provider (see `.env.example`). Until then those paths fail closed. Facebook tokens are checked against our own app id, so a token from any other app is rejected. The Google and Facebook calls are tested with mocks only; they need one real sign-in on staging once the keys exist.

## First superusuario

Set `BOOTSTRAP_SUPERUSER_EMAIL` and `BOOTSTRAP_SUPERUSER_PASSWORD` (and optionally `BOOTSTRAP_SUPERUSER_NAME`) as Railway variables. The container runs `bootstrap_superusuario` on every start. It creates the account only if both are set and no active superusuario exists, and it refuses weak passwords. Delete the password variable right after the first deploy that creates the account. Later superusuarios are created by an existing one through `POST /api/usuarios/` (maximum set in the global settings, default 2).
