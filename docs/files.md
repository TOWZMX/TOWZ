# Photo upload (files)

App: `apps/archivos`. Every photo the apps take (maneuver evidence, signature, the client's context photo, chat) goes through here.

## How it works

1. The app sends the photo as multipart to `POST /api/archivos/` with `archivo`, `proposito` (`evidencia`, `firma`, `contexto`, `chat`) and `orden` (required except for `contexto` before an order exists).
2. The server checks the file is a real JPEG, PNG or WebP, rejects anything else (SVG, GIF, PDF, scripts), caps the longest side, fixes rotation, **removes metadata such as GPS and device**, and saves a JPEG in the private bucket.
3. It answers `{id, url, ancho, alto}`. The app puts that `url` in the order or evidence fields.
4. The evidence endpoint and order creation accept **only** such addresses: uploaded by the same person, for the right purpose and (when set) the same order. Any other link is refused with a field error, and our own host is written back in.
5. `GET /api/archivos/<id>/<token>/` shows the photo. The token is random and unguessable (same idea as the public tracking link), so web apps can use it in an `<img>` tag with no login header. With a bucket it redirects to a link that expires in 5 minutes; on local disk it streams the file.

## Who may upload what

| Purpose | Who |
|---|---|
| `evidencia`, `firma` | the order's assigned operator (or an admin); order required |
| `contexto` | a client (their own order, or before ordering) |
| `chat` | the order's client or operator, or an admin; order required |

## Editable settings (Django admin, Global configuration)

`foto_max_mb` (8), `foto_lado_max_px` (1600), `foto_calidad_jpeg` (80). The apps still shrink photos first (1:1, 1500 × 1500, JPEG 0.4, Q10 approval needed); the server limits are a safety net.

## Storage setup (Railway or any S3-compatible bucket)

Set these variables on the backend service. Never commit them.

| Variable | Meaning |
|---|---|
| `ARCHIVOS_BUCKET` | bucket name. Without it, uploads answer 503 `almacenamiento_no_configurado` outside debug (Railway's disk is ephemeral). |
| `ARCHIVOS_ENDPOINT_URL` | the provider's S3 endpoint (blank for AWS) |
| `ARCHIVOS_REGION` | region, if the provider asks for one |
| `ARCHIVOS_ACCESS_KEY_ID`, `ARCHIVOS_SECRET_ACCESS_KEY` | bucket credentials |
| `ARCHIVOS_ADDRESSING_STYLE` | `virtual` (default) or `path`, as the provider requires |

The bucket must be **private**. Not tested against a real bucket yet; that is the first thing to check after the bucket exists.

## Assumptions and gaps

- Anyone holding the full address can view a photo (like the tracking link). The alternative, requiring login for every image, breaks `<img>` tags in the web apps.
- Uploaded files that are never attached to an order stay in the bucket. A cleanup job is not built.
- Signatures are stored as photos (an image of the signature), not as vector data.
- No virus scanning; the re-encode to JPEG removes anything that is not pixel data.
