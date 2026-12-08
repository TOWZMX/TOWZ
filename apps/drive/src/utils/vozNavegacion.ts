/* ================= Beeps de navegación — TOWZ Drive =================
   Avisos sonoros CORTOS (WebAudio) de la app del conductor:
   - beepLlegada(): aviso de proximidad al destino (<100 m / umbral).
   - beepNotificacion(): aviso de NUEVA SOLICITUD de viaje.
   v12: se eliminó TODA la voz hablada (speechSynthesis / hablarInstruccion)
   y el botón/estado de silencio (`towz_drive_voz_mute`) — ya no hay voz ni
   preferencia de mute persistida en la app. */

/* ===== Beeps: WebAudio ===== */
let audioCtx: AudioContext | null = null;
function beep(frecuencia: number, veces: number) {
  try {
    const AC = window.AudioContext ?? (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
    if (!AC) return;
    audioCtx = audioCtx ?? new AC();
    if (audioCtx.state === "suspended") void audioCtx.resume();
    for (let i = 0; i < veces; i++) {
      const t0 = audioCtx.currentTime + i * 0.22;
      const osc = audioCtx.createOscillator();
      const gain = audioCtx.createGain();
      osc.type = "sine"; osc.frequency.value = frecuencia;
      gain.gain.setValueAtTime(0.0001, t0);
      gain.gain.exponentialRampToValueAtTime(0.25, t0 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, t0 + 0.18);
      osc.connect(gain).connect(audioCtx.destination);
      osc.start(t0); osc.stop(t0 + 0.2);
    }
  } catch { /* sin audio disponible */ }
}

/* Beep de LLEGADA: al activarse el botón de proximidad (<100 m del destino) */
export function beepLlegada() { beep(1180, 3); }
/* Beep de NOTIFICACIÓN: nueva solicitud de viaje entrante */
export function beepNotificacion() { beep(980, 2); }
