/**
 * Formato de cifras para es-MX. Las unidades son las de las métricas
 * (backend/packs/<area>/metrics.yaml): MXN, MXN/t, t, fraccion, dias, horas,
 * conteo. Los tipos de columna de las pantallas son texto, numero, moneda,
 * fecha y booleano.
 */

const LOCALE = "es-MX";

const moneda = new Intl.NumberFormat(LOCALE, {
  style: "currency",
  currency: "MXN",
  maximumFractionDigits: 0,
});
const numero = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 1 });
const entero = new Intl.NumberFormat(LOCALE, { maximumFractionDigits: 0 });
const porcentaje = new Intl.NumberFormat(LOCALE, { style: "percent", maximumFractionDigits: 1 });

/** Cifra de una métrica con su unidad. `compacto` abrevia montos grandes (tarjetas). */
export function formatoMetrica(
  valor: unknown,
  unidad: string | null | undefined,
  compacto = false,
): string {
  if (valor === null || valor === undefined || valor === "") return "—";
  const n = typeof valor === "number" ? valor : Number(valor);
  if (Number.isNaN(n)) return String(valor);
  switch (unidad) {
    case "MXN":
      // En millones con separador de miles ("$1,000.4 M"): la notación compacta
      // de es-MX daría "1000.4 M" o "mil M", menos claros en un tablero.
      return compacto && Math.abs(n) >= 1e6
        ? `${n < 0 ? "-" : ""}$${numero.format(Math.abs(n) / 1e6)} M`
        : moneda.format(n);
    case "MXN/t":
      return `${moneda.format(n)}/t`;
    case "t":
      return `${numero.format(n)} t`;
    case "fraccion":
      return porcentaje.format(n);
    case "dias":
      return `${numero.format(n)} días`;
    case "horas":
      return `${numero.format(n)} h`;
    case "conteo":
      return entero.format(n);
    default:
      return numero.format(n);
  }
}

/** Celda de una pantalla del ERP según el tipo de columna. */
export function formatoCelda(valor: unknown, tipo: string): string {
  if (valor === null || valor === undefined || valor === "") return "—";
  switch (tipo) {
    case "moneda":
      return moneda.format(Number(valor));
    case "numero":
      return numero.format(Number(valor));
    case "booleano":
      return valor ? "Sí" : "No";
    case "fecha":
      return formatoFecha(String(valor));
    default:
      return String(valor);
  }
}

/** "2026-11-30" → "30 nov 2026" (sin desfase por zona horaria). */
export function formatoFecha(iso: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return iso;
  const fecha = new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3]));
  return fecha.toLocaleDateString(LOCALE, { day: "numeric", month: "short", year: "numeric" });
}

/** Variación relativa contra el periodo anterior, o null si no se puede calcular. */
export function variacion(actual: number | null, anterior: number | null): number | null {
  if (actual === null || anterior === null || anterior === 0) return null;
  return (actual - anterior) / Math.abs(anterior);
}

export const formatoPorcentaje = (n: number) => porcentaje.format(n);

/** Las columnas numéricas se alinean a la derecha. */
export const esNumerica = (tipo: string) => tipo === "numero" || tipo === "moneda";
