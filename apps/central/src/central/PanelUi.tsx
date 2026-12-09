/* Piezas de interfaz compartidas por las pestañas del Panel de Control. */

export const Caja = ({ titulo, desc, children }: { titulo: string; desc?: string; children: React.ReactNode }) => (
  <div className="bg-neutral-900 border border-neutral-800 rounded-2xl p-5 space-y-3">
    <div><p className="text-white font-bold text-sm">{titulo}</p>{desc && <p className="text-neutral-500 text-[11px] mt-0.5">{desc}</p>}</div>
    {children}
  </div>
);
export const Toggle = ({ on, onClick }: { on: boolean; onClick: () => void }) => (
  <button onClick={onClick} className={`w-12 h-7 rounded-full relative transition active:scale-95 ${on ? "bg-orange-600" : "bg-neutral-700"}`}>
    <span className={`absolute top-1 w-5 h-5 rounded-full bg-white transition-all ${on ? "left-6" : "left-1"}`} />
  </button>
);
export const Num = ({ v, set, min = 0, max = 99999 }: { v: number; set: (n: number) => void; min?: number; max?: number }) => (
  <input type="number" value={v} min={min} max={max} onChange={e => set(Math.max(min, Math.min(max, Number(e.target.value) || 0)))}
    className="w-24 h-9 rounded-lg bg-neutral-800 border border-neutral-700 px-2 text-sm text-white text-right focus:outline-none focus:border-orange-600" />
);

