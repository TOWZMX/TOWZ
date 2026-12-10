import { useEffect, useState, type JSX } from "react";
import { AlertTriangle } from "lucide-react";
import { apiDrive, hayApi, textoDocumento, type DocumentoAviso } from "../../services/api";

type Fila = DocumentoAviso & { tipo: "operador" | "unidad"; sujeto: string; sujeto_id: string };

/** Franja del portal del socio: documentos vencidos, por vencer o sin fecha de sus operadores y unidades. */
export default function AvisosDocumentos(): JSX.Element | null {
  const [filas, setFilas] = useState<Fila[]>([]);
  const [bloqueo, setBloqueo] = useState(true);
  const [abierto, setAbierto] = useState(false);

  useEffect(() => {
    if (!hayApi) return;
    let vivo = true;
    apiDrive.documentosSocio().then(r => { if (vivo) { setFilas(r.documentos); setBloqueo(r.bloqueo_activo); } }).catch(() => { /* sin aviso si el servidor no responde */ });
    return () => { vivo = false; };
  }, []);

  if (filas.length === 0) return null;
  const vencidos = filas.filter(f => f.estado === "vencido").length;
  const grave = vencidos > 0 && bloqueo;
  return (
    <div className={`border-b px-4 py-2 text-sm ${grave ? "bg-red-950/60 border-red-900 text-red-100" : "bg-amber-950/50 border-amber-900 text-amber-100"}`} role="alert">
      <button type="button" className="flex items-center gap-2 w-full text-left" onClick={() => setAbierto(v => !v)} aria-expanded={abierto}>
        <AlertTriangle className="size-4 shrink-0" />
        <span className="flex-1">
          {vencidos > 0
            ? `${vencidos} documento${vencidos === 1 ? "" : "s"} vencido${vencidos === 1 ? "" : "s"}${bloqueo ? ": esas unidades u operadores no pueden ponerse disponibles" : ""}.`
            : `${filas.length} documento${filas.length === 1 ? "" : "s"} por vencer o sin fecha.`}
        </span>
        <span className="text-xs underline">{abierto ? "Ocultar" : "Ver detalle"}</span>
      </button>
      {abierto && (
        <ul className="mt-2 space-y-1 pl-6 list-disc">
          {filas.map(f => <li key={`${f.tipo}-${f.sujeto_id}-${f.documento}`}><strong>{f.sujeto}</strong> · {textoDocumento(f)}</li>)}
        </ul>
      )}
    </div>
  );
}
