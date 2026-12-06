/**
 * Gráfica de ECharts. La opción la arma el servidor a partir de la tabla
 * (backend/copilot/visual.py), así que aquí solo se dibuja: el modelo nunca
 * decide qué números se grafican.
 *
 * Se importan solo los módulos usados (barras, líneas) para no cargar todo ECharts.
 */

import { BarChart, LineChart } from "echarts/charts";
import { GridComponent, LegendComponent, TitleComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useRef } from "react";

import { formatoMetrica } from "../ui/formato";

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer]);

const compacto = new Intl.NumberFormat("es-MX", { notation: "compact", maximumFractionDigits: 1 });
const pct = new Intl.NumberFormat("es-MX", { style: "percent", maximumFractionDigits: 0 });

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

type Eje = Record<string, unknown> & { name?: string };

const PALETA = ["#1d4ed8", "#ea580c", "#0d9488", "#be123c", "#64748b", "#ca8a04", "#7c3aed", "#15803d"];

/** El tooltip de ECharts es HTML: los nombres que vienen de la base se escapan. */
const escapar = (t: string) =>
  t.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c] ?? c);

/** Ejes Y con nombre legible y etiquetas cortas (1.2 M en vez de 1,200,000; 12 % en vez de 0.12). */
function ejesY(ejes: unknown): Eje[] {
  const lista = (Array.isArray(ejes) ? ejes : ejes ? [ejes] : []) as Eje[];
  return lista.map((e) => {
    const unidad = e.name ?? "";
    return {
      ...e,
      name: UNIDADES[unidad] ?? unidad,
      nameTextStyle: { color: "#64748b", fontSize: 11 },
      axisLabel: {
        color: "#64748b",
        formatter: (v: number) => (unidad === "fraccion" ? pct.format(v) : compacto.format(v)),
      },
      splitLine: { lineStyle: { color: "#eef2f6" } },
    };
  });
}

export default function Grafica({ opcion }: { opcion: Record<string, unknown> }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const grafica = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const ejes = ejesY(opcion.yAxis);
    const unidadesOriginales = (Array.isArray(opcion.yAxis) ? opcion.yAxis : [opcion.yAxis]) as Eje[];
    const series = (opcion.series ?? []) as { yAxisIndex?: number }[];
    const xAxis = (opcion.xAxis ?? {}) as Record<string, unknown>;
    grafica.setOption({
      color: PALETA,
      textStyle: { fontFamily: "inherit", color: "#334155" },
      grid: { left: 8, right: 16, top: 28, bottom: 40, containLabel: true },
      ...opcion,
      // El título y el periodo ya aparecen encima de la gráfica.
      title: { show: false },
      legend: {
        bottom: 0,
        icon: "roundRect",
        itemWidth: 10,
        itemHeight: 10,
        textStyle: { color: "#475569" },
        ...(opcion.legend as Record<string, unknown> | undefined),
      },
      xAxis: { ...xAxis, name: "", axisLabel: { color: "#64748b" }, axisLine: { lineStyle: { color: "#cbd5e1" } } },
      yAxis: ejes,
      // Barras con ancho máximo y esquinas suaves: con dos o tres categorías
      // ECharts las estira a todo el ancho y la gráfica pierde proporción.
      series: (opcion.series as Record<string, unknown>[] | undefined)?.map((s) =>
        s.type === "bar" ? { barMaxWidth: 48, itemStyle: { borderRadius: [3, 3, 0, 0] }, ...s } : s,
      ),
      tooltip: {
        trigger: "axis",
        valueFormatter: undefined,
        formatter: (params: { seriesIndex: number; seriesName: string; marker: string; value: number; axisValueLabel: string }[]) => {
          const filas = params.map((p) => {
            const unidad = unidadesOriginales[series[p.seriesIndex]?.yAxisIndex ?? 0]?.name ?? "";
            return `${p.marker}${escapar(p.seriesName)}: <b>${escapar(formatoMetrica(p.value, unidad))}</b>`;
          });
          return [escapar(params[0]?.axisValueLabel ?? ""), ...filas].join("<br/>");
        },
      },
    });
    const observador = new ResizeObserver(() => grafica.resize());
    observador.observe(ref.current);
    return () => {
      observador.disconnect();
      grafica.dispose();
    };
  }, [opcion]);

  return <div ref={ref} className="h-64 w-full" role="img" aria-label="Gráfica de la consulta" />;
}
