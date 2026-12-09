/* ================= ORDEN POR TELÉFONO — TOWZ CENTRAL =================
   El despachador toma la llamada: pide nombre y teléfono (sin correo ni cuenta), busca las
   direcciones, cotiza y crea la orden. El precio lo calcula el servidor; aquí solo se muestra.
   Pago: efectivo (con tarjeta no se toman datos por teléfono). */
import { useEffect, useRef, useState } from "react";
import { X, Search, Copy, Check, Loader2 } from "lucide-react";
import { apiCentral, ApiError } from "../services/api";
import { mxn } from "./datos";

type Punto = { texto: string; lat: number; lng: number };
const campo = "w-full h-11 rounded-xl bg-neutral-800 border border-neutral-700 px-3 text-sm text-white placeholder-neutral-500 focus:outline-none focus:border-orange-600";

async function buscarDireccion(q: string): Promise<Punto | null> {
  // Sesgo hacia el área metropolitana de Monterrey; se acepta el primer resultado
  const url = `https://nominatim.openstreetmap.org/search?format=json&limit=1&countrycodes=mx&viewbox=-100.65,25.95,-99.95,25.35&q=${encodeURIComponent(q)}`;
  const r = await fetch(url, { headers: { "Accept-Language": "es" } });
  if (!r.ok) throw new Error("busqueda");
  const j = await r.json();
  return j[0] ? { texto: String(j[0].display_name).split(",").slice(0, 3).join(",").trim(), lat: Number(j[0].lat), lng: Number(j[0].lon) } : null;
}
function haversine(a: Punto, b: Punto) {
  const R = 6371, rad = (x: number) => (x * Math.PI) / 180;
  const dLat = rad(b.lat - a.lat), dLng = rad(b.lng - a.lng);
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(rad(a.lat)) * Math.cos(rad(b.lat)) * Math.sin(dLng / 2) ** 2;
  return 2 * R * Math.asin(Math.sqrt(h));
}
async function kmPorCalle(a: Punto, b: Punto): Promise<number> {
  try {
    const r = await fetch(`https://router.project-osrm.org/route/v1/driving/${a.lng},${a.lat};${b.lng},${b.lat}?overview=false`);
    const j = await r.json();
    if (j.routes?.[0]?.distance) return Math.round(j.routes[0].distance / 100) / 10;
  } catch { /* sin servidor de rutas */ }
  return Math.round(haversine(a, b) * 1.25 * 10) / 10; // aproximación: línea recta + 25%
}
const mensaje = (e: unknown) => {
  if (e instanceof ApiError) {
    const m: Record<string, string> = {
      sin_conexion: "Sin conexión con el servidor.", sin_permiso: "Tu rol no puede crear órdenes por teléfono.",
      folio_oficio_requerido: "Esta organización exige folio de oficio.", metodo_pago_no_permitido: "Ese método de pago no está permitido.",
    };
    return m[e.codigo] ?? `No se pudo completar (${e.codigo}).`;
  }
  return "No se pudo completar.";
};

export default function OrdenTelefono({ onCerrar, onCreada }: { onCerrar: () => void; onCreada: () => void }) {
  const [nombre, setNombre] = useState("");
  const [apellidos, setApellidos] = useState("");
  const [telefono, setTelefono] = useState("");
  const [oTxt, setOTxt] = useState(""); const [dTxt, setDTxt] = useState("");
  const [origen, setOrigen] = useState<Punto | null>(null); const [destino, setDestino] = useState<Punto | null>(null);
  const [buscando, setBuscando] = useState<"o" | "d" | null>(null);
  const [tipo, setTipo] = useState("A");
  const [km, setKm] = useState("");
  const [total, setTotal] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [creando, setCreando] = useState(false);
  const [listo, setListo] = useState<{ total: string; url: string } | null>(null);
  const [copiado, setCopiado] = useState(false);

  const buscar = async (cual: "o" | "d") => {
    const q = (cual === "o" ? oTxt : dTxt).trim();
    if (q.length < 4) return;
    setBuscando(cual); setError("");
    try {
      const p = await buscarDireccion(q);
      if (!p) { setError("No se encontró esa dirección. Agrega colonia o municipio."); return; }
      if (cual === "o") { setOrigen(p); setOTxt(p.texto); } else { setDestino(p); setDTxt(p.texto); }
    } catch { setError("No se pudo buscar la dirección. Revisa la conexión."); }
    finally { setBuscando(null); }
  };

  // Con las dos direcciones, se calcula la distancia (editable) y se pide el precio al servidor
  useEffect(() => {
    if (!origen || !destino) return;
    let vivo = true;
    void kmPorCalle(origen, destino).then(k => { if (vivo) setKm(String(k)); });
    return () => { vivo = false; };
  }, [origen, destino]);
  const reqId = useRef(0);
  useEffect(() => {
    const k = Number(km);
    if (!origen || !destino || !(k > 0)) { setTotal(null); return; }
    const id = ++reqId.current;
    apiCentral.cotizarTelefono({ tipo_unidad: tipo, distancia_km: k, metodo_pago: "efectivo" })
      .then(r => { if (id === reqId.current) { setTotal(r.total_final); setError(""); } })
      .catch(e => { if (id === reqId.current) { setTotal(null); setError(mensaje(e)); } });
  }, [origen, destino, tipo, km]);

  const tel = telefono.replace(/\D/g, "");
  const valido = nombre.trim() && tel.length >= 10 && origen && destino && Number(km) > 0 && total;
  const crear = async () => {
    if (!valido || !origen || !destino) return;
    setCreando(true); setError("");
    try {
      const r = await apiCentral.crearTelefono({
        nombre_pila: nombre.trim(), apellidos: apellidos.trim(), telefono: tel, tipo_unidad: tipo, distancia_km: Number(km), metodo_pago: "efectivo",
        categoria_servicio: "traslado", origen_direccion: origen.texto.slice(0, 300), origen_lat: origen.lat.toFixed(6), origen_lng: origen.lng.toFixed(6),
        destino_direccion: destino.texto.slice(0, 300), destino_lat: destino.lat.toFixed(6), destino_lng: destino.lng.toFixed(6), destino_tipo: "particular",
      });
      setListo({ total: r.total_final, url: r.url_rastreo });
    } catch (e) { setError(mensaje(e)); }
    finally { setCreando(false); }
  };
  const copiar = async () => { if (!listo) return; try { await navigator.clipboard.writeText(listo.url); setCopiado(true); setTimeout(() => setCopiado(false), 2000); } catch { /* */ } };

  return (
    <div className="fixed inset-0 z-[800] flex items-center justify-center bg-black/70 p-4" onClick={onCerrar}>
      <div className="w-full max-w-lg max-h-[92vh] overflow-y-auto bg-neutral-900 border border-neutral-800 rounded-3xl p-6 space-y-4" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <p className="text-white font-bold text-lg">Orden por teléfono</p>
          <button onClick={listo ? onCreada : onCerrar} className="w-9 h-9 rounded-xl bg-neutral-800 border border-neutral-700 flex items-center justify-center"><X className="w-4 h-4 text-neutral-300" /></button>
        </div>

        {listo ? (
          <div className="space-y-4">
            <div className="bg-green-500/10 border border-green-500/30 rounded-2xl p-4">
              <p className="text-green-300 font-bold text-sm">Orden creada · avisando a las grúas cercanas</p>
              <p className="text-neutral-300 text-sm mt-2">Dile al cliente que el total es <b className="text-white">{mxn(Number(listo.total))}</b> en efectivo.</p>
            </div>
            <div>
              <p className="text-neutral-400 text-[11px] font-bold tracking-wider uppercase mb-2">Enlace de rastreo para el cliente</p>
              <div className="flex items-center gap-2">
                <p className="flex-1 min-w-0 truncate text-xs text-neutral-300 bg-neutral-950/60 border border-neutral-800 rounded-xl px-3 py-2.5">{listo.url}</p>
                <button onClick={() => void copiar()} className="h-10 px-3 rounded-xl bg-neutral-800 border border-neutral-700 text-neutral-200 text-xs font-bold flex items-center gap-1.5">
                  {copiado ? <Check className="w-4 h-4 text-green-400" /> : <Copy className="w-4 h-4" />} {copiado ? "Copiado" : "Copiar"}
                </button>
              </div>
            </div>
            <button onClick={onCreada} className="w-full h-11 rounded-xl bg-orange-600 text-white font-bold text-sm">Listo</button>
          </div>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-2">
              <input className={campo} placeholder="Nombre del cliente" value={nombre} onChange={e => setNombre(e.target.value)} />
              <input className={campo} placeholder="Apellidos (opcional)" value={apellidos} onChange={e => setApellidos(e.target.value)} />
            </div>
            <input className={campo} placeholder="Teléfono (10 dígitos)" inputMode="tel" value={telefono} onChange={e => setTelefono(e.target.value)} />
            {([["o", "Dirección de origen", oTxt, setOTxt, origen, setOrigen], ["d", "Dirección de destino", dTxt, setDTxt, destino, setDestino]] as const).map(([k, ph, val, setVal, punto, setPunto]) => (
              <div key={k} className="space-y-1">
                <div className="flex gap-2">
                  <input className={campo} placeholder={ph} value={val}
                    onChange={e => { setVal(e.target.value); setPunto(null); }} onKeyDown={e => { if (e.key === "Enter") void buscar(k); }} />
                  <button onClick={() => void buscar(k)} className="h-11 w-11 shrink-0 rounded-xl bg-neutral-800 border border-neutral-700 flex items-center justify-center active:scale-95">
                    {buscando === k ? <Loader2 className="w-4 h-4 animate-spin text-orange-400" /> : <Search className="w-4 h-4 text-neutral-300" />}
                  </button>
                </div>
                {punto && <p className="text-[11px] text-green-400/80 px-1">Ubicada ({punto.lat.toFixed(4)}, {punto.lng.toFixed(4)})</p>}
              </div>
            ))}
            <div className="grid grid-cols-2 gap-2">
              <select className={campo} value={tipo} onChange={e => setTipo(e.target.value)}>
                <option value="A">Tipo A · ligeros con rampa</option><option value="B">Tipo B · ligeros con grapa</option>
                <option value="C">Tipo C · 3.5 a 10 t</option><option value="D">Tipo D · 10 a 70 t</option>
              </select>
              <input className={campo} placeholder="Distancia (km)" inputMode="decimal" value={km} onChange={e => setKm(e.target.value.replace(",", "."))} />
            </div>
            <div className="bg-neutral-950/60 border border-neutral-800 rounded-2xl p-4 flex items-center justify-between">
              <span className="text-neutral-400 text-xs">Total para el cliente · efectivo</span>
              <span className="text-white text-2xl font-bold">{total ? mxn(Number(total)) : "—"}</span>
            </div>
            {error && <p className="text-red-400 text-xs">{error}</p>}
            <button disabled={!valido || creando} onClick={() => void crear()}
              className="w-full h-12 rounded-xl bg-orange-600 text-white font-bold text-sm disabled:opacity-40 flex items-center justify-center gap-2">
              {creando ? <Loader2 className="w-4 h-4 animate-spin" /> : "Crear orden y avisar a las grúas"}
            </button>
            <p className="text-neutral-600 text-[11px] text-center">Con tarjeta no se toman datos por teléfono. Comparte el enlace de rastreo con el cliente (mensaje o WhatsApp).</p>
          </>
        )}
      </div>
    </div>
  );
}
