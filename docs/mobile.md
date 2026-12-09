# Android apps (Drive and Cliente)

Both apps are the same React web apps wrapped with **Capacitor 9.1.1**. Nothing in the web build changes: the wrapper only adds an `android/` project to each app and a few modules that stay inert in a browser.

| | Drive | Cliente |
|---|---|---|
| App id | `mx.towz.drive` | `mx.towz.cliente` |
| Name | TOWZ Drive | TOWZ |
| Folder | `apps/drive` | `apps/cliente` |
| Native plugins | background location, push notifications | push notifications |

**Status (9 Dec 2026): the wrappers are generated, configured and synced. No APK has been built or run.** The container has Java but no Android SDK, so nobody has compiled the Android project or tried it on a phone. Treat everything below as untested on a device until you do the first debug run.

## 1. Build a debug APK on your computer

You need: **Node 24** (the Capacitor CLI refuses to run on older Node; `npx -y -p node@24 -- node ./node_modules/@capacitor/cli/bin/capacitor <command>` works without installing it), **Android Studio** (it brings the Android SDK and a JDK), and a phone with USB debugging, or an emulator.

```bash
git clone https://github.com/rzc96/towz-frontend && cd towz-frontend/apps/drive   # or apps/cliente
npm ci
# The address of the API is baked in at build time. Staging:
VITE_API_URL=https://towz-backend-staging.up.railway.app npm run android:sync
npm run android:open        # opens Android Studio on the android/ folder
```

In Android Studio: wait for Gradle to finish syncing, pick the phone or emulator, press Run. Or from the command line:

```bash
cd android && ./gradlew assembleDebug
# APK: android/app/build/outputs/apk/debug/app-debug.apk
```

`npm run android:run` builds, syncs and installs on a connected device in one go.

Rules that avoid the usual surprises:
- Run `npm run android:sync` (not only `cap sync`) after every code change: it rebuilds `dist/` first.
- `VITE_API_URL` must be set on every build. Without it the app has no server and falls back to its demo mode.
- To test against a dev server on your computer, run `LIVE_RELOAD=http://<your-ip>:5173 npx cap sync android` (Node 24). `capacitor.config.ts` reads that variable only for local development; the production build uses the bundled files over HTTPS.

### Backend setting you must add (CORS)

The app loads from `https://localhost` inside the phone, so the browser rules treat that as its own site. On the Railway **backend** service, add these to `CORS_ALLOWED_ORIGINS` (comma-separated, with the three web addresses already there):

```
https://localhost,capacitor://localhost
```

Without it every request from the installed app fails exactly like the "Sin conexión con el servidor" screen we saw on the first staging run.

## 2. What the app does on a phone

### Drive: location with the screen off
- While the driver is **available or on a trip**, Drive starts a foreground service (a fixed notification: "TOWZ Drive en servicio") and receives GPS positions even with the screen off. Android stops delivering location to apps in the background unless that notification exists.
- Positions arrive when the truck has moved at least 15 m. A ping goes to the server at the interval Central sets (5 to 60 s); if the truck is stopped, the last position is repeated at that interval.
- Pings go through the phone's **native HTTP** layer. The Android WebView throttles normal requests after about 5 minutes in the background; native HTTP is not throttled. A 401 falls back to the normal request, which renews the token.
- `android:useLegacyBridge` is on in `capacitor.config.ts`: the plugin needs it, otherwise Android halts location updates after 5 minutes in the background.
- **No `ACCESS_BACKGROUND_LOCATION` permission.** The service is started while the app is open and keeps running with it, which is enough, and it avoids Google's extra background-location review. If the manager wants positions after the driver closes the app completely, that permission and its review would be needed; we don't do that.
- In a browser the old `navigator.geolocation` code runs unchanged, including the demo location control.

### Drive: offline queue
- If the server can't be reached (no signal, 5xx, 408, 429), these are saved on the phone and sent later, **in order**: the trip statuses **maniobra, en_traslado, descenso**, and the location pings (the last 300, sent as one batch with their original times).
- Replay happens when the network comes back, when the app returns to the foreground, and every 15 s while something is pending.
- A transition the server already had applied answers `transicion_invalida`; that counts as sent and the queue moves on. It never sends a status twice once the server has taken it. A rejection that can never work (for example 403) drops that item. Items older than 12 h (statuses) or 6 h (pings) are dropped.
- **Never queued, always live:** accepting an offer, completing the trip, cancelling, releasing. They need the server's answer at that moment. **Completing first sends whatever is still queued** and refuses with "Aún hay pasos del viaje sin enviar" if it can't.
- The queue is deleted on logout so another account can't send it.
- The pure rules are in `src/services/colaOffline.ts` and are tested with Node's own runner (no extra packages): from `apps/drive`, `node --experimental-strip-types --test tests/colaOffline.test.mts` (9 tests).
- **Not tested on a device:** airplane mode in the middle of a trip. Plan: start a trip, switch to airplane mode, press the maniobra, traslado and descenso steps, switch the network back on, and check in Central that the three statuses appear in that order and the order didn't jump or repeat. Then repeat with the app closed in between.

### Push notifications (both apps)
- `src/services/pushNativo.ts` is inert unless the app is running in Capacitor, was built with **`VITE_PUSH_NATIVO=true`**, and a session exists. Set that variable only after step 4 below; without Firebase, Android's push registration fails.
- When active: it asks for permission, gets the phone token and sends `POST /api/dispositivos/` with `{token, plataforma: "android", app: "drive" | "cliente"}`; on logout it calls `POST /api/dispositivos/baja/` first. A token moves to whoever signs in last on that phone.
- The backend sends nothing until Firebase is configured there too (see `docs/integrations.md`).

## 3. Manifest and icons
- Permissions in each `AndroidManifest.xml`: Drive has fine and coarse location, foreground service, foreground service location, camera, notifications. Cliente has fine and coarse location, camera, notifications. Camera is `required="false"` so tablets without one can still install it.
- `allowBackup` is off, and cleartext HTTP is off (the server must be HTTPS).
- Icons and the splash screen were generated from `public/towz-logo-lg.png` on a dark `#0A0A0A` background. They are placeholders for a first build; replace them when the designer delivers the final set.
- The `android/` folders are committed (about 2 MB each; build outputs are ignored by their own `.gitignore`). If you change `capacitor.config.ts` or add a plugin, run `android:sync` and commit what changes under `android/`.

## 4. What Firebase adds
1. Create a Firebase project and register **two** Android apps, with the ids `mx.towz.drive` and `mx.towz.cliente`.
2. Download each app's `google-services.json` and put it at `apps/drive/android/app/google-services.json` and `apps/cliente/android/app/google-services.json`. The Capacitor template applies the Google services plugin only when that file exists. Don't commit these files to a public repo.
3. Build the apps with `VITE_PUSH_NATIVO=true`.
4. On the backend, the Firebase service-account JSON goes in the variable described in `docs/integrations.md`.

## 5. What the Play Console needs (the manager's account)
- A **Google Play developer account** (one-time fee; a company account needs a D-U-N-S number and takes days to verify). Google has required personal accounts created after November 2023 to run a closed test (about 12 testers for 14 days) before publishing to production; that rule changes, so check the Play Console's current requirements before planning dates.
- **App signing:** use Play App Signing. Create an upload keystore, keep it and its passwords in the team's password manager (losing the upload key is recoverable, but slow), and build a signed **AAB** (Android Studio: Build → Generate Signed Bundle) for upload.
- A **privacy policy URL** that is public and covers: account data, location (including that Drive collects it with the screen off), photos and signature of the service, payment data (handled by Conekta), and how long records are kept (for life, per rule Q23).
- The **Data safety form:** location (precise, collected, linked to the account, needed for the service), photos and files, name, email and phone, payment info (processed by Conekta), device ids (push tokens). Nothing is sold; data is encrypted in transit.
- For **Drive**: the foreground-service declaration. Play asks why the app uses a location foreground service: "real-time position of a tow truck while its driver is on duty or on a service". Prepare a short video that shows it.
- **Store listing:** short description (80 characters), full description, an app icon at 512 × 512, a feature graphic at 1024 × 500, at least 2 phone screenshots, a content-rating questionnaire, a target-audience answer, and a contact email.
- The first review of a new developer account commonly takes several days.

## 6. What could not be checked
- No APK was built; no emulator or phone was used. The Gradle build, the permission prompts, the foreground service, the native HTTP ping and the offline replay are all unverified on a device.
- Push needs Firebase and a real phone.
- The logo is used as-is for icons; the adaptive-icon safe zone was judged by eye on a preview.
- iOS is not set up (the Apple account doesn't exist yet).
