/* ================= CHAT FLOTANTE cliente ↔ conductor (v11) — TEMA CLIENTE =================
   Ventana flotante (NO pantalla completa) anclada ABAJO, altura máx ~65% del
   frame con scroll interno. Coherente con el estilo del panel de tracking de
   esta app (neutral-900, acentos naranja). El CLIENTE puede adjuntar FOTOS
   (input file con capture + compresión cuadrada 1:1, máx 1500×1500, JPEG 0.6 —
   mismo pipeline que la evidencia del conductor en Drive). La lógica (bus,
   historial, censura) vive en src/utils/chatComun.ts — esto es SOLO la vista.
   v12: SIN botón X — tocar FUERA de la ventana (overlay) la cierra; márgenes
   laterales estándar de la app (left/right-5, bottom-5). */

import { useEffect, useRef, useState } from "react";
import { Send, X, MessageCircle, Camera } from "lucide-react";
import { AVISO_ARCHIVADO, comprimirImagenCuadrada, type ChatMensaje } from "../utils/chatComun";

/* Botón de ACCESO al chat (sustituye al botón de llamada) con badge de no leídos */
export function BotonChat({ onClick, noLeidos, titulo = "Chat con el conductor", clase = "relative w-11 h-11", claseIcono = "w-5 h-5" }: {
  onClick: () => void; noLeidos: number; titulo?: string; clase?: string; claseIcono?: string;
}) {
  return (
    <button onClick={onClick} title={titulo}
      className={`rounded-full bg-neutral-800 border border-orange-900/60 flex items-center justify-center shrink-0 active:scale-95 transition ${clase}`}>
      <MessageCircle className={`${claseIcono} text-orange-500`} />
      {/* v13: badge de NO LEÍDOS = círculo ROJO en la esquina SUPERIOR
          IZQUIERDA del botón, con el contador dentro */}
      {noLeidos > 0 && (
        <span className="absolute -top-1 -left-1 min-w-[18px] h-[18px] px-1 rounded-full bg-red-600 border border-red-400 text-white text-[10px] font-bold flex items-center justify-center">
          {noLeidos > 9 ? "9+" : noLeidos}
        </span>
      )}
    </button>
  );
}

export default function ChatFlotante({ titulo, mensajes, activo, onEnviar, onEnviarFoto, onCerrar }: {
  titulo: string; mensajes: ChatMensaje[]; activo: boolean;
  onEnviar: (texto: string) => void; onEnviarFoto: (foto: string) => void; onCerrar: () => void;
}) {
  const [texto, setTexto] = useState("");
  const [fotoGrande, setFotoGrande] = useState<string | null>(null); // miniatura ampliable al tocarla
  const [comprimiendo, setComprimiendo] = useState(false);
  const listaRef = useRef<HTMLDivElement>(null);
  const archivoRef = useRef<HTMLInputElement>(null);

  /* Auto-scroll al último mensaje */
  useEffect(() => {
    const el = listaRef.current;
    if (el) el.scrollTop = el.scrollHeight;
  }, [mensajes.length, activo]);

  const enviar = () => {
    const limpio = texto.trim();
    if (!limpio || !activo) return;
    onEnviar(limpio);
    setTexto("");
  };

  /* Adjuntar foto: input[type=file][accept="image/*"][capture] (abre la cámara
     en móvil y el selector en escritorio) + compresión cuadrada 1:1 JPEG 0.6 */
  const alElegirArchivo = async (archivo: File | null) => {
    if (!archivo || !activo) return;
    setComprimiendo(true);
    try { onEnviarFoto(await comprimirImagenCuadrada(archivo)); }
    catch { /* archivo ilegible: se ignora sin romper el chat */ }
    finally { setComprimiendo(false); if (archivoRef.current) archivoRef.current.value = ""; }
  };

  return (
    <>
      {/* v12: OVERLAY clickeable — tocar FUERA de la ventana cierra el chat
          (el clic dentro NO cierra); ya no hay botón X en el encabezado */}
      <div className="absolute inset-0 z-[890] bg-neutral-950/40" onClick={onCerrar} />
      <div className="absolute bottom-5 left-5 right-5 z-[900] max-h-[65%] flex flex-col bg-neutral-900/95 border border-orange-900/60 rounded-2xl shadow-2xl overflow-hidden">
      {/* Encabezado: solo el título (v12: se cierra tocando fuera de la ventana) */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-neutral-800 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <MessageCircle className="w-4 h-4 text-orange-500 shrink-0" />
          <span className="text-white text-sm font-semibold truncate">{titulo}</span>
          {!activo && <span className="text-neutral-500 text-[10px] shrink-0">· archivado</span>}
        </div>
      </div>

      {/* Lista de mensajes: propios (cliente) a la derecha, ajenos a la izquierda */}
      <div ref={listaRef} className="flex-1 overflow-y-auto px-3 py-3 space-y-2 min-h-[120px]">
        {mensajes.length === 0 && (
          <p className="text-neutral-500 text-xs text-center py-4">Sin mensajes todavía. La conversación queda guardada entre servicios con este conductor.</p>
        )}
        {mensajes.map((m, i) => m.de === "sistema" ? (
          /* Aviso LOCAL (censura): centrado, ámbar — nunca viaja por el bus */
          <div key={`${m.ts}-${i}`} className="mx-auto max-w-[90%] rounded-xl bg-amber-500/10 border border-amber-500/40 px-3 py-2 text-amber-300 text-[11px] text-center leading-relaxed">
            {m.texto}
          </div>
        ) : (
          <div key={`${m.ts}-${i}`} className={`flex ${m.de === "cliente" ? "justify-end" : "justify-start"}`}>
            <div className={`max-w-[80%] rounded-2xl px-3 py-2 ${m.de === "cliente"
              ? "bg-orange-600 border border-orange-500 text-white rounded-br-sm"
              : "bg-neutral-800 border border-neutral-700 text-neutral-100 rounded-bl-sm"}`}>
              {m.texto && <p className="text-sm leading-snug break-words whitespace-pre-wrap">{m.texto}</p>}
              {m.foto && (
                <button onClick={() => setFotoGrande(m.foto!)} className="block active:scale-[0.98] transition" title="Tocar para ampliar">
                  <img src={m.foto} alt="Foto del chat" className="rounded-xl w-32 h-32 object-cover" />
                </button>
              )}
              <div className={`text-[9px] mt-1 text-right ${m.de === "cliente" ? "text-orange-200" : "text-neutral-500"}`}>
                {new Date(m.ts).toLocaleTimeString("es-MX", { hour: "2-digit", minute: "2-digit" })}
              </div>
            </div>
          </div>
        ))}
        {/* Conexión rota: al cancelar/concluir el viaje la conversación se archiva */}
        {!activo && (
          <div className="mx-auto max-w-[90%] rounded-xl bg-neutral-800/80 border border-neutral-700 px-3 py-2 text-neutral-400 text-[11px] text-center leading-relaxed">
            {AVISO_ARCHIVADO}
          </div>
        )}
      </div>

      {/* Caja de texto + adjuntar foto (SOLO cliente) + botón de enviar */}
      <div className="flex items-center gap-2 px-3 pb-3 shrink-0">
        <input ref={archivoRef} type="file" accept="image/*" capture="environment" className="hidden"
          onChange={e => alElegirArchivo(e.target.files?.[0] ?? null)} />
        <button onClick={() => archivoRef.current?.click()} disabled={!activo || comprimiendo} title="Adjuntar foto"
          className="w-11 h-11 rounded-xl bg-neutral-800 border border-orange-900/50 flex items-center justify-center shrink-0 active:scale-95 transition disabled:opacity-40">
          <Camera className="w-4 h-4 text-orange-500" />
        </button>
        <input
          value={texto}
          onChange={e => setTexto(e.target.value)}
          onKeyDown={e => { if (e.key === "Enter") enviar(); }}
          disabled={!activo}
          placeholder={activo ? (comprimiendo ? "Comprimiendo foto…" : "Escribe un mensaje…") : "Servicio terminado"}
          className="flex-1 h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-white text-sm placeholder:text-neutral-500 focus:outline-none focus:border-orange-600 disabled:opacity-50"
        />
        <button onClick={enviar} disabled={!activo || !texto.trim()} title="Enviar mensaje"
          className="w-11 h-11 rounded-xl bg-orange-600 border border-orange-500 flex items-center justify-center shrink-0 active:scale-95 transition disabled:opacity-40">
          <Send className="w-4 h-4 text-white" />
        </button>
      </div>

      {/* Visor de foto ampliada (miniatura tocada) */}
      {fotoGrande && (
        <div className="absolute inset-0 z-10 bg-black/95 flex items-center justify-center p-3" onClick={() => setFotoGrande(null)}>
          <img src={fotoGrande} alt="Foto ampliada" className="max-w-full max-h-full rounded-xl object-contain" />
          <button className="absolute top-3 right-3 w-9 h-9 rounded-full bg-neutral-800 border border-orange-900/60 flex items-center justify-center active:scale-95 transition" title="Cerrar foto">
            <X className="w-4 h-4 text-white" />
          </button>
        </div>
      )}
      </div>
    </>
  );
}
