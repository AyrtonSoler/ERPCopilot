/**
 * Gráfica de ECharts. La opción la arma el servidor a partir de la tabla
 * (backend/copilot/visual.py), así que aquí solo se dibuja: el modelo nunca
 * decide qué números se grafican.
 *
 * El servidor indica el tipo en `opcion.visual` (barras, barras_horizontales,
 * barras_apiladas, lineas, area, dona, mapa_calor) y aquí se le da el estilo
 * de Acerta: paleta de marca, degradados, esquinas suaves y una animación de
 * entrada distinta por tipo (las barras crecen escalonadas, las líneas se
 * trazan de izquierda a derecha y la dona se abre).
 *
 * Se importan solo los módulos usados para no cargar todo ECharts.
 */

import { BarChart, HeatmapChart, LineChart, PieChart } from "echarts/charts";
import {
  GraphicComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  VisualMapComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

import { formatoMetrica, mesCorto } from "../ui/formato";

echarts.use([
  BarChart,
  LineChart,
  PieChart,
  HeatmapChart,
  GraphicComponent,
  GridComponent,
  LegendComponent,
  TooltipComponent,
  VisualMapComponent,
  CanvasRenderer,
]);

const compacto = new Intl.NumberFormat("es-MX", { notation: "compact", maximumFractionDigits: 1 });
// Un decimal: con el eje ajustado a los datos (`scale`) los ticks pueden estar a 0.1 % de distancia.
const pct = new Intl.NumberFormat("es-MX", { style: "percent", maximumFractionDigits: 1 });

/** Nombre visible de la unidad de un eje (el servidor manda la clave interna). */
const UNIDADES: Record<string, string> = {
  MXN: "MXN",
  "MXN/t": "MXN/t",
  t: "t",
  fraccion: "%",
  dias: "días",
  horas: "h",
  conteo: "",
};

/** Paleta de Acerta: naranja de marca primero, luego tonos que se distinguen entre sí. */
export const PALETA = ["#f26b1d", "#2a2e37", "#3b82c4", "#14a38b", "#8a94a6", "#e3a008", "#9b5de5", "#d94f70"];

const TEXTO = "#475569";
const TENUE = "#94a3b8";
const LINEA = "#eef1f5";

type Dict = Record<string, unknown>;
type Eje = Dict & { name?: string; type?: string; data?: unknown[] };
type Serie = Dict & { type?: string; name?: string; data?: unknown[]; yAxisIndex?: number; stack?: string };

/** El tooltip de ECharts es HTML: los nombres que vienen de la base se escapan. */
const escapar = (t: string) =>
  t.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c);

const lista = <T,>(x: unknown): T[] => (Array.isArray(x) ? x : x ? [x] : []) as T[];

/** "2026-11" → "nov 26" en los ejes de tiempo; el resto se deja igual. */
const etiquetaCategoria = (v: unknown) => {
  const s = String(v ?? "");
  return /^\d{4}-\d{2}$/.test(s) ? mesCorto(s) : s;
};

const corto = (unidad: string) => (v: number) => (unidad === "fraccion" ? pct.format(v) : compacto.format(v));

function degradado(color: string, arriba: number, abajo: number) {
  const rgb = color.match(/\w\w/g)!.map((h) => parseInt(h, 16)).join(",");
  return new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: `rgba(${rgb},${arriba})` },
    { offset: 1, color: `rgba(${rgb},${abajo})` },
  ]);
}

function ejeValor(e: Eje, horizontal = false): Eje {
  const unidad = e.name ?? "";
  return {
    ...e,
    // En horizontal la unidad ya va en las etiquetas de cada barra.
    name: horizontal ? "" : (UNIDADES[unidad] ?? unidad),
    nameTextStyle: { color: TENUE, fontSize: 11 },
    splitNumber: horizontal ? 3 : undefined,
    axisLabel: { color: TENUE, formatter: corto(unidad), hideOverlap: true },
    splitLine: { lineStyle: { color: LINEA } },
  };
}

function ejeCategoria(e: Eje, horizontal = false): Eje {
  return {
    ...e,
    name: "",
    data: (e.data ?? []).map(etiquetaCategoria),
    axisTick: { show: false },
    axisLine: { lineStyle: { color: "#cbd5e1" } },
    axisLabel: horizontal
      ? { color: TEXTO, width: 120, overflow: "truncate" }
      : { color: TENUE, hideOverlap: true },
  };
}

/** Opción final: estilo de marca y animación según el tipo. */
export function opcionEstilizada(opcion: Dict): Dict {
  const visual = String(opcion.visual ?? "barras");
  const unidadServidor = String(opcion.unidad ?? "");
  const series = lista<Serie>(opcion.series);
  const leyenda = {
    bottom: 0,
    icon: "roundRect",
    itemWidth: 10,
    itemHeight: 10,
    textStyle: { color: TEXTO },
    show: series.length > 1 || visual === "dona",
    ...(opcion.legend as Dict | undefined),
  };
  const base: Dict = {
    color: PALETA,
    textStyle: { fontFamily: "Inter Variable, Inter, sans-serif", color: TEXTO },
    animationDuration: 900,
    animationEasing: "cubicOut",
    animationDurationUpdate: 500,
  };
  const caja = {
    backgroundColor: "rgba(20,22,27,0.94)",
    borderWidth: 0,
    padding: [8, 10],
    textStyle: { color: "#f8fafc", fontSize: 12 },
    extraCssText: "border-radius:8px;box-shadow:0 8px 24px -8px rgba(15,23,42,.45);",
  };

  if (visual === "dona") {
    const s = series[0] ?? {};
    const datos = lista<{ name: string; value: number }>(s.data);
    const total = datos.reduce((a, d) => a + (Number(d.value) || 0), 0);
    return {
      ...base,
      animationDuration: 1100,
      // Leyenda en varias líneas si no cabe (sin paginar).
      legend: { ...leyenda, type: "plain", itemGap: 12 },
      tooltip: {
        ...caja,
        trigger: "item",
        formatter: (p: { marker: string; name: string; value: number; percent: number }) =>
          `${p.marker}${escapar(p.name)}<br/><b>${escapar(formatoMetrica(p.value, unidadServidor))}</b> · ${p.percent} %`,
      },
      graphic: [
        {
          type: "group",
          left: "center",
          top: "33%",
          children: [
            {
              type: "text",
              style: {
                text: formatoMetrica(total, unidadServidor, true),
                font: "600 18px 'Inter Tight Variable', Inter, sans-serif",
                fill: "#0f172a",
                textAlign: "center",
              },
            },
            {
              type: "text",
              top: 24,
              style: { text: "Total", font: "12px Inter, sans-serif", fill: TENUE, textAlign: "center" },
            },
          ],
        },
      ],
      series: [
        {
          ...s,
          type: "pie",
          radius: ["48%", "70%"],
          center: ["50%", "41%"],
          avoidLabelOverlap: true,
          itemStyle: { borderRadius: 6, borderColor: "#fff", borderWidth: 2 },
          label: { show: false },
          labelLine: { show: false },
          emphasis: { scale: true, scaleSize: 6 },
          animationType: "expansion",
          animationEasing: "cubicOut",
        },
      ],
    };
  }

  if (visual === "mapa_calor") {
    const s = series[0] ?? {};
    const vm = (opcion.visualMap ?? {}) as Dict;
    const datos = lista<number[]>(s.data);
    return {
      ...base,
      animationDuration: 700,
      grid: { left: 8, right: 16, top: 12, bottom: 44, containLabel: true },
      tooltip: {
        ...caja,
        trigger: "item",
        formatter: (p: { value: [number, number, number] }) => {
          const x = lista<unknown>((opcion.xAxis as Eje)?.data)[p.value[0]];
          const y = lista<unknown>((opcion.yAxis as Eje)?.data)[p.value[1]];
          return `${escapar(etiquetaCategoria(x))} · ${escapar(String(y))}<br/><b>${escapar(
            formatoMetrica(p.value[2], unidadServidor),
          )}</b>`;
        },
      },
      xAxis: { ...ejeCategoria(opcion.xAxis as Eje), splitArea: { show: false } },
      yAxis: { ...ejeCategoria(opcion.yAxis as Eje, true), axisLine: { show: false } },
      visualMap: {
        ...vm,
        calculable: false,
        orient: "horizontal",
        left: "center",
        bottom: 0,
        itemWidth: 10,
        itemHeight: 120,
        textStyle: { color: TENUE, fontSize: 11 },
        formatter: (v: number) => corto(unidadServidor)(v),
        inRange: { color: ["#fff5ee", "#f7853f", "#913511"] },
      },
      series: [
        {
          ...s,
          type: "heatmap",
          itemStyle: { borderColor: "#fff", borderWidth: 2, borderRadius: 4 },
          label: {
            show: datos.length <= 40,
            fontSize: 10,
            color: "#0f172a",
            formatter: (p: { value: number[] }) => corto(unidadServidor)(p.value[2]),
          },
          emphasis: { itemStyle: { shadowBlur: 8, shadowColor: "rgba(15,23,42,.25)" } },
        },
      ],
    };
  }

  // Gráficas con ejes: barras (verticales, horizontales, apiladas), líneas y área.
  const horizontal = visual === "barras_horizontales";
  const ejesValor = lista<Eje>(horizontal ? opcion.xAxis : opcion.yAxis);
  const unidades = ejesValor.map((e) => String(e.name ?? ""));
  const categoria = (horizontal ? opcion.yAxis : opcion.xAxis) as Eje;
  const puntos = lista<unknown>(categoria?.data).length;
  const unaSerie = series.length === 1;

  const estilizadas = series.map((s, i) => {
    const color = PALETA[i % PALETA.length];
    if (s.type === "line") {
      const area = visual === "area" || (unaSerie && visual === "lineas");
      return {
        ...s,
        smooth: 0.3,
        symbol: "circle",
        symbolSize: 7,
        showSymbol: puntos <= 12,
        lineStyle: { width: 2.5 },
        itemStyle: { borderColor: "#fff", borderWidth: 2 },
        areaStyle: area ? { color: degradado(color, 0.32, 0.02) } : undefined,
        emphasis: { focus: "series" },
        animationDuration: 1300,
      };
    }
    const apilada = Boolean(s.stack);
    const ultimo = i === series.length - 1;
    const radio = apilada && !ultimo ? 0 : 5;
    return {
      ...s,
      barMaxWidth: horizontal ? 22 : 44,
      barGap: "18%",
      itemStyle: {
        borderRadius: horizontal ? [0, radio, radio, 0] : [radio, radio, 0, 0],
        color: unaSerie && !horizontal ? degradado(color, 1, 0.72) : color,
      },
      label: horizontal && unaSerie
        ? {
            show: true,
            position: "right",
            color: TEXTO,
            fontSize: 11,
            formatter: (p: { value: number }) => corto(unidades[0] ?? "")(p.value),
          }
        : undefined,
      emphasis: { focus: "series" },
      // Barras que crecen una tras otra.
      animationDelay: (idx: number) => idx * 45 + i * 120,
    };
  });

  // Promedios, porcentajes y días en línea: el eje parte del rango de los datos
  // (desde cero, un precio de 20 mil que varía 5 % se vería plano).
  const escala = series.every((s) => s.type === "line") && ["MXN/t", "fraccion", "dias"].includes(unidades[0] ?? "");
  // Con muchas series la leyenda ocupa dos renglones: se le deja espacio.
  const abajo = !leyenda.show ? 8 : series.length > 3 ? 58 : 36;
  return {
    ...base,
    grid: {
      left: 8,
      right: horizontal ? 56 : 16,
      top: 24,
      bottom: abajo,
      containLabel: true,
    },
    legend: leyenda,
    xAxis: horizontal ? ejesValor.map((e) => ejeValor(e, true)) : ejeCategoria(categoria),
    yAxis: horizontal ? ejeCategoria(categoria, true) : ejesValor.map((e) => ({ ...ejeValor(e), scale: escala })),
    series: estilizadas,
    tooltip: {
      ...caja,
      trigger: "axis",
      axisPointer: { type: series.some((s) => s.type === "line") ? "line" : "shadow", shadowStyle: { color: "rgba(242,107,29,0.06)" } },
      formatter: (params: { seriesIndex: number; seriesName: string; marker: string; value: number; axisValueLabel: string }[]) => {
        const filas = params.map((p) => {
          const unidad = unidades[horizontal ? 0 : (series[p.seriesIndex]?.yAxisIndex ?? 0)] ?? "";
          return `${p.marker}${escapar(p.seriesName)}: <b>${escapar(formatoMetrica(p.value, unidad))}</b>`;
        });
        return [escapar(params[0]?.axisValueLabel ?? ""), ...filas].join("<br/>");
      },
    },
  };
}

export default function Grafica({ opcion, alto = "h-64" }: { opcion: Dict; alto?: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const grafica = echarts.init(ref.current, undefined, { renderer: "canvas" });
    grafica.setOption(opcionEstilizada(opcion));
    // ResizeObserver avisa en cuanto empieza a observar; un resize() ahí cortaría
    // la animación de entrada. Solo se redimensiona si el tamaño cambió de verdad.
    const observador = new ResizeObserver(([e]) => {
      const { width, height } = e.contentRect;
      if (Math.round(width) !== grafica.getWidth() || Math.round(height) !== grafica.getHeight()) {
        grafica.resize();
      }
    });
    observador.observe(ref.current);
    return () => {
      observador.disconnect();
      grafica.dispose();
    };
  }, [opcion]);

  return <div ref={ref} className={`${alto} w-full`} role="img" aria-label="Gráfica de la consulta" />;
}
