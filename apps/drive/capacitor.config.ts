import type { CapacitorConfig } from "@capacitor/cli";

/* Android wrapper (Capacitor). The app is the same web build served from the phone itself
   (https://localhost inside the WebView) and talks to the backend named in VITE_API_URL at build time.
   LIVE_RELOAD (local development only): `LIVE_RELOAD=http://192.168.1.20:5173 npx cap run android`
   loads the dev server instead of the bundled build; cleartext is allowed only in that case. */
const liveReload = process.env.LIVE_RELOAD;

const config: CapacitorConfig = {
  appId: "mx.towz.drive",
  appName: "TOWZ Drive",
  webDir: "dist",
  android: {
    // Needed by the background-location plugin: without it Android halts location updates after 5 minutes
    useLegacyBridge: true,
    allowMixedContent: false,
  },
  server: liveReload
    ? { url: liveReload, cleartext: liveReload.startsWith("http://") }
    : { androidScheme: "https" },
  plugins: {
    PushNotifications: { presentationOptions: ["badge", "sound", "alert"] },
  },
};

export default config;
