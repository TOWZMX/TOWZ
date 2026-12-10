import { hayApi } from "../../services/api";
import { useState, useEffect, useMemo, useCallback } from "react";
import type { Orden, Organizacion, Usuario, UnidadFlotilla } from "../../types/towzSchema";
import { db } from "../../services/towzStorage";
import { formatTituloTowz, formatMoneda, formatFecha } from "../../utils/formato";
import { bancoDeClabe } from "../../utils/bancos";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  TrendingUp,
  Route,
  DollarSign,
  Wallet,
  Download,
  CheckCircle2,
  AlertCircle,
} from "lucide-react";

interface FinanzasProps {
  unidades: UnidadFlotilla[];
  operadores: Usuario[];
  organizacion: Organizacion | null;
}

type FiltroDias = 7 | 30 | 90 | 180;

function estatusBadge(estatus: Orden["payout_estatus"]) {
  if (estatus === "dispersado") {
    return (
      <Badge className="bg-green-600/20 text-green-400 border-green-600/30 hover:bg-green-600/20">
        <CheckCircle2 className="size-3 mr-1" />
        Liquidado
      </Badge>
    );
  }
  return (
    <Badge className="bg-amber-600/20 text-amber-400 border-amber-600/30 hover:bg-amber-600/20">
      <AlertCircle className="size-3 mr-1" />
      Por Cobrar
    </Badge>
  );
}

export default function Finanzas({
  unidades,
  operadores,
  organizacion,
}: FinanzasProps): React.JSX.Element {
  const [ordenes, setOrdenes] = useState<Orden[]>([]);
  const [cargando, setCargando] = useState(true);
  const [filtroDias, setFiltroDias] = useState<FiltroDias>(30);

  const unidadIds = useMemo(() => unidades.map((u) => u.id), [unidades]);

  useEffect(() => {
    let cancelado = false;
    async function cargar() {
      setCargando(true);
      try {
        const lista = await db.ordenes.listarPorUnidades(unidadIds);
        if (!cancelado) setOrdenes(lista);
      } catch {
        if (!cancelado) setOrdenes([]);
      } finally {
        if (!cancelado) setCargando(false);
      }
    }
    if (unidadIds.length > 0) cargar();
    else { setOrdenes([]); setCargando(false); }
    return () => { cancelado = true; };
  }, [unidadIds]);

  const ordenesFiltradas = useMemo(() => {
    const corte = new Date();
    corte.setDate(corte.getDate() - filtroDias);
    return ordenes.filter((o) => {
      const d = new Date(o.ts_solicitud);
      return d >= corte && o.estatus !== "cancelada" && o.estatus !== "buscando";
    });
  }, [ordenes, filtroDias]);

  const kpis = useMemo(() => {
    const viajes = ordenesFiltradas.length;
    const km = ordenesFiltradas.reduce((s, o) => s + (o.distancia_estimada_km || 0), 0);
    const ingresoBruto = ordenesFiltradas.reduce((s, o) => s + o.total_final, 0);
    const payoutSocio = ordenesFiltradas.reduce((s, o) => s + o.payout_socio_monto, 0);
    const liquidado = ordenesFiltradas
      .filter((o) => o.payout_estatus === "dispersado")
      .reduce((s, o) => s + o.payout_socio_monto, 0);
    const porCobrar = payoutSocio - liquidado;
    const payoutOperador = ordenesFiltradas.reduce((s, o) => s + o.payout_operador_monto, 0);
    return {
      viajes,
      km: Math.round(km),
      ingresoBruto,
      payoutSocio,
      payoutOperador,
      liquidado,
      porCobrar,
    };
  }, [ordenesFiltradas]);

  const exportarCSV = useCallback(() => {
    if (ordenesFiltradas.length === 0) return;
    const headers = [
      "Folio", "Fecha", "Placas", "Operador", "Ruta", "Km",
      "Tarifa Final", "Método de Pago", "Payout Socio", "Pago Operador", "Estatus",
    ];
    const filas = ordenesFiltradas.map((o) => {
      const unidad = unidades.find((u) => u.id === o.unidad_id);
      const op = operadores.find((u) => u.id === o.operador_id);
      return [
        o.folio_global ?? o.id.slice(0, 8),
        o.ts_solicitud,
        unidad?.placas ?? "—",
        op?.nombre_pila ?? "—",
        `${o.origen_direccion} → ${o.destino_direccion}`,
        String(o.distancia_estimada_km),
        String(o.total_final),
        o.metodo_pago,
        String(o.payout_socio_monto),
        String(o.payout_operador_monto),
        o.payout_estatus,
      ];
    });
    const csv = [headers, ...filas].map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(",")).join("\n");
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `traslados_towz_${new Date().toISOString().slice(0, 10)}.csv`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, [ordenesFiltradas, unidades, operadores]);

  const marcarPagado = useCallback(async (orden: Orden) => {
    const actualizada: Orden = { ...orden, payout_estatus: "dispersado" };
    await db.ordenes.guardar(actualizada);
    setOrdenes((prev) => prev.map((o) => (o.id === orden.id ? actualizada : o)));
  }, []);

  const filtros: { label: string; value: FiltroDias }[] = [
    { label: "7 días", value: 7 },
    { label: "30 días", value: 30 },
    { label: "90 días", value: 90 },
    { label: "180 días", value: 180 },
  ];

  return (
    <div className="flex flex-col gap-3 px-5 pb-5 pt-5 max-w-6xl mx-auto">
      <h2 className="text-xl font-bold text-white">
        {formatTituloTowz("operaciones y finanzas")}
      </h2>

      {/* KPIs */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="p-4 space-y-1">
            <div className="flex items-center gap-2 text-neutral-400 text-xs">
              <Route className="size-4" /> {formatTituloTowz("viajes totales")}
            </div>
            <p className="text-2xl font-bold text-white">{kpis.viajes}</p>
          </CardContent>
        </Card>
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="p-4 space-y-1">
            <div className="flex items-center gap-2 text-neutral-400 text-xs">
              <Route className="size-4" /> {formatTituloTowz("km facturados")}
            </div>
            <p className="text-2xl font-bold text-white">{kpis.km.toLocaleString("es-MX")}</p>
          </CardContent>
        </Card>
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="p-4 space-y-1">
            <div className="flex items-center gap-2 text-neutral-400 text-xs">
              <DollarSign className="size-4" /> {formatTituloTowz("ingreso bruto")}
            </div>
            <p className="text-2xl font-bold text-white">{formatMoneda(kpis.ingresoBruto)}</p>
          </CardContent>
        </Card>
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="p-4 space-y-1">
            <div className="flex items-center gap-2 text-neutral-400 text-xs">
              <TrendingUp className="size-4" /> {formatTituloTowz("payout socio")}
            </div>
            <p className="text-2xl font-bold text-[#FF6B00]">{formatMoneda(kpis.payoutSocio)}</p>
          </CardContent>
        </Card>
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="p-4 space-y-1">
            <div className="flex items-center gap-2 text-neutral-400 text-xs">
              <Wallet className="size-4" /> {formatTituloTowz("liquidado")}
            </div>
            <p className="text-2xl font-bold text-green-400">{formatMoneda(kpis.liquidado)}</p>
          </CardContent>
        </Card>
        <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
          <CardContent className="p-4 space-y-1">
            <div className="flex items-center gap-2 text-neutral-400 text-xs">
              <AlertCircle className="size-4" /> {formatTituloTowz("por cobrar")}
            </div>
            <p className="text-2xl font-bold text-amber-400">{formatMoneda(kpis.porCobrar)}</p>
          </CardContent>
        </Card>
      </div>

      {/* Filtros + Exportar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex gap-2">
          {filtros.map((f) => (
            <Button
              key={f.value}
              size="sm"
              onClick={() => setFiltroDias(f.value)}
              className={
                filtroDias === f.value
                  ? "bg-[#FF6B00] text-neutral-950 font-bold rounded-xl"
                  : "bg-neutral-800 text-neutral-300 hover:bg-neutral-700 rounded-xl border border-neutral-700"
              }
            >
              {f.label}
            </Button>
          ))}
        </div>
        <Button
          size="sm"
          onClick={exportarCSV}
          disabled={ordenesFiltradas.length === 0}
          className="bg-neutral-800 text-white hover:bg-neutral-700 rounded-xl border border-neutral-700"
        >
          <Download className="size-4 mr-1" />
          {formatTituloTowz("exportar .csv")}
        </Button>
      </div>

      {/* Tabla de Traslados */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95 overflow-hidden">
        <CardHeader>
          <CardTitle className="text-white text-base">
            {formatTituloTowz("historial de traslados")}
          </CardTitle>
        </CardHeader>
        <CardContent className="p-0 overflow-x-auto">
          {cargando ? (
            <p className="p-5 text-neutral-400 text-sm">{formatTituloTowz("cargando...")}</p>
          ) : ordenesFiltradas.length === 0 ? (
            <div className="p-8 text-center">
              <p className="text-neutral-400 text-sm">
                {formatTituloTowz("no hay traslados en el período seleccionado.")}
              </p>
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow className="border-neutral-800 hover:bg-transparent">
                  <TableHead className="text-neutral-400">Folio</TableHead>
                  <TableHead className="text-neutral-400">Fecha</TableHead>
                  <TableHead className="text-neutral-400">Placas</TableHead>
                  <TableHead className="text-neutral-400">Operador</TableHead>
                  <TableHead className="text-neutral-400">Ruta</TableHead>
                  <TableHead className="text-neutral-400 text-right">Km</TableHead>
                  <TableHead className="text-neutral-400 text-right">Tarifa</TableHead>
                  <TableHead className="text-neutral-400">Pago</TableHead>
                  <TableHead className="text-neutral-400 text-right">Payout Socio</TableHead>
                  <TableHead className="text-neutral-400 text-right">Pago Operador</TableHead>
                  <TableHead className="text-neutral-400">Estatus</TableHead>
                  {!organizacion?.payout_dispersion_auto && <TableHead className="text-neutral-400">Acción</TableHead>}
                </TableRow>
              </TableHeader>
              <TableBody>
                {ordenesFiltradas.map((o) => {
                  const unidad = unidades.find((u) => u.id === o.unidad_id);
                  const op = operadores.find((u) => u.id === o.operador_id);
                  return (
                    <TableRow key={o.id} className="border-neutral-800 hover:bg-neutral-800/40">
                      <TableCell className="text-white font-mono text-xs">
                        {o.folio_global ?? o.id.slice(0, 8)}
                      </TableCell>
                      <TableCell className="text-neutral-300 text-xs whitespace-nowrap">
                        {formatFecha(o.ts_solicitud)}
                      </TableCell>
                      <TableCell className="text-white text-xs">{unidad?.placas ?? "—"}</TableCell>
                      <TableCell className="text-white text-xs">{op?.nombre_pila ?? "—"}</TableCell>
                      <TableCell className="text-neutral-400 text-xs max-w-[200px] truncate">
                        {o.origen_direccion} → {o.destino_direccion}
                      </TableCell>
                      <TableCell className="text-white text-xs text-right">{o.distancia_estimada_km}</TableCell>
                      <TableCell className="text-white text-xs text-right font-mono">
                        {formatMoneda(o.total_final)}
                      </TableCell>
                      <TableCell className="text-neutral-300 text-xs capitalize">
                        {o.metodo_pago.replace(/_/g, " ")}
                      </TableCell>
                      <TableCell className="text-[#FF6B00] text-xs text-right font-mono">
                        {formatMoneda(o.payout_socio_monto)}
                      </TableCell>
                      <TableCell className="text-neutral-300 text-xs text-right font-mono">
                        {formatMoneda(o.payout_operador_monto)}
                      </TableCell>
                      <TableCell>{estatusBadge(o.payout_estatus)}</TableCell>
                      {!organizacion?.payout_dispersion_auto && (
                        <TableCell>
                          {!hayApi && o.payout_estatus !== "dispersado" && (
                            <Button
                              size="sm"
                              variant="outline"
                              onClick={() => marcarPagado(o)}
                              className="border-green-600/50 text-green-400 hover:bg-green-600/20 text-xs h-7 rounded-lg"
                            >
                              Marcar Pagado
                            </Button>
                          )}
                        </TableCell>
                      )}
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Control de Dispersión */}
      <Card className="rounded-2xl border border-neutral-800 bg-neutral-900/95">
        <CardHeader>
          <CardTitle className="text-white text-base">
            {formatTituloTowz("control de dispersión")}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {organizacion?.payout_dispersion_auto ? (
            <div className="space-y-2 text-sm">
              <p className="text-green-400 flex items-center gap-2">
                <CheckCircle2 className="size-4" />
                {formatTituloTowz("dispersión automática spei activada")}
              </p>
              <p className="text-neutral-400">
                {formatTituloTowz("corte semanal con depósito automático a la clabe registrada.")}
              </p>
            </div>
          ) : (
            <div className="space-y-2 text-sm">
              <p className="text-amber-400 flex items-center gap-2">
                <AlertCircle className="size-4" />
                {formatTituloTowz("pago manual en efectivo / transferencia")}
              </p>
              <p className="text-neutral-400">
                {formatTituloTowz("marca cada traslado como pagado una vez realices la dispersión al operador.")}
              </p>
            </div>
          )}
          {/* Datos bancarios receptores del socio — visibles en AMBOS modos:
              aquí es a dónde TOWZ envía el payout del socio (SPEI) */}
          {organizacion?.clabe_interbancaria && (
            <div className="mt-3 pt-3 border-t border-neutral-800 space-y-1 text-sm">
              <p className="text-neutral-300">
                {formatTituloTowz("banco receptor")}:{" "}
                <span className="text-white font-medium">{bancoDeClabe(organizacion.clabe_interbancaria) ?? "—"}</span>
              </p>
              <p className="text-neutral-300 font-mono text-xs">
                CLABE: {organizacion.clabe_interbancaria}
              </p>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
