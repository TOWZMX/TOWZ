// Run from apps/drive:  node --experimental-strip-types --test tests/colaOffline.test.mts   (Node 22.6 or newer)
import test from "node:test";
import assert from "node:assert/strict";
import {
  clasificarError, colaVacia, encolarAvance, encolarPing, hayAvancesDe, hayPendientes, podar, procesarAvances,
  MAX_PINGS, MAX_EDAD_AVANCE_MS, type Avance,
} from "../src/services/colaOffline.ts";

const ahora = 1_800_000_000_000;
const av = (estatus: string, orden = "o1", ts = ahora - 1000): Avance => ({ id: `${orden}-${estatus}`, orden, estatus, ts });
const sinRed = { status: 0, codigo: "sin_conexion" };

test("classifies errors", () => {
  assert.equal(clasificarError(sinRed), "reintentar");
  assert.equal(clasificarError({ status: 503, codigo: "http_503" }), "reintentar");
  assert.equal(clasificarError({ status: 429, codigo: "http_429" }), "reintentar");
  assert.equal(clasificarError({ status: 401, codigo: "token_not_valid" }), "reintentar");
  assert.equal(clasificarError({ status: 409, codigo: "transicion_invalida" }), "aplicada");
  assert.equal(clasificarError({ status: 403, codigo: "no_es_tu_orden" }), "descartar");
  assert.equal(clasificarError({ status: 400, codigo: "http_400" }), "descartar");
  assert.equal(clasificarError(undefined), "reintentar");
});

test("sends in order and empties the queue", async () => {
  const vistos: string[] = [];
  const r = await procesarAvances([av("maniobra"), av("en_traslado"), av("descenso")], async a => { vistos.push(a.estatus); }, ahora);
  assert.deepEqual(vistos, ["maniobra", "en_traslado", "descenso"]);
  assert.equal(r.restantes.length, 0);
  assert.equal(r.aplicados.length, 3);
});

test("stops at the first network error and keeps that one and everything after it, in order", async () => {
  const vistos: string[] = [];
  const r = await procesarAvances([av("maniobra"), av("en_traslado"), av("descenso")], async a => {
    vistos.push(a.estatus);
    if (a.estatus === "en_traslado") throw sinRed;
  }, ahora);
  assert.deepEqual(vistos, ["maniobra", "en_traslado"]); // descenso is never tried before en_traslado is applied
  assert.deepEqual(r.restantes.map(a => a.estatus), ["en_traslado", "descenso"]);
  assert.deepEqual(r.aplicados.map(a => a.estatus), ["maniobra"]);
});

test("a repeated transition (transicion_invalida) counts as already applied and the next one still goes", async () => {
  const vistos: string[] = [];
  const r = await procesarAvances([av("maniobra"), av("en_traslado")], async a => {
    vistos.push(a.estatus);
    if (a.estatus === "maniobra") throw { status: 409, codigo: "transicion_invalida" };
  }, ahora);
  assert.deepEqual(vistos, ["maniobra", "en_traslado"]);
  assert.equal(r.restantes.length, 0);
  assert.equal(r.descartados.length, 0);
});

test("something the server will never accept is dropped and the rest continues", async () => {
  const r = await procesarAvances([av("maniobra", "o1"), av("maniobra", "o2")], async a => {
    if (a.orden === "o1") throw { status: 403, codigo: "no_es_tu_orden" };
  }, ahora);
  assert.equal(r.descartados.length, 1);
  assert.equal(r.descartados[0].motivo, "no_es_tu_orden");
  assert.equal(r.aplicados.length, 1);
  assert.equal(r.restantes.length, 0);
});

test("running the same queue twice never sends a transition twice once it was applied", async () => {
  let cola = colaVacia("u1");
  cola = encolarAvance(cola, av("maniobra"));
  const enviados: string[] = [];
  const enviar = async (a: Avance) => { enviados.push(a.estatus); };
  const r1 = await procesarAvances(cola.avances, enviar, ahora);
  cola = { ...cola, avances: r1.restantes };
  const r2 = await procesarAvances(cola.avances, enviar, ahora);
  assert.deepEqual(enviados, ["maniobra"]);
  assert.equal(r2.aplicados.length, 0);
});

test("old transitions are dropped, not applied", async () => {
  const vistos: string[] = [];
  const r = await procesarAvances([av("maniobra", "o1", ahora - MAX_EDAD_AVANCE_MS - 1)], async a => { vistos.push(a.estatus); }, ahora);
  assert.deepEqual(vistos, []);
  assert.equal(r.descartados[0].motivo, "vencido");
});

test("pings are capped per unit, newest kept, and pruned by age", () => {
  let c = colaVacia("u1");
  for (let i = 0; i < MAX_PINGS + 20; i++) c = encolarPing(c, "uni", { lat: i, lng: 0, ts: new Date(ahora - 1000).toISOString() });
  assert.equal(c.pings.uni.length, MAX_PINGS);
  assert.equal(c.pings.uni.at(-1)!.lat, MAX_PINGS + 19);
  c = encolarPing(c, "uni", { lat: 0, lng: 0, ts: new Date(ahora - 7 * 3600 * 1000).toISOString() });
  const podada = podar(c, ahora);
  assert.ok(podada.pings.uni.every(p => ahora - Date.parse(p.ts) <= 6 * 3600 * 1000));
});

test("pending checks", () => {
  let c = colaVacia("u1");
  assert.equal(hayPendientes(c), false);
  c = encolarAvance(c, av("maniobra", "o9"));
  assert.equal(hayAvancesDe(c, "o9"), true);
  assert.equal(hayAvancesDe(c, "o1"), false);
  assert.equal(hayPendientes(c), true);
});
