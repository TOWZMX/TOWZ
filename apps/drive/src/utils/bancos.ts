/* ============================================================================
   BANCOS — Catálogo de instituciones bancarias mexicanas por código CLABE
   (los primeros 3 dígitos de la CLABE de 18). Fuente: catálogo ABM/Banxico.
   Uso: mostrar a qué banco se envía la dispersión SPEI sin exponer porcentajes.
   ========================================================================== */

const BANCOS: Record<string, string> = {
  "002": "Banamex",
  "006": "Bancomext",
  "009": "Banobras",
  "012": "BBVA México",
  "014": "Santander",
  "019": "BanJercito",
  "021": "HSBC",
  "030": "Banco del Bajío",
  "032": "IXE",
  "036": "Inbursa",
  "037": "Interacciones",
  "042": "Mifel",
  "044": "Scotiabank",
  "058": "Banregio",
  "059": "Invex",
  "060": "Bansi",
  "062": "Afirme",
  "072": "Banorte",
  "102": "ABC Capital",
  "103": "American Express",
  "106": "Bank of America",
  "108": "MUFG Bank",
  "110": "JP Morgan",
  "112": "BMonex",
  "113": "Ve Por Más",
  "124": "Deutsche Bank",
  "126": "Credit Suisse",
  "127": "Azteca",
  "128": "Autofín",
  "129": "Barclays",
  "130": "Compartamos",
  "131": "Famsa",
  "132": "BMultiva",
  "133": "Actinver",
  "134": "Wal-Mart",
  "135": "NAFIN",
  "136": "Intercam",
  "137": "BanCoppel",
  "138": "ABC Capital",
  "139": "UBS Bank",
  "140": "Consubanco",
  "141": "Volkswagen Bank",
  "143": "CIBanco",
  "145": "BBase",
  "147": "Bankaool",
  "148": "PagaTodo",
  "150": "BIM",
  "151": "Dondé",
  "152": "Monex",
  "154": "ICBC",
  "155": "Bancrea",
  "157": "Prosa",
  "158": "BASA",
  "159": "Banco Forjadores",
  "160": "Kuspit",
  "161": "Banco S3",
  "166": "Banco del Bienestar",
  "168": "Hipotecaria FVL",
  "401": "CLS",
  "646": "STP",
  "649": "Skandia",
  "659": "Asp Integra Opciones",
  "684": "Transfer",
  "685": "Accendo",
  "688": "Crediclub",
  "689": "Fintual",
  "691": "Arcus",
  "722": "Mercado Pago",
  "723": "Cuenca",
  "728": "Albo",
  "738": "Hey Banco",
};

/** Devuelve el nombre del banco a partir de una CLABE de 18 dígitos. */
export function bancoDeClabe(clabe?: string | null): string | null {
  if (!clabe) return null;
  const limpia = clabe.replace(/\D/g, "");
  if (limpia.length !== 18) return null;
  const codigo = limpia.slice(0, 3);
  return BANCOS[codigo] ?? `Banco código ${codigo}`;
}
