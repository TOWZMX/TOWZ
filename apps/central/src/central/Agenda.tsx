/* ================= AGENDA — TOWZ CENTRAL v2.0.0 (ZERO-MOCK) =================
   Sin mocks de agenda. Estado vacío elegante. Solo registros reales.
   ============================================================================= */

import { useEffect, useMemo, useState } from "react";
import { Plus, Search, X, BookUser } from "lucide-react";
import { guardarUi, leerUi, NOMBRE_AGENDA, type EntradaAgenda, type RolInterno, type TipoAgenda } from "./datos";
import { agregarEntrada, cargarAgenda, CAMPOS_EXTRA as CAMPOS_EXTRA_BASE, mensajeAgenda } from "./agendaDatos";
import { emitirEvento } from "../utils/syncLog";

const TIPOS: TipoAgenda[] = ["proveedores", "aseguradoras", "dependencias", "municipios", "corralones", "agencias"];
const DIAS_HIST = [7, 30, 90, 180] as const;
const COLOR_TIPO: Record<string, string> = { A: "text-orange-300", B: "text-yellow-300", C: "text-green-300", D: "text-sky-300" };

const CAMPOS_EXTRA = CAMPOS_EXTRA_BASE;

function SubAgenda({ tipo, rol, yo }: { tipo: TipoAgenda; rol: RolInterno; yo: string }) {
  const [version, setVersion] = useState(0);
  const [lista, setLista] = useState<EntradaAgenda[]>([]);
  const [cargando, setCargando] = useState(true);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [diasHist, setDiasHist] = useState<number>(30);
  const [filtroGrua, setFiltroGrua] = useState<"" | "A" | "B" | "C" | "D">("");
  const [alta, setAlta] = useState(false);
  const [nombre, setNombre] = useState("");
  const [contacto, setContacto] = useState("");
  const [extra, setExtra] = useState<Record<string, string>>({});
  const puedeAgregar = rol === "superusuario" || rol === "administrador";

  useEffect(() => {
    let vivo = true;
    cargarAgenda(tipo).then(l => { if (vivo) { setLista(l); setCargando(false); } }).catch(e => { if (vivo) { setError(mensajeAgenda(e)); setCargando(false); } });
    return () => { vivo = false; };
  }, [tipo, version]);
  const filtrada = useMemo(() => lista.filter(e => {
    if (filtroGrua && (e.extra.Tipo ?? "") !== filtroGrua) return false;
    const t = q.trim().toLowerCase();
    return !t || (e.nombre + " " + e.contacto + " " + Object.values(e.extra).join(" ")).toLowerCase().includes(t);
  }), [lista, q, filtroGrua]);

  const stats = useMemo(() => ({
    activos: lista.length,
    contactadosSemana: 0,
    viajes: 0,
    top: [] as EntradaAgenda[],
  }), [lista, diasHist]);

  const guardar = async () => {
    if (!nombre.trim() || !contacto.trim()) return;
    try {
      await agregarEntrada(tipo, { nombre: nombre.trim(), contacto: contacto.trim(), extra: Object.fromEntries(Object.entries(extra).filter(([, v]) => v.trim())) });
    } catch (e) { setError(mensajeAgenda(e)); return; }
    emitirEvento("agenda_alta", "central", { tipo, nombre: nombre.trim(), de: yo });
    setError(""); setAlta(false); setNombre(""); setContacto(""); setExtra({}); setVersion(v => v + 1);
  };

  return (
    <div className="space-y-4">
      <div className="grid gap-3" style={{ gridTemplateColumns: "repeat(auto-fit, minmax(230px, 1fr))" }}>
        {[
          ["Activos En El Sistema", String(stats.activos)],
          ["Contactados Esta Semana", String(stats.contactadosSemana)],
          ["Viajes Concretados (Histórico)", String(stats.viajes)],
          ["Periodo De Ranking", `${diasHist} días`],
        ].map(([k, v]) => (
          <div key={k} className="bg-neutral-900 border border-neutral-800 rounded-2xl p-4">
            <p className="text-neutral-500 text-[11px]">{k}</p><p className="text-white text-2xl font-bold mt-1">{v}</p>
          </div>
        ))}
      </div>

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-52">
          <Search className="w-4 h-4 absolute left-3 top-1/2 -translate-y-1/2 text-neutral-500" />
          <input value={q} onChange={e => setQ(e.target.value)} placeholder={`Buscar en ${NOMBRE_AGENDA[tipo].toLowerCase()} por nombre o contacto…`}
            className="w-full h-10 rounded-xl bg-neutral-900 border border-neutral-800 pl-9 pr-3 text-sm text-white focus:outline-none focus:border-orange-600" />
        </div>
        {tipo === "proveedores" && (
          <div className="flex items-center gap-1.5">
            <span className="text-neutral-500 text-[11px]">Tipo de grúa:</span>
            {(["", "A", "B", "C", "D"] as const).map(t => (
              <button key={t || "todas"} onClick={() => setFiltroGrua(t)}
                className={`h-9 px-3 rounded-xl text-xs font-bold border active:scale-95 transition ${filtroGrua === t ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-900 border-neutral-800 text-neutral-400"}`}>
                {t || "Todas"}
              </button>
            ))}
          </div>
        )}
        {puedeAgregar && (
          <button onClick={() => setAlta(true)} className="h-10 px-4 rounded-xl bg-orange-600 text-white text-xs font-bold flex items-center gap-1.5 active:scale-95 transition">
            <Plus className="w-4 h-4" /> Agregar
          </button>
        )}
      </div>

      {error && <p className="text-red-400 text-sm">{error}</p>}
      {cargando && <p className="text-neutral-500 text-sm">Cargando…</p>}
      {!cargando && lista.length === 0 && (
        <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-8 text-center">
          <div className="w-14 h-14 rounded-2xl bg-orange-600/10 border border-orange-600/30 flex items-center justify-center mx-auto mb-3">
            <BookUser className="w-7 h-7 text-orange-400" />
          </div>
          <p className="text-neutral-400 text-sm font-semibold">Sin Registros en {NOMBRE_AGENDA[tipo]}</p>
          <p className="text-neutral-600 text-xs mt-1 max-w-md mx-auto">
            La agenda se llenará cuando agregues registros manualmente o importes un CSV desde el Panel de Control.
          </p>
        </div>
      )}

      {lista.length > 0 && (
        <>
          <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-4">
            <div className="flex items-center gap-2 mb-2">
              <p className="text-neutral-400 text-xs font-bold">MÁS CONTACTADOS</p>
              {DIAS_HIST.map(d => (
                <button key={d} onClick={() => setDiasHist(d)}
                  className={`h-7 px-2.5 rounded-lg text-[11px] font-bold border active:scale-95 transition ${diasHist === d ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-800 border-neutral-700 text-neutral-400"}`}>{d}d</button>
              ))}
            </div>
            <div className="flex flex-wrap gap-2">
              {stats.top.map(e => (
                <span key={e.id} className="text-xs bg-neutral-800 border border-neutral-700 rounded-full px-3 py-1.5 text-neutral-300">
                  {e.nombre} · <b className="text-orange-400">{Math.round(e.contactos * 180 / diasHist)}</b>
                </span>
              ))}
              {stats.top.length === 0 && <p className="text-neutral-600 text-xs">Sin registros con contactos aún.</p>}
            </div>
          </div>

          <div className="bg-neutral-900 border border-neutral-800 rounded-2xl overflow-hidden">
            <table className="w-full text-sm">
              <thead><tr className="text-left text-neutral-500 text-[11px] border-b border-neutral-800">
                {["Nombre", "Contacto", ...CAMPOS_EXTRA[tipo], "Contactos", "Alta"].map(h => <th key={h} className="px-4 py-3 font-medium">{h}</th>)}
              </tr></thead>
              <tbody>
                {filtrada.map(e => (
                  <tr key={e.id} className="border-b border-neutral-800/60 hover:bg-neutral-800/40">
                    <td className="px-4 py-2.5 text-neutral-200 text-xs font-semibold">{e.nombre}</td>
                    <td className="px-4 py-2.5 text-neutral-400 text-xs">{e.contacto}</td>
                    {CAMPOS_EXTRA[tipo].map(c => (
                      <td key={c} className={`px-4 py-2.5 text-xs ${c === "Tipo" ? `font-bold ${COLOR_TIPO[e.extra[c]] ?? "text-neutral-400"}` : "text-neutral-400"}`}>{e.extra[c] || "—"}</td>
                    ))}
                    <td className="px-4 py-2.5 text-orange-300 text-xs font-bold">{e.contactos}</td>
                    <td className="px-4 py-2.5 text-neutral-500 text-xs">{e.creado}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {filtrada.length === 0 && <p className="p-6 text-center text-neutral-500 text-sm">Sin registros.</p>}
          </div>
        </>
      )}

      {alta && (
        <div className="fixed inset-0 z-[900] flex items-center justify-center bg-black/60" onClick={() => setAlta(false)}>
          <div className="w-[420px] max-w-[92vw] max-h-[86vh] overflow-y-auto bg-neutral-900 border border-neutral-700 rounded-2xl shadow-2xl p-5 space-y-3" onClick={e => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <p className="text-white font-bold">Agregar a {NOMBRE_AGENDA[tipo]}</p>
              <button onClick={() => { setAlta(false); setError(""); }} className="active:scale-95 transition"><X className="w-4 h-4 text-neutral-500" /></button>
            </div>
            {error && <p className="text-red-400 text-xs">{error}</p>}
            <input value={nombre} onChange={e => setNombre(e.target.value)} placeholder="Nombre / razón social *"
              className="w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600" />
            <input value={contacto} onChange={e => setContacto(e.target.value)} placeholder="Teléfono de contacto *"
              className="w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600" />
            {CAMPOS_EXTRA[tipo].map(c => (
              <input key={c} value={extra[c] ?? ""} onChange={e => setExtra(x => ({ ...x, [c]: e.target.value }))} placeholder={c}
                className="w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white focus:outline-none focus:border-orange-600" />
            ))}
            {tipo === "proveedores" && (
              <p className="text-neutral-500 text-[10px]">La papelería se valida en el alta documental del proveedor.</p>
            )}
            <button onClick={guardar} disabled={!nombre.trim() || !contacto.trim()}
              className="w-full h-11 rounded-xl bg-orange-600 disabled:bg-neutral-800 disabled:text-neutral-600 text-white text-sm font-bold active:scale-95 transition">Guardar en la agenda</button>
          </div>
        </div>
      )}
    </div>
  );
}

export default function Agenda({ rol, yo }: { rol: RolInterno; yo: string }) {
  const [tipo, setTipoState] = useState<TipoAgenda>(() => leerUi().agendaTipo || "proveedores");
  const setTipo = (t: TipoAgenda) => { setTipoState(t); guardarUi({ agendaTipo: t }); };
  return (
    <div className="h-full overflow-y-auto p-6 lg:p-10 2xl:px-20 space-y-4">
      <div className="flex flex-wrap gap-2">
        {TIPOS.map(t => (
          <button key={t} onClick={() => setTipo(t)}
            className={`h-10 px-4 rounded-xl text-xs font-bold border active:scale-95 transition ${tipo === t ? "bg-orange-600 border-orange-500 text-white" : "bg-neutral-900 border-neutral-800 text-neutral-400 hover:border-neutral-600"}`}>
            {NOMBRE_AGENDA[t]}
          </button>
        ))}
      </div>
      <SubAgenda key={tipo} tipo={tipo} rol={rol} yo={yo} />
    </div>
  );
}
