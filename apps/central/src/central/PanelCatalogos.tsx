/* ================= PANEL DE CONTROL · VEHÍCULOS E INDUSTRIAL (conectados al servidor) =================
   Catálogo de marcas y modelos con el que las apps llenan la evidencia. Nada se borra: «Desactivar» lo oculta de las apps. */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Plus, Search, Upload } from "lucide-react";
import { ApiError, apiCentral, type VehiculoApi, type VehiculoNuevoApi } from "../services/api";
import { Caja } from "./PanelUi";
import { parsearLineaCsv } from "./agendaDatos";

type Segmento = "civil" | "industrial";
const MOSTRAR = 200; // el catálogo trae cientos de renglones: se pintan los primeros y el buscador acota
const ERRORES: Record<string, string> = {
  vehiculo_ya_existe: "Ese vehículo ya está en el catálogo.", sin_conexion: "Sin conexión con el servidor.",
  sin_filas: "El archivo no trae filas.", demasiadas_filas: "El archivo trae demasiadas filas (máximo 3,000).",
};
function mensaje(e: unknown): string {
  if (!(e instanceof ApiError)) return "No se pudo completar.";
  if (e.status === 403) return "Solo un administrador puede cambiar el catálogo.";
  const d = e.detalle as Record<string, unknown> | null;
  const campo = d && typeof d === "object" ? Object.values(d).flat().find(x => typeof x === "string") : undefined;
  return ERRORES[e.codigo] ?? (typeof campo === "string" ? campo.replaceAll("_", " ") : `No se pudo completar (${e.codigo}).`);
}

/** Filas del CSV de la diseñadora: civil = Marca, Modelo, Tipo, Rango de Años · industrial = Marca, Modelo, Tipo, Rodaje, Peso. */
function filasVehiculos(segmento: Segmento, txt: string): VehiculoNuevoApi[] {
  const limpio = txt.charCodeAt(0) === 0xFEFF ? txt.slice(1) : txt;
  return limpio.split(/\r?\n/).slice(1).filter(l => l.trim()).map(l => {
    const c = parsearLineaCsv(l).map(x => x.trim());
    if (segmento === "civil") {
      const m = /^(\d{4})\s*[–-]\s*(\d{4})$/.exec(c[3] ?? "") ?? /^(\d{4})$/.exec(c[3] ?? "");
      return { segmento, marca: c[0] ?? "", modelo: c[1] ?? "", categoria: c[2] ?? "", desde: m ? Number(m[1]) : null, hasta: m ? Number(m[2] ?? m[1]) : null };
    }
    const peso = /^(\d+(?:\.\d+)?)/.exec(c[4] ?? "");
    return { segmento, marca: c[0] ?? "", modelo: c[1] ?? "", categoria: c[2] ?? "", rodaje: c[3] ?? "", peso_ton: peso ? peso[1] : null };
  });
}

export function TabCatalogoApi({ tipo }: { tipo: Segmento }) {
  const titulo = tipo === "civil" ? "Vehículos" : "Equipo industrial";
  const [lista, setLista] = useState<VehiculoApi[] | null>(null);
  const [q, setQ] = useState("");
  const [error, setError] = useState("");
  const [aviso, setAviso] = useState("");
  const [f, setF] = useState({ marca: "", modelo: "", categoria: "", desde: "", hasta: "", rodaje: "", peso: "" });
  const [guardando, setGuardando] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const cargar = useCallback(() => apiCentral.vehiculos(tipo).then(l => { setLista(l); setError(""); }).catch(e => setError(mensaje(e))), [tipo]);
  useEffect(() => { setLista(null); void cargar(); }, [cargar]);

  const filtrada = useMemo(() => {
    const t = q.trim().toLowerCase();
    return (lista ?? []).filter(v => !t || `${v.marca} ${v.modelo} ${v.categoria}`.toLowerCase().includes(t));
  }, [lista, q]);

  const agregar = async () => {
    setGuardando(true); setError(""); setAviso("");
    try {
      const nuevo: VehiculoNuevoApi = { segmento: tipo, marca: f.marca.trim(), modelo: f.modelo.trim(), categoria: f.categoria.trim() };
      if (tipo === "civil") { nuevo.desde = f.desde ? Number(f.desde) : null; nuevo.hasta = f.hasta ? Number(f.hasta) : null; }
      else { nuevo.rodaje = f.rodaje.trim(); nuevo.peso_ton = f.peso ? f.peso : null; }
      await apiCentral.agregarVehiculo(nuevo);
      setF({ marca: "", modelo: "", categoria: "", desde: "", hasta: "", rodaje: "", peso: "" });
      setAviso("Vehículo agregado."); await cargar();
    } catch (e) { setError(mensaje(e)); } finally { setGuardando(false); }
  };
  const alternar = async (v: VehiculoApi) => {
    setError(""); setAviso("");
    try { await apiCentral.cambiarVehiculo(v.id, { activo: !v.activo }); await cargar(); } catch (e) { setError(mensaje(e)); }
  };
  const importar = async (archivo: File) => {
    setError(""); setAviso("");
    try {
      const r = await apiCentral.importarVehiculos(filasVehiculos(tipo, await archivo.text()));
      setAviso(`Se agregaron ${r.agregados}${r.omitidos ? `, ${r.omitidos} ya estaban` : ""}${r.errores.length ? `, ${r.errores.length} con error (fila ${r.errores.slice(0, 5).map(x => x.fila).join(", ")}${r.errores.length > 5 ? "…" : ""})` : ""}.`);
      await cargar();
    } catch (e) { setError(mensaje(e)); }
  };

  const inp = "h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600";
  const listo = f.marca.trim() && f.modelo.trim();
  return (
    <div className="space-y-4">
      <Caja titulo={titulo} desc={`Catálogo de ${titulo.toLowerCase()} que usan las apps. ${lista ? `${lista.filter(v => v.activo).length} activos de ${lista.length}.` : ""}`}>
        <div className="flex flex-wrap gap-2">
          <input value={f.marca} onChange={e => setF({ ...f, marca: e.target.value })} placeholder="Marca *" className={`${inp} flex-1 min-w-32`} />
          <input value={f.modelo} onChange={e => setF({ ...f, modelo: e.target.value })} placeholder="Modelo *" className={`${inp} flex-1 min-w-32`} />
          <input value={f.categoria} onChange={e => setF({ ...f, categoria: e.target.value })} placeholder="Tipo / categoría" className={`${inp} flex-1 min-w-40`} />
          {tipo === "civil" ? (<>
            <input value={f.desde} onChange={e => setF({ ...f, desde: e.target.value.replace(/\D/g, "").slice(0, 4) })} placeholder="Año desde" inputMode="numeric" className={`${inp} w-28`} />
            <input value={f.hasta} onChange={e => setF({ ...f, hasta: e.target.value.replace(/\D/g, "").slice(0, 4) })} placeholder="Año hasta" inputMode="numeric" className={`${inp} w-28`} />
          </>) : (<>
            <input value={f.rodaje} onChange={e => setF({ ...f, rodaje: e.target.value })} placeholder="Rodaje (ruedas, orugas…)" className={`${inp} w-48`} />
            <input value={f.peso} onChange={e => setF({ ...f, peso: e.target.value.replace(/[^\d.]/g, "") })} placeholder="Peso (ton)" inputMode="decimal" className={`${inp} w-28`} />
          </>)}
          <button onClick={() => void agregar()} disabled={!listo || guardando}
            className="h-10 px-4 rounded-xl bg-orange-600 disabled:bg-neutral-800 disabled:text-neutral-600 text-white text-xs font-bold flex items-center gap-1.5 active:scale-95 transition"><Plus className="w-4 h-4" /> Agregar</button>
          <button onClick={() => fileRef.current?.click()} className="h-10 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition"><Upload className="w-4 h-4" /> Importar CSV</button>
          <input ref={fileRef} type="file" accept=".csv" className="hidden" onChange={e => { const a = e.target.files?.[0]; if (a) void importar(a); e.target.value = ""; }} />
        </div>
        <p className="text-neutral-600 text-[10px]">
          CSV con encabezado y columnas: {tipo === "civil" ? "Marca, Modelo, Tipo de Vehículo, Rango de Años (ej. 1981 – 1984)" : "Marca, Modelo, Tipo, Rodaje, Peso (ej. 8.8 t)"}. Los que ya existen se omiten.
        </p>
        {error && <p className="text-red-400 text-xs bg-red-500/10 border border-red-500/30 rounded-xl px-3 py-2">{error}</p>}
        {aviso && !error && <p className="text-green-400 text-xs bg-green-500/10 border border-green-500/30 rounded-xl px-3 py-2">{aviso}</p>}
        <div className="relative">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder={`Buscar en ${titulo.toLowerCase()}…`} className={`${inp} w-full pl-9`} />
        </div>
        <div className="space-y-1.5 max-h-[46vh] overflow-y-auto">
          {filtrada.slice(0, MOSTRAR).map(v => (
            <div key={v.id} className={`flex items-center justify-between gap-3 bg-neutral-800/60 border border-neutral-700 rounded-xl px-3 py-2 ${v.activo ? "" : "opacity-50"}`}>
              <span className="text-neutral-300 text-xs min-w-0">
                <b className="text-white">{v.marca} {v.modelo}</b>
                <span className="text-neutral-500"> · {[v.categoria, v.desde ? `${v.desde}${v.hasta && v.hasta !== v.desde ? ` – ${v.hasta}` : ""}` : "", v.rodaje, v.peso_ton ? `${Number(v.peso_ton)} t` : ""].filter(Boolean).join(" · ")}</span>
              </span>
              <button onClick={() => void alternar(v)} className="shrink-0 text-[10px] font-bold text-neutral-400 hover:text-orange-400 transition">{v.activo ? "Desactivar" : "Activar"}</button>
            </div>
          ))}
          {lista === null && !error && <p className="text-neutral-500 text-sm text-center py-4">Cargando…</p>}
          {lista !== null && filtrada.length === 0 && <p className="text-neutral-500 text-sm text-center py-4">{lista.length === 0 ? "Catálogo vacío." : "Sin resultados."}</p>}
          {filtrada.length > MOSTRAR && <p className="text-neutral-600 text-[10px] text-center py-2">Se muestran {MOSTRAR} de {filtrada.length}. Usa el buscador para acotar.</p>}
        </div>
      </Caja>
    </div>
  );
}
