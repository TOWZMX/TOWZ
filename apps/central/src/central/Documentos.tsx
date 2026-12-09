/* ================= DOCUMENTOS POR VENCER — TOWZ CENTRAL =================
   Licencias de conductores, pólizas de seguro y tarjetas de circulación de las unidades.
   Un documento vencido bloquea al conductor: no puede ponerse Disponible ni aceptar servicios. */
import { useEffect, useState } from "react";
import { FileWarning, ShieldAlert, ShieldCheck } from "lucide-react";
import { apiCentral, type DocumentosCentralApi } from "../services/api";

type Estado = "vencido" | "por_vencer" | "sin_fecha" | "vigente";
const ESTADOS: { id: Estado; txt: string; cls: string; fila: string }[] = [
  { id: "vencido", txt: "Vencidos", cls: "bg-red-500/20 text-red-300 border-red-500/40", fila: "border-l-red-500" },
  { id: "por_vencer", txt: "Por vencer", cls: "bg-amber-500/20 text-amber-300 border-amber-500/40", fila: "border-l-amber-500" },
  { id: "sin_fecha", txt: "Sin fecha", cls: "bg-neutral-700/40 text-neutral-300 border-neutral-600", fila: "border-l-neutral-600" },
  { id: "vigente", txt: "Vigentes", cls: "bg-green-500/20 text-green-300 border-green-500/40", fila: "border-l-green-500" },
];
const ETIQUETA_ESTADO: Record<string, string> = { vencido: "Vencido", por_vencer: "Por vencer", sin_fecha: "Sin fecha", vigente: "Vigente" };
const fecha = (iso: string | null) => (iso ? new Date(iso + "T12:00:00").toLocaleDateString("es-MX", { day: "numeric", month: "short", year: "numeric" }) : "—");
const cuando = (dias: number | null) =>
  dias === null ? "No hay fecha registrada" : dias < 0 ? `Venció hace ${-dias} ${dias === -1 ? "día" : "días"}` : dias === 0 ? "Vence hoy" : `Vence en ${dias} ${dias === 1 ? "día" : "días"}`;

export default function Documentos() {
  const [activos, setActivos] = useState<Estado[]>(["vencido", "por_vencer"]);
  const [datos, setDatos] = useState<DocumentosCentralApi | null>(null);
  const [error, setError] = useState(false);

  useEffect(() => {
    let vivo = true;
    const cargar = () => apiCentral.documentos(activos.join(","))
      .then(d => { if (vivo) { setDatos(d); setError(false); } })
      .catch(() => { if (vivo) setError(true); });
    void cargar();
    const t = setInterval(cargar, 30000);
    return () => { vivo = false; clearInterval(t); };
  }, [activos]);

  const alternar = (e: Estado) => setActivos(a => (a.includes(e) ? (a.length > 1 ? a.filter(x => x !== e) : a) : [...a, e]));
  const cuenta = (e: Estado) => datos?.documentos.filter(d => d.estado === e).length ?? 0;

  return (
    <div className="h-full overflow-y-auto p-6 lg:p-10 2xl:px-20 space-y-5">
      <div>
        <p className="text-white text-xl font-bold">Documentos de conductores y unidades</p>
        <p className="text-neutral-500 text-xs mt-1">
          Un documento vencido bloquea al conductor: no puede ponerse Disponible ni aceptar servicios. Las fechas se capturan en el administrador de Django (Flotilla → Unidades) y en el perfil del conductor.
        </p>
      </div>

      {datos && (
        <div className={`rounded-2xl border px-4 py-3 text-xs flex items-center gap-2 ${datos.bloqueo_activo ? "bg-green-500/10 border-green-500/30 text-green-300" : "bg-amber-500/10 border-amber-500/30 text-amber-300"}`}>
          {datos.bloqueo_activo ? <ShieldCheck className="w-4 h-4 shrink-0" /> : <ShieldAlert className="w-4 h-4 shrink-0" />}
          {datos.bloqueo_activo
            ? `El bloqueo está activo. Se avisa ${datos.aviso_dias} días antes del vencimiento.`
            : "El bloqueo está apagado: los documentos vencidos solo se avisan, nadie queda bloqueado."}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {ESTADOS.map(e => {
          const on = activos.includes(e.id);
          return (
            <button key={e.id} onClick={() => alternar(e.id)}
              className={`h-10 px-4 rounded-xl border text-xs font-bold active:scale-95 transition ${on ? e.cls : "bg-neutral-900 border-neutral-800 text-neutral-500"}`}>
              {e.txt}{on && datos ? ` · ${cuenta(e.id)}` : ""}
            </button>
          );
        })}
      </div>

      {error && <p className="text-red-400 text-sm">No se pudo leer la lista. Reintentando…</p>}
      {datos && datos.documentos.length === 0 && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <FileWarning className="w-8 h-8 text-green-400 mx-auto mb-2" />
          <p className="text-neutral-300 text-sm font-semibold">No hay documentos en este filtro</p>
          <p className="text-neutral-500 text-xs mt-1">Cambia los filtros de arriba para ver los vigentes o los que no tienen fecha.</p>
        </div>
      )}

      <div className="space-y-2">
        {datos?.documentos.map(d => {
          const e = ESTADOS.find(x => x.id === d.estado) ?? ESTADOS[2];
          return (
            <div key={`${d.tipo}-${d.sujeto_id}-${d.documento}`} className={`bg-neutral-900 border border-neutral-800 border-l-4 ${e.fila} rounded-2xl px-5 py-3.5 flex flex-wrap items-center gap-x-6 gap-y-1`}>
              <div className="min-w-[200px] flex-1">
                <p className="text-white text-sm font-semibold">{d.etiqueta}</p>
                <p className="text-neutral-400 text-xs">{d.tipo === "operador" ? "Conductor" : "Unidad"}: {d.sujeto}</p>
              </div>
              <p className="text-neutral-500 text-xs min-w-[140px]">{d.organizacion || "—"}</p>
              <div className="text-right min-w-[150px]">
                <p className="text-neutral-200 text-sm">{fecha(d.vence)}</p>
                <p className="text-neutral-500 text-[11px]">{cuando(d.dias)}</p>
              </div>
              <span className={`px-2.5 py-1 rounded-lg border text-[11px] font-bold ${e.cls}`}>{ETIQUETA_ESTADO[d.estado] ?? d.estado}</span>
            </div>
          );
        })}
      </div>
    </div>
  );
}
