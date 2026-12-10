import { useState, useEffect, useMemo, useCallback } from "react";
import type { Usuario, UnidadFlotilla, Organizacion } from "../../types/towzSchema";
import { db, realtime, registrarCredencialLocal, hayBackend } from "../../services/towzStorage";
import { formatTituloTowz } from "../../utils/formato";
import { seleccionarFoto } from "../../utils/foto";
import { hayApi } from "../../services/api";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Truck,
  Users,
  UserPlus,
  Phone,
  CreditCard,
  IdCard,
  Smartphone,
  Info,
  Camera,
  Ticket,
  Send,
  X,
  CheckCircle2,
} from "lucide-react";

/* ALTA DE OPERADORES: por diseño del contrato v2.0 la realiza TOWZ CENTRAL
   (alta inicial y gestión de accesos). El formulario local queda DESACTIVADO
   — el código se conserva intacto por si el producto habilita altas locales */
const ALTA_LOCAL_OPERADOR = false;

interface UnidadesOperadoresProps {
  usuario: Usuario;
  unidades: UnidadFlotilla[];
  operadores: Usuario[];
  organizacion: Organizacion | null;
  onActualizarUnidades: () => void;
  onActualizarOperadores: () => void;
  onModoOperador: () => void;
}

function badgeEstatusUnidad(estatus: UnidadFlotilla["estatus_operativo"]) {
  const map: Record<string, { color: string; label: string }> = {
    disponible: { color: "bg-orange-500/20 text-orange-400 border-orange-500/30", label: "Disponible" },
    en_ruta_origen: { color: "bg-yellow-500/20 text-yellow-400 border-yellow-500/30", label: "En Ruta Origen" },
    en_ruta_destino: { color: "bg-green-500/20 text-green-400 border-green-500/30", label: "En Ruta Destino" },
    en_maniobra: { color: "bg-blue-500/20 text-blue-400 border-blue-500/30", label: "En Maniobra" },
    pausa_combustible: { color: "bg-red-500/20 text-red-400 border-red-500/30", label: "Pausa Combustible" },
    pausa_tecnica: { color: "bg-red-500/20 text-red-400 border-red-500/30", label: "Pausa Técnica" },
    falla: { color: "bg-red-600/20 text-red-500 border-red-600/30", label: "Falla" },
    desconectado: { color: "bg-neutral-600/20 text-neutral-400 border-neutral-600/30", label: "Desconectado" },
  };
  const conf = map[estatus] ?? { color: "bg-neutral-600/20 text-neutral-400", label: estatus };
  return <Badge className={`${conf.color} hover:${conf.color} capitalize`}>{conf.label}</Badge>;
}

export default function UnidadesOperadores({
  usuario,
  unidades,
  operadores,
  organizacion,
  onActualizarUnidades,
  onActualizarOperadores,
  onModoOperador,
}: UnidadesOperadoresProps): React.JSX.Element {
  const [mostrarFormOperador, setMostrarFormOperador] = useState(false);
  const [nuevoOp, setNuevoOp] = useState({
    nombre_pila: "",
    apellidos: "",
    correo: "",
    telefono: "",
    password: "",
    licencia_numero: "",
    licencia_vigencia: "",
    clabe_operador: "",
  });
  const [msgForm, setMsgForm] = useState<string | null>(null);
  const [esMovil, setEsMovil] = useState(false);
  /* Ticket de cambio de directriz de pago → TOWZ Central (ventana flotante) */
  const [ticketAbierto, setTicketAbierto] = useState(false);
  const [ticketTipo, setTicketTipo] = useState<"porcentaje" | "cuota_fija" | "manual_efectivo">("porcentaje");
  const [ticketValor, setTicketValor] = useState("");
  const [ticketComentario, setTicketComentario] = useState("");
  const [ticketError, setTicketError] = useState("");
  const [ticketEnviando, setTicketEnviando] = useState(false);
  const [ticketEnviado, setTicketEnviado] = useState<string | null>(null);

  useEffect(() => {
    const check = () => {
      setEsMovil(window.innerWidth < 768 && navigator.maxTouchPoints > 0);
    };
    check();
    window.addEventListener("resize", check);
    return () => window.removeEventListener("resize", check);
  }, []);

  const misOperadores = useMemo(
    () => operadores.filter((op) => op.parent_socio_id === usuario.id && op.rol === "operador"),
    [operadores, usuario.id]
  );

  /* REGLA 1:1 (decisión de producto 2026-12-08): un operador solo puede tener
     UNA unidad asignada. Al asignarlo a una unidad se desliga automáticamente
     de cualquier otra; en el selector los operadores ocupados aparecen
     deshabilitados con la unidad que ya tienen */
  const unidadDeOperador = useMemo(() => {
    const m = new Map<string, string>(); // operadorId → núm. económico de SU unidad
    for (const u of unidades) if (u.operador_actual_id) m.set(u.operador_actual_id, u.numero_economico);
    return m;
  }, [unidades]);

  const asignarOperador = useCallback(
    async (unidadId: string, operadorId: string | null) => {
      if (hayApi) return; // con el servidor, las asignaciones se hacen en TOWZ Central
      const unidad = unidades.find((u) => u.id === unidadId);
      if (!unidad) return;
      if (operadorId) {
        const otras = unidades.filter((u) => u.id !== unidadId && u.operador_actual_id === operadorId);
        for (const o of otras) {
          await db.unidades.actualizarEstatus(o.id, o.estatus_operativo, { operador_actual_id: undefined });
        }
      }
      await db.unidades.actualizarEstatus(unidadId, unidad.estatus_operativo, {
        operador_actual_id: operadorId ?? undefined,
      });
      onActualizarUnidades();
    },
    [unidades, onActualizarUnidades]
  );

  /* FOTO OBLIGATORIA de unidad y de operador (se sube aquí en local; con
     backend la captura es parte del alta en TOWZ Central) */
  const subirFotoUnidad = useCallback(async (u: UnidadFlotilla) => {
    if (hayApi) return;
    const dataUrl = await seleccionarFoto(640);
    if (!dataUrl) return;
    await db.unidades.guardar({ ...u, foto_url: dataUrl });
    onActualizarUnidades();
  }, [onActualizarUnidades]);

  const subirFotoOperador = useCallback(async (op: Usuario) => {
    if (hayApi) return;
    const dataUrl = await seleccionarFoto(480);
    if (!dataUrl) return;
    await db.usuarios.guardar({ ...op, avatar_url: dataUrl });
    onActualizarOperadores();
  }, [onActualizarOperadores]);

  const guardarOperador = useCallback(async () => {
    if (!nuevoOp.nombre_pila.trim() || !nuevoOp.correo.trim() || !nuevoOp.telefono.trim()) {
      setMsgForm("Completa los campos obligatorios: nombre, correo y teléfono.");
      return;
    }
    if (nuevoOp.clabe_operador && nuevoOp.clabe_operador.length !== 18) {
      setMsgForm("La CLABE debe tener exactamente 18 dígitos.");
      return;
    }
    /* Sin backend el operador entra con contraseña local (SHA-256 + sal); con
       backend la credencial la provisiona el servidor en el alta */
    if (!hayBackend && nuevoOp.password.trim().length < 8) {
      setMsgForm("Define una contraseña inicial de al menos 8 caracteres para que el operador pueda entrar.");
      return;
    }
    const operador: Usuario = {
      id: crypto.randomUUID(),
      organizacion_id: usuario.organizacion_id,
      parent_socio_id: usuario.id,
      rol: "operador",
      nombre_pila: nuevoOp.nombre_pila.trim(),
      apellidos: nuevoOp.apellidos.trim(),
      correo: nuevoOp.correo.trim().toLowerCase(),
      telefono: nuevoOp.telefono.trim(),
      licencia_numero: nuevoOp.licencia_numero.trim() || undefined,
      licencia_vigencia: nuevoOp.licencia_vigencia || undefined,
      clabe_operador: nuevoOp.clabe_operador.trim() || undefined,
      permiso_facturacion: false,
      acceso_app_cliente: false,
      acceso_portal_viewer: false,
      es_operador_activo: false,
      activo: true,
    };
    try {
      await db.usuarios.guardar(operador);
      /* Credencial de acceso (solo modo local; con backend la emite el servidor) */
      if (!hayBackend) await registrarCredencialLocal(operador.correo, nuevoOp.password.trim());
      setMsgForm("Operador registrado correctamente.");
      setNuevoOp({
        nombre_pila: "",
        apellidos: "",
        correo: "",
        telefono: "",
        password: "",
        licencia_numero: "",
        licencia_vigencia: "",
        clabe_operador: "",
      });
      setMostrarFormOperador(false);
      onActualizarOperadores();
    } catch {
      setMsgForm("Error al guardar el operador. Intenta de nuevo.");
    }
  }, [nuevoOp, usuario.organizacion_id, usuario.id, onActualizarOperadores]);

  /* Enviar ticket de cambio de directriz: queda en auditoría (auditoria_log)
     y viaja por el bus realtime "ticket_central" — TOWZ Central lo recibe
     en vivo (con backend configurado, el adapter lo publica al servidor) */
  const enviarTicket = useCallback(async () => {
    setTicketError("");
    if (ticketTipo !== "manual_efectivo") {
      const v = Number(ticketValor);
      if (!ticketValor || isNaN(v) || v <= 0) {
        setTicketError(ticketTipo === "porcentaje" ? "Indica el porcentaje propuesto (mayor a 0)." : "Indica la cuota propuesta en pesos (mayor a 0).");
        return;
      }
      if (ticketTipo === "porcentaje" && v > 100) { setTicketError("El porcentaje no puede ser mayor a 100."); return; }
    }
    setTicketEnviando(true);
    const folio = `TKT-${Date.now().toString(36).toUpperCase()}`;
    const detalle = {
      folio,
      tipo_solicitud: "cambio_directriz_pago",
      organizacion_id: usuario.organizacion_id,
      directriz_actual: {
        tipo: organizacion?.payout_operador_tipo ?? null,
        valor: organizacion?.payout_operador_valor ?? null,
      },
      directriz_solicitada: {
        tipo: ticketTipo,
        valor: ticketTipo === "manual_efectivo" ? null : Number(ticketValor),
      },
      comentario: ticketComentario.trim() || null,
    };
    try {
      await db.logs.registrar({
        usuario_id: usuario.id, usuario_rol: "socio_flotilla", app_origen: "drive",
        accion: "ticket_cambio_directriz_pago", folio_relacionado: folio, detalle_json: detalle,
      });
      realtime.publicar({ tipo: "ticket_central", payload: detalle, origen: "drive", ts: new Date().toISOString() });
      setTicketEnviado(folio);
      setTicketComentario(""); setTicketValor("");
    } catch {
      setTicketError("No se pudo enviar el ticket. Intenta de nuevo.");
    } finally {
      setTicketEnviando(false);
    }
  }, [ticketTipo, ticketValor, ticketComentario, usuario.id, usuario.organizacion_id, organizacion]);

  const directrizTexto = useMemo(() => {
    if (!organizacion) return null;
    const tipo = organizacion.payout_operador_tipo;
    const valor = organizacion.payout_operador_valor;
    if (tipo === "porcentaje" && valor != null) {
      return `Porcentaje por Carrera ${valor}%`;
    }
    if (tipo === "cuota_fija" && valor != null) {
      return `Cuota Fija $${valor.toLocaleString("es-MX")} por Traslado`;
    }
    if (tipo === "manual_efectivo") {
      return "Pago Manual en Efectivo";
    }
    return null;
  }, [organizacion]);

  return (
    <div className="flex flex-col gap-3 px-5 pb-5 pt-5 max-w-5xl mx-auto">
      <h2 className="text-xl font-bold text-white">
        {formatTituloTowz("unidades y operadores")}
      </h2>
      {hayApi && (
        <p className="text-xs text-neutral-400 -mt-1">Aquí ves tu flotilla en tiempo real. Para dar de alta o cambiar unidades, operadores y asignaciones, escribe a TOWZ Central.</p>
      )}

      {/* Mis Unidades */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-white">
            <Truck className="size-5 text-[#FF6B00]" />
            {formatTituloTowz("mis unidades")}
          </CardTitle>
          <CardDescription className="text-neutral-400">
            {formatTituloTowz("gestiona tus grúas y asigna operadores")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {unidades.length === 0 ? (
            <div className="text-center py-8">
              <Truck className="size-10 text-neutral-600 mx-auto mb-3" />
              <p className="text-neutral-400 text-sm">
                {formatTituloTowz("aún no tienes unidades registradas — se dan de alta en oficinas de towz")}
              </p>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="border-b border-neutral-800 text-left">
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("foto")}</th>
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("placas")}</th>
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("núm. económico")}</th>
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("tipo")}</th>
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("marca / modelo")}</th>
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("póliza")}</th>
                    <th className="pb-2 text-neutral-400 font-medium pr-4">{formatTituloTowz("estatus")}</th>
                    <th className="pb-2 text-neutral-400 font-medium">{formatTituloTowz("operador")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-neutral-800">
                  {unidades.map((u) => (
                    <tr key={u.id} className="hover:bg-neutral-800/30">
                      <td className="py-3 pr-4">
                        <button
                          onClick={() => void subirFotoUnidad(u)}
                          disabled={hayApi}
                          title={u.foto_url ? "Cambiar foto de la unidad" : "Foto OBLIGATORIA — toca para subirla"}
                          className={`relative block size-11 rounded-xl overflow-hidden border transition ${
                            u.foto_url ? "border-neutral-700" : "border-amber-500/60 border-dashed"
                          }`}
                        >
                          {u.foto_url ? (
                            <img src={u.foto_url} alt={`Unidad ${u.numero_economico}`} className="size-full object-cover" />
                          ) : (
                            <span className="size-full flex items-center justify-center bg-amber-500/10">
                              <Camera className="size-4 text-amber-400" />
                            </span>
                          )}
                        </button>
                      </td>
                      <td className="py-3 text-white font-mono">{u.placas}</td>
                      <td className="py-3 text-white">{u.numero_economico}</td>
                      <td className="py-3 text-white">{u.tipo_unidad_clave}</td>
                      <td className="py-3 text-neutral-300">{u.marca_modelo_anio}</td>
                      <td className="py-3 text-neutral-300">
                        {u.poliza_seguro_url ? (
                          <a href={u.poliza_seguro_url} target="_blank" rel="noopener noreferrer" className="text-[#FF6B00] hover:underline">
                            Ver
                          </a>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="py-3">{badgeEstatusUnidad(u.estatus_operativo)}</td>
                      <td className="py-3">
                        <Select
                          value={u.operador_actual_id ?? "__ninguno__"}
                          disabled={hayApi}
                          onValueChange={(v) => asignarOperador(u.id, v === "__ninguno__" ? null : v)}
                        >
                          <SelectTrigger className="bg-neutral-950 border-neutral-800 text-white h-8 w-[160px] text-xs">
                            <SelectValue placeholder="Sin asignar" />
                          </SelectTrigger>
                          <SelectContent className="bg-neutral-900 border-neutral-800">
                            <SelectItem value="__ninguno__" className="text-neutral-400 text-xs">
                              Sin asignar
                            </SelectItem>
                            {misOperadores.map((op) => {
                              const ocupadoEn = unidadDeOperador.get(op.id);
                              const esElDeEsta = u.operador_actual_id === op.id;
                              /* 1:1 — ocupado en otra unidad → deshabilitado */
                              return (
                                <SelectItem
                                  key={op.id}
                                  value={op.id}
                                  disabled={!!ocupadoEn && !esElDeEsta}
                                  className="text-white text-xs"
                                >
                                  {op.nombre_pila} {op.apellidos}
                                  {ocupadoEn && !esElDeEsta ? `  ·  en ${ocupadoEn}` : ""}
                                </SelectItem>
                              );
                            })}
                          </SelectContent>
                        </Select>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Mis Operadores */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-white">
            <Users className="size-5 text-[#FF6B00]" />
            {formatTituloTowz("mis operadores")}
          </CardTitle>
          <CardDescription className="text-neutral-400">
            {formatTituloTowz("conductores asignados a tu flotilla")}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {misOperadores.length === 0 ? (
            <div className="text-center py-6">
              <Users className="size-10 text-neutral-600 mx-auto mb-3" />
              <p className="text-neutral-400 text-sm">
                {formatTituloTowz("aún no tienes operadores registrados.")}
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {misOperadores.map((op) => (
                <div
                  key={op.id}
                  className="rounded-2xl border border-neutral-800 bg-neutral-950 p-5 space-y-4"
                >
                  {/* Encabezado: foto grande + identidad */}
                  <div className="flex items-center gap-4">
                    <button
                      onClick={() => void subirFotoOperador(op)}
                      disabled={hayApi}
                      title={op.avatar_url ? "Cambiar foto del operador" : "Foto OBLIGATORIA — toca para subirla"}
                      className={`relative shrink-0 size-16 rounded-full overflow-hidden flex items-center justify-center font-bold text-2xl transition border-2 ${
                        op.avatar_url
                          ? "border-neutral-700"
                          : "bg-[#FF6B00]/20 text-[#FF6B00] border-amber-500/50 border-dashed"
                      }`}
                    >
                      {op.avatar_url ? (
                        <img src={op.avatar_url} alt={op.nombre_pila} className="size-full object-cover" />
                      ) : (
                        op.nombre_pila.charAt(0)
                      )}
                    </button>
                    <div className="min-w-0">
                      <p className="text-white font-semibold text-base leading-tight">{op.nombre_pila} {op.apellidos}</p>
                      <p className="text-neutral-500 text-sm truncate">{op.correo}</p>
                      {!op.avatar_url && (
                        <span className="inline-block mt-1 text-[10px] text-amber-400 border border-amber-500/40 bg-amber-500/10 rounded-full px-2 py-0.5">
                          {formatTituloTowz("foto pendiente")}
                        </span>
                      )}
                    </div>
                  </div>
                  {/* Unidad asignada (regla 1:1) */}
                  <div className="rounded-xl bg-neutral-900 border border-neutral-800 px-4 py-3 flex items-center gap-3">
                    <Truck className="size-5 shrink-0 text-[#FF6B00]" />
                    <div>
                      <p className="text-neutral-500 text-[11px] uppercase tracking-wide">{formatTituloTowz("unidad asignada")}</p>
                      <p className="text-white text-sm font-medium">
                        {unidadDeOperador.get(op.id) ?? formatTituloTowz("sin unidad asignada")}
                      </p>
                    </div>
                  </div>
                  {/* Datos del operador */}
                  <div className="grid grid-cols-1 gap-2 text-sm text-neutral-400">
                    {op.telefono && (
                      <span className="flex items-center gap-2">
                        <Phone className="size-4 shrink-0" /> {op.telefono}
                      </span>
                    )}
                    {op.licencia_numero && (
                      <span className="flex items-center gap-2">
                        <IdCard className="size-4 shrink-0" />
                        Lic: {op.licencia_numero}
                        {op.licencia_vigencia && <span className="text-neutral-500">· vig. {op.licencia_vigencia}</span>}
                      </span>
                    )}
                    {op.clabe_operador && (
                      <span className="flex items-center gap-2">
                        <CreditCard className="size-4 shrink-0" /> CLABE: ...{op.clabe_operador.slice(-4)}
                      </span>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}

          {/* ALTA VIA TOWZ CENTRAL (contrato v2.0): el botón local queda
              oculto tras la bandera ALTA_LOCAL_OPERADOR; la nota explica la vía */}
          {!ALTA_LOCAL_OPERADOR && (
            <p className="mt-4 text-xs text-neutral-500 flex items-center gap-2">
              <Info className="size-3.5 shrink-0 text-[#FF6B00]" />
              {formatTituloTowz("el alta de operadores la realiza towz central — solicítala con tu ejecutivo de cuenta.")}
            </p>
          )}

          {ALTA_LOCAL_OPERADOR && (
          <Button
            onClick={() => setMostrarFormOperador((v) => !v)}
            className="mt-4 bg-neutral-800 text-white hover:bg-neutral-700 rounded-xl border border-neutral-700"
          >
            <UserPlus className="size-4 mr-1" />
            {mostrarFormOperador
              ? formatTituloTowz("cancelar")
              : formatTituloTowz("registrar operador")}
          </Button>
          )}

          {ALTA_LOCAL_OPERADOR && mostrarFormOperador && (
            <div className="mt-4 rounded-xl border border-neutral-800 bg-neutral-950 p-4 space-y-3">
              <h4 className="text-white font-medium text-sm">
                {formatTituloTowz("alta de operador")}
              </h4>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("nombre")} *</Label>
                  <Input
                    value={nuevoOp.nombre_pila}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, nombre_pila: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                    placeholder="Nombre de pila"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("apellidos")}</Label>
                  <Input
                    value={nuevoOp.apellidos}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, apellidos: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                    placeholder="Apellidos"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("correo")} *</Label>
                  <Input
                    type="email"
                    value={nuevoOp.correo}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, correo: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                    placeholder="correo@ejemplo.com"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("teléfono")} *</Label>
                  <Input
                    type="tel"
                    value={nuevoOp.telefono}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, telefono: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                    placeholder="81XXXXXXXX"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">
                    {formatTituloTowz("contraseña inicial")} {!hayBackend && "*"}
                  </Label>
                  <Input
                    type="password"
                    value={nuevoOp.password}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, password: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                    placeholder={hayBackend ? "La define TOWZ Central" : "Mínimo 8 caracteres"}
                    disabled={hayBackend}
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("licencia número")}</Label>
                  <Input
                    value={nuevoOp.licencia_numero}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, licencia_numero: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                    placeholder="Número de licencia"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("licencia vigencia")}</Label>
                  <Input
                    type="date"
                    value={nuevoOp.licencia_vigencia}
                    onChange={(e) => setNuevoOp((p) => ({ ...p, licencia_vigencia: e.target.value }))}
                    className="bg-neutral-900 border-neutral-800 text-white h-10"
                  />
                </div>
                <div className="space-y-1 md:col-span-2">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("clabe (18 dígitos)")}</Label>
                  <Input
                    value={nuevoOp.clabe_operador}
                    onChange={(e) => {
                      const v = e.target.value.replace(/\D/g, "").slice(0, 18);
                      setNuevoOp((p) => ({ ...p, clabe_operador: v }));
                    }}
                    className="bg-neutral-900 border-neutral-800 text-white h-10 font-mono"
                    placeholder="000000000000000000"
                    maxLength={18}
                  />
                </div>
              </div>
              <Button
                onClick={guardarOperador}
                className="bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 rounded-xl h-12 w-full"
              >
                {formatTituloTowz("guardar operador")}
              </Button>
              {msgForm && (
                <p className={`text-sm ${msgForm.includes("correctamente") ? "text-green-400" : "text-red-400"}`}>
                  {msgForm}
                </p>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Directriz de Pago Interna — la fija TOWZ Central; el socio puede
          PEDIR un cambio mediante ticket (ventana flotante) que viaja por el
          bus realtime y queda en auditoría (con backend: POST al servidor) */}
      {directrizTexto && (
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-white">
              <Info className="size-5 text-[#FF6B00]" />
              {formatTituloTowz("directriz de pago interna")}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <p className="text-white font-medium">{directrizTexto}</p>
            <p className="text-neutral-400">
              {organizacion?.payout_dispersion_auto
                ? formatTituloTowz("dispersión automática spei a la clabe del operador.")
                : formatTituloTowz("dispersión manual: el socio realiza el pago al operador.")}
            </p>
            <Button
              onClick={() => { setTicketEnviado(null); setTicketAbierto(true); }}
              className="bg-neutral-800 text-white hover:bg-neutral-700 rounded-xl border border-neutral-700"
            >
              <Ticket className="size-4 mr-1" />
              {formatTituloTowz("pedir cambio de directriz")}
            </Button>
          </CardContent>
        </Card>
      )}

      {/* ===== VENTANA FLOTANTE: TICKET DE CAMBIO DE DIRECTRIZ → TOWZ CENTRAL ===== */}
      {ticketAbierto && (
        <div className="fixed inset-0 z-[1200] bg-black/70 backdrop-blur-sm flex items-center justify-center p-5"
          onClick={() => setTicketAbierto(false)}>
          <div className="w-full max-w-md rounded-3xl bg-neutral-900 border border-neutral-800 p-6 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between">
              <h3 className="text-white font-bold text-base flex items-center gap-2">
                <Ticket className="size-5 text-[#FF6B00]" />
                {formatTituloTowz("ticket para towz central")}
              </h3>
              <button onClick={() => setTicketAbierto(false)} className="text-neutral-400 hover:text-white transition">
                <X className="size-5" />
              </button>
            </div>

            {ticketEnviado ? (
              <div className="space-y-3 text-center py-4">
                <CheckCircle2 className="size-12 text-green-400 mx-auto" />
                <p className="text-white font-medium">{formatTituloTowz("ticket enviado a towz central")}</p>
                <p className="text-neutral-400 text-sm">
                  {formatTituloTowz("folio")}: <span className="font-mono text-[#FF6B00]">{ticketEnviado}</span>
                </p>
                <p className="text-neutral-500 text-xs">
                  {formatTituloTowz("tu ejecutivo de cuenta lo revisará y aplicará el cambio de directriz.")}
                </p>
                <Button
                  onClick={() => setTicketAbierto(false)}
                  className="bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 rounded-xl h-11 w-full"
                >
                  {formatTituloTowz("entendido")}
                </Button>
              </div>
            ) : (
              <div className="space-y-3">
                <p className="text-neutral-400 text-xs">
                  {formatTituloTowz("directriz actual")}: <span className="text-white">{directrizTexto}</span>
                </p>
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("nueva directriz solicitada")}</Label>
                  <Select value={ticketTipo} onValueChange={(v) => setTicketTipo(v as typeof ticketTipo)}>
                    <SelectTrigger className="bg-neutral-950 border-neutral-800 text-white h-11">
                      <SelectValue />
                    </SelectTrigger>
                    <SelectContent className="bg-neutral-900 border-neutral-800">
                      <SelectItem value="porcentaje" className="text-white">{formatTituloTowz("porcentaje por carrera")}</SelectItem>
                      <SelectItem value="cuota_fija" className="text-white">{formatTituloTowz("cuota fija por traslado")}</SelectItem>
                      <SelectItem value="manual_efectivo" className="text-white">{formatTituloTowz("pago manual en efectivo")}</SelectItem>
                    </SelectContent>
                  </Select>
                </div>
                {ticketTipo !== "manual_efectivo" && (
                  <div className="space-y-1">
                    <Label className="text-neutral-400 text-xs">
                      {ticketTipo === "porcentaje" ? formatTituloTowz("porcentaje propuesto (%)") : formatTituloTowz("cuota propuesta ($ mxn)")}
                    </Label>
                    <Input
                      type="number" min="0" value={ticketValor}
                      onChange={(e) => setTicketValor(e.target.value)}
                      className="bg-neutral-950 border-neutral-800 text-white h-11"
                      placeholder={ticketTipo === "porcentaje" ? "Ej. 45" : "Ej. 350"}
                    />
                  </div>
                )}
                <div className="space-y-1">
                  <Label className="text-neutral-400 text-xs">{formatTituloTowz("mensaje para central")}</Label>
                  <textarea
                    value={ticketComentario}
                    onChange={(e) => setTicketComentario(e.target.value)}
                    rows={3}
                    className="w-full rounded-xl bg-neutral-950 border border-neutral-800 text-white p-3 text-sm outline-none focus:border-[#FF6B00] resize-none"
                    placeholder="Motivo del cambio, contexto de tu flotilla…"
                  />
                </div>
                {ticketError && <p className="text-red-400 text-xs">{ticketError}</p>}
                <Button
                  onClick={() => void enviarTicket()}
                  disabled={ticketEnviando}
                  className="bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 rounded-xl h-12 w-full"
                >
                  <Send className="size-4 mr-1" />
                  {ticketEnviando ? formatTituloTowz("enviando...") : formatTituloTowz("enviar ticket a central")}
                </Button>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Soy Operador Activo */}
      {usuario.es_operador_activo && (
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="py-4">
            {!esMovil ? (
              <div className="flex items-start gap-3">
                <Smartphone className="size-5 text-amber-400 mt-0.5" />
                <div>
                  <p className="text-white font-medium">{formatTituloTowz("soy operador activo")}</p>
                  <p className="text-amber-400 text-sm mt-1">
                    {formatTituloTowz("para activarte como operador disponible y recibir viajes debes iniciar sesión desde un teléfono móvil")}
                  </p>
                </div>
              </div>
            ) : (
              <div className="flex items-center justify-between">
                <div>
                  <p className="text-white font-medium">{formatTituloTowz("soy operador activo")}</p>
                  <p className="text-neutral-400 text-sm">
                    {formatTituloTowz("activa para recibir viajes en esta sesión")}
                  </p>
                </div>
                <Button
                  onClick={onModoOperador}
                  className="bg-[#FF6B00] text-neutral-950 font-bold hover:bg-[#FF6B00]/90 rounded-xl h-10"
                >
                  {formatTituloTowz("activar")}
                </Button>
              </div>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  );
}
