/* ================= PANEL DE CONTROL · PRECIOS (conectado al servidor) =================
   Costos, condiciones (recargos) y días festivos. Lo que se guarda aquí es lo que el servidor usa
   en la siguiente cotización: las tres apps ven el cambio al instante. */
import { useCallback, useEffect, useRef, useState } from "react";
import { Plus, Trash2, Upload } from "lucide-react";
import { ApiError, apiCentral, type CondicionesApi, type CostosApi, type FestivoApi, type FiscalApi, type VentanaApi } from "../services/api";
import { Caja, Num, Toggle } from "./PanelUi";

const msg = (e: unknown) => {
  if (!(e instanceof ApiError)) return "No se pudo guardar.";
  if (e.status === 403) return "Solo el superusuario puede cambiar esto.";
  const d = e.detalle as Record<string, unknown> | null;
  const campoFiscal = d && typeof d === "object" ? [d.clave_prod_serv, d.clave_unidad].flat().find(x => typeof x === "string") : undefined;
  if (typeof campoFiscal === "string") return campoFiscal;
  const m: Record<string, string> = {
    sin_conexion: "Sin conexión con el servidor.", fecha_ya_registrada: "Esa fecha ya está registrada.", ventana_no_existe: "Un horario ya no existe: recarga la página.",
    tipo_desconocido: "Tipo de grúa desconocido.", valor_invalido: "Revisa los valores: no pueden ser negativos.", http_400: "Revisa los valores capturados (horarios distintos, porcentajes de 0 a 200).",
  };
  return m[e.codigo] ?? `No se pudo guardar (${e.codigo}).`;
};

/* Barra fija con Guardar/Descartar, solo cuando hay cambios */
function Barra({ sucio, guardando, error, ok, onGuardar, onDescartar, okTexto = "✓ Guardado. La siguiente cotización ya usa estos valores." }: { sucio: boolean; guardando: boolean; error: string; ok: boolean; onGuardar: () => void; onDescartar: () => void; okTexto?: string }) {
  if (!sucio && !ok && !error) return null;
  return (
    <div className={`sticky top-0 z-40 flex items-center justify-between gap-3 rounded-2xl border px-5 py-3 shadow-2xl backdrop-blur-md ${ok && !sucio ? "bg-green-950/90 border-green-700" : "bg-neutral-900/95 border-orange-600/60"}`}>
      <p className={`text-xs font-semibold ${error ? "text-red-400" : ok && !sucio ? "text-green-300" : "text-orange-300"}`}>
        {error || (ok && !sucio ? okTexto : "Tienes cambios sin guardar.")}
      </p>
      {sucio && (
        <div className="flex gap-2">
          <button onClick={onDescartar} disabled={guardando} className="h-9 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-300 text-xs font-bold active:scale-95 transition">Descartar</button>
          <button onClick={onGuardar} disabled={guardando} className="h-9 px-5 rounded-xl bg-orange-600 disabled:opacity-50 text-white text-xs font-bold active:scale-95 transition">{guardando ? "Guardando…" : "Guardar cambios"}</button>
        </div>
      )}
    </div>
  );
}

/* Carga + estado editable + guardado, común a Costos y Condiciones */
function useEditable<T>(cargar: () => Promise<T>, guardar: (v: T) => Promise<T>) {
  const [base, setBase] = useState<T | null>(null);
  const [v, setV] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [ok, setOk] = useState(false);
  const [guardando, setGuardando] = useState(false);
  const recargar = useCallback(() => cargar().then(x => { setBase(x); setV(x); setError(""); }).catch(e => setError(msg(e))), [cargar]);
  useEffect(() => { void recargar(); }, [recargar]);
  const sucio = base !== null && JSON.stringify(v) !== JSON.stringify(base);
  const onGuardar = async () => {
    if (v === null) return;
    setGuardando(true); setError("");
    try { const x = await guardar(v); setBase(x); setV(x); setOk(true); setTimeout(() => setOk(false), 3000); }
    catch (e) { setError(msg(e)); } finally { setGuardando(false); }
  };
  return { v, setV, sucio, error, ok, guardando, onGuardar, onDescartar: () => { setV(base); setError(""); } };
}

/* ================= COSTOS ================= */
const CAMPOS: [keyof CostosApi[string], string][] = [
  ["banderazo", "Banderazo"], ["cargo_minimo", "Cargo mínimo"], ["por_km", "Tarifa por kilómetro"],
  ["maniobra_especial", "Maniobra especial"], ["hora_espera", "Hora de espera"], ["cancelacion", "Cancelación"],
];

export function TabCostosApi() {
  const cargar = useCallback(() => apiCentral.costos(), []);
  const guardar = useCallback((c: CostosApi) => apiCentral.guardarCostos(c), []);
  const e = useEditable<CostosApi>(cargar, guardar);
  if (!e.v) return <p className="text-neutral-500 text-sm">{e.error || "Cargando tarifas…"}</p>;
  const costos = e.v;
  return (
    <div className="space-y-4">
      <Barra {...e} />
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {Object.keys(costos).sort().map(t => (
          <Caja key={t} titulo={`Grúa tipo ${t}`} desc={`Tarifas completas del tipo ${t}`}>
            {CAMPOS.map(([k, et]) => (
              <div key={k} className="flex items-center justify-between gap-3">
                <span className="text-neutral-400 text-xs">{et}</span>
                <div className="flex items-center gap-1"><span className="text-neutral-600 text-xs">$</span>
                  <Num v={Number(costos[t][k])} set={n => e.setV({ ...costos, [t]: { ...costos[t], [k]: String(n) } })} /></div>
              </div>
            ))}
          </Caja>
        ))}
      </div>
      <FiscalCaja />
    </div>
  );
}

/* Facturación: claves del SAT y si el precio ya incluye IVA. Solo el superusuario las ve y las cambia. */
function FiscalCaja() {
  const cargar = useCallback(() => apiCentral.fiscal(), []);
  const guardar = useCallback((c: FiscalApi) => apiCentral.guardarFiscal(c), []);
  const e = useEditable<FiscalApi>(cargar, guardar);
  const campo = "h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white font-mono focus:outline-none focus:border-orange-600";
  return (
    <div className="space-y-4">
      <Barra {...e} okTexto="✓ Guardado. La siguiente factura usa estos valores." />
      <Caja titulo="Facturación (CFDI)" desc="Valores fiscales con los que se timbran las facturas. Tu contador debe confirmar la clave de producto o servicio antes de la primera factura real.">
        {!e.v ? <p className="text-neutral-500 text-xs">{e.error || "Cargando…"}</p> : (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-3">
              <span className="text-neutral-400 text-xs">Clave SAT de producto o servicio (8 dígitos)</span>
              <input value={e.v.clave_prod_serv} inputMode="numeric" maxLength={8} onChange={x => e.setV({ ...e.v!, clave_prod_serv: x.target.value.replace(/\D/g, "") })} className={`${campo} w-32 text-right`} />
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-neutral-400 text-xs">Clave SAT de unidad (por ejemplo E48 = servicio)</span>
              <input value={e.v.clave_unidad} maxLength={3} onChange={x => e.setV({ ...e.v!, clave_unidad: x.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") })} className={`${campo} w-32 text-right`} />
            </div>
            <div className="flex items-center justify-between gap-3">
              <span className="text-neutral-400 text-xs">El precio que paga el cliente ya incluye el IVA (16 %)</span>
              <Toggle on={e.v.precio_incluye_iva} onClick={() => e.setV({ ...e.v!, precio_incluye_iva: !e.v!.precio_incluye_iva })} />
            </div>
          </div>
        )}
      </Caja>
    </div>
  );
}

/* ================= CONDICIONES ================= */
function Ventanas({ tipo, titulo, desc, c, setC, nuevo }: { tipo: "pico" | "nocturno"; titulo: string; desc: string; c: CondicionesApi; setC: (c: CondicionesApi) => void; nuevo: VentanaApi }) {
  const propias = c.ventanas.map((v, i) => ({ v, i })).filter(x => x.v.tipo === tipo);
  const cambiar = (i: number, p: Partial<VentanaApi>) => setC({ ...c, ventanas: c.ventanas.map((v, j) => j === i ? { ...v, ...p } : v) });
  return (
    <Caja titulo={titulo} desc={desc}>
      {propias.map(({ v, i }) => (
        <div key={v.id ?? `n${i}`} className="flex flex-wrap items-center gap-2 bg-neutral-800/60 border border-neutral-700 rounded-xl px-3 py-2.5">
          <Toggle on={v.activo} onClick={() => cambiar(i, { activo: !v.activo })} />
          <input type="time" value={v.desde} onChange={x => cambiar(i, { desde: x.target.value })} className="h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white [color-scheme:dark]" />
          <span className="text-neutral-500 text-xs">a</span>
          <input type="time" value={v.hasta} onChange={x => cambiar(i, { hasta: x.target.value })} className="h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white [color-scheme:dark]" />
          <span className="text-amber-400 text-xs font-bold">máx. +%</span>
          <Num v={Number(v.pct)} max={200} set={n => cambiar(i, { pct: String(n) })} />
          <button onClick={() => setC({ ...c, ventanas: c.ventanas.filter((_, j) => j !== i) })} className="text-red-400 hover:text-red-300 active:scale-95 transition"><Trash2 className="w-4 h-4" /></button>
        </div>
      ))}
      {propias.length === 0 && <p className="text-neutral-600 text-xs">Sin horarios.</p>}
      <button onClick={() => setC({ ...c, ventanas: [...c.ventanas, nuevo] })} className="h-9 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-orange-300 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition"><Plus className="w-4 h-4" /> Agregar horario</button>
    </Caja>
  );
}

export function TabCondicionesApi() {
  const cargar = useCallback(() => apiCentral.condiciones(), []);
  const guardar = useCallback((c: CondicionesApi) => apiCentral.guardarCondiciones(c), []);
  const e = useEditable<CondicionesApi>(cargar, guardar);
  if (!e.v) return <p className="text-neutral-500 text-sm">{e.error || "Cargando condiciones…"}</p>;
  const c = e.v, setC = e.setV;
  return (
    <div className="space-y-4">
      <Barra {...e} />
      <Ventanas tipo="pico" titulo="Hora Pico" desc="El recargo sube poco a poco hasta el máximo a la mitad del horario y vuelve a 0 al terminar. Si dos horarios coinciden, se suman." c={c} setC={setC} nuevo={{ tipo: "pico", desde: "12:00", hasta: "14:00", pct: "10", activo: true }} />
      <Ventanas tipo="nocturno" titulo="Horario Nocturno" desc="Funciona igual que la hora pico. Puede cruzar la medianoche (por ejemplo 22:00 a 06:00)." c={c} setC={setC} nuevo={{ tipo: "nocturno", desde: "22:00", hasta: "06:00", pct: "10", activo: true }} />
      <Caja titulo="Fin De Semana" desc="Aplica desde el viernes a la hora de inicio hasta el lunes a la hora de fin.">
        <div className="flex flex-wrap items-center gap-3">
          <Toggle on={c.fin_semana.activo} onClick={() => setC({ ...c, fin_semana: { ...c.fin_semana, activo: !c.fin_semana.activo } })} />
          <span className="text-neutral-400 text-xs">{c.fin_semana.activo ? "Activado" : "Apagado"}</span>
          <span className="text-neutral-500 text-xs ml-2">Viernes desde</span>
          <input type="time" value={c.fin_semana.inicio} onChange={x => setC({ ...c, fin_semana: { ...c.fin_semana, inicio: x.target.value } })} className="h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white [color-scheme:dark]" />
          <span className="text-neutral-500 text-xs">hasta lunes</span>
          <input type="time" value={c.fin_semana.fin} onChange={x => setC({ ...c, fin_semana: { ...c.fin_semana, fin: x.target.value } })} className="h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white [color-scheme:dark]" />
          <span className="text-amber-400 text-xs font-bold ml-auto">+%</span>
          <Num v={Number(c.fin_semana.pct)} max={200} set={n => setC({ ...c, fin_semana: { ...c.fin_semana, pct: String(n) } })} />
        </div>
      </Caja>
      <Caja titulo="Día Festivo" desc="Las fechas se gestionan en la pestaña Días festivos; aquí solo el % y el interruptor.">
        <div className="flex items-center gap-3">
          <Toggle on={c.festivo.activo} onClick={() => setC({ ...c, festivo: { ...c.festivo, activo: !c.festivo.activo } })} />
          <span className="text-neutral-400 text-xs">{c.festivo.activo ? "Activado" : "Apagado"}</span>
          <span className="text-amber-400 text-xs font-bold ml-auto">+%</span>
          <Num v={Number(c.festivo.pct)} max={200} set={n => setC({ ...c, festivo: { ...c.festivo, pct: String(n) } })} />
        </div>
      </Caja>
      <Caja titulo="Pago En Efectivo" desc="Recargo que se suma al precio cuando el cliente paga en efectivo.">
        <div className="flex items-center gap-3">
          <span className="text-amber-400 text-xs font-bold ml-auto">+%</span>
          <Num v={Number(c.recargo_efectivo_pct)} max={200} set={n => setC({ ...c, recargo_efectivo_pct: String(n) })} />
        </div>
      </Caja>
      <Caja titulo="Pago Semanal A Socios" desc="El día en que se cierra la semana y se calcula lo que se paga a cada socio. Se paga la semana completa anterior a ese día.">
        <div className="flex items-center gap-3">
          <span className="text-neutral-400 text-xs">Día de pago</span>
          <select value={c.payout_dia_semana} onChange={x => setC({ ...c, payout_dia_semana: Number(x.target.value) })} className="h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white [color-scheme:dark]">
            {["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"].map((d, i) => <option key={i} value={i}>{d}</option>)}
          </select>
        </div>
      </Caja>
    </div>
  );
}

/* ================= DÍAS FESTIVOS ================= */
export function TabFestivosApi() {
  const [lista, setLista] = useState<FestivoApi[] | null>(null);
  const [error, setError] = useState("");
  const [anio, setAnio] = useState(""); const [mes, setMes] = useState(""); const [dia, setDia] = useState(""); const [nombre, setNombre] = useState("");
  const fileRef = useRef<HTMLInputElement>(null);
  const cargar = useCallback(() => apiCentral.festivos().then(l => { setLista(l); setError(""); }).catch(e => setError(msg(e))), []);
  useEffect(() => { void cargar(); }, [cargar]);

  const ahora = new Date();
  const hoyISO = ahora.toISOString().slice(0, 10);
  const futuros = (lista ?? []).filter(f => f.fecha >= hoyISO);
  const prox = futuros[0] ? { f: futuros[0], dias: Math.max(0, Math.ceil((new Date(futuros[0].fecha + "T12:00:00").getTime() - ahora.getTime()) / 86400000)) } : null;

  const agregar = async () => {
    const a = Number(anio), m = Number(mes), d = Number(dia);
    if (!nombre.trim() || !a || !m || !d) return;
    const fecha = `${a}-${String(m).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
    try { await apiCentral.agregarFestivo(fecha, nombre.trim()); setAnio(""); setMes(""); setDia(""); setNombre(""); await cargar(); }
    catch (e) { setError(msg(e)); }
  };
  const borrar = async (id: string) => { try { await apiCentral.borrarFestivo(id); await cargar(); } catch (e) { setError(msg(e)); } };
  const importar = (f: File) => f.text().then(async txt => {
    let n = 0, omitidas = 0;
    for (const l of txt.split("\n").slice(1).filter(x => x.trim())) {
      const m = l.match(/^(\d{4})-(\d{2})-(\d{2})[,;]\s*(.+)$/);
      if (!m) { omitidas++; continue; }
      try { await apiCentral.agregarFestivo(`${m[1]}-${m[2]}-${m[3]}`, m[4].trim()); n++; } catch { omitidas++; }
    }
    setError(omitidas ? `Se agregaron ${n}; ${omitidas} se omitieron (repetidas o con formato incorrecto).` : "");
    await cargar();
  });

  const hoy = new Date(); const y = hoy.getFullYear(), mo = hoy.getMonth();
  const primero = new Date(y, mo, 1).getDay(); const nDias = new Date(y, mo + 1, 0).getDate();
  const esFestivo = (d: number) => lista?.find(f => f.fecha === `${y}-${String(mo + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`);
  const caja = "h-10 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600";
  return (
    <div className="space-y-4">
      {error && <p className="text-red-400 text-sm">{error}</p>}
      {prox && (
        <div className="bg-gradient-to-r from-orange-600/20 to-transparent border border-orange-600/40 rounded-2xl p-5">
          <p className="text-orange-300 text-xs font-bold">PRÓXIMO DÍA FESTIVO</p>
          <p className="text-white text-xl font-bold mt-1">{prox.f.conmemoracion}</p>
          <p className="text-orange-400 text-sm mt-0.5">{prox.f.fecha} — en <b>{prox.dias} días</b></p>
        </div>
      )}
      {lista && !prox && <p className="text-amber-300 text-xs">No hay días festivos próximos registrados. Las fechas de 2027 en adelante hay que agregarlas aquí.</p>}
      <Caja titulo="Vista De Calendario" desc="Calendario del mes actual; los días festivos se marcan en naranja.">
        <div className="rounded-2xl border border-neutral-800 overflow-hidden">
          <div className="grid grid-cols-7 bg-neutral-800/60">
            {["Domingo", "Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado"].map(d => (
              <p key={d} className="text-neutral-400 text-[11px] font-bold py-2.5 text-center border-r border-neutral-800 last:border-r-0">{d}</p>
            ))}
          </div>
          <div className="grid grid-cols-7">
            {Array.from({ length: primero }).map((_, i) => <div key={`v${i}`} className="min-h-[72px] bg-neutral-950/40 border-r border-b border-neutral-800" />)}
            {Array.from({ length: nDias }).map((_, i) => {
              const f = esFestivo(i + 1);
              return (
                <div key={i} title={f?.conmemoracion} className={`min-h-[72px] p-2 border-r border-b border-neutral-800 align-top ${f ? "bg-orange-600/15" : ""}`}>
                  <p className={`text-[11px] font-semibold ${f ? "text-orange-400" : "text-neutral-500"}`}>{i + 1}</p>
                  {f && <span className="inline-block mt-1 text-[9px] font-bold text-orange-300 bg-orange-600/25 rounded-full px-1.5 py-0.5 leading-tight">{f.conmemoracion}</span>}
                </div>
              );
            })}
          </div>
        </div>
      </Caja>
      <Caja titulo="Agregar Día Festivo" desc="Año, mes, día y el nombre del evento.">
        <div className="flex flex-wrap items-center gap-2">
          <input value={anio} onChange={e => setAnio(e.target.value)} placeholder="Año" className={`w-20 text-center ${caja}`} />
          <input value={mes} onChange={e => setMes(e.target.value)} placeholder="Mes" className={`w-16 text-center ${caja}`} />
          <input value={dia} onChange={e => setDia(e.target.value)} placeholder="Día" className={`w-16 text-center ${caja}`} />
          <input value={nombre} onChange={e => setNombre(e.target.value)} placeholder="Nombre del evento" className={`flex-1 min-w-40 ${caja}`} />
          <button onClick={agregar} disabled={!nombre.trim()} className="h-10 px-4 rounded-xl bg-orange-600 disabled:bg-neutral-800 disabled:text-neutral-600 text-white text-xs font-bold active:scale-95 transition">Agregar</button>
          <button onClick={() => fileRef.current?.click()} className="h-10 px-4 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition"><Upload className="w-4 h-4" /> Importar CSV</button>
          <input ref={fileRef} type="file" accept=".csv" className="hidden" onChange={e => e.target.files?.[0] && importar(e.target.files[0])} />
        </div>
        <p className="text-neutral-600 text-[10px]">El CSV (formato AAAA-MM-DD,nombre) solo AGREGA fechas nuevas; las existentes no se modifican.</p>
      </Caja>
      <Caja titulo="Días Festivos Registrados" desc="Se pueden borrar, pero no editar ni mover de fecha.">
        <div className="space-y-1.5 max-h-72 overflow-y-auto">
          {lista?.map(f => (
            <div key={f.id} className="flex items-center justify-between bg-neutral-800/60 border border-neutral-700 rounded-xl px-3 py-2">
              <span className="text-neutral-300 text-xs"><b className="text-orange-400">{f.fecha}</b> · {f.conmemoracion}</span>
              <button onClick={() => borrar(f.id)} className="text-red-400 hover:text-red-300 active:scale-95 transition"><Trash2 className="w-4 h-4" /></button>
            </div>
          ))}
          {lista && lista.length === 0 && <p className="text-neutral-600 text-sm">Sin días festivos registrados.</p>}
        </div>
      </Caja>
    </div>
  );
}
