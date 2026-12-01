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

echarts.use([BarChart, LineChart, GridComponent, LegendComponent, TitleComponent, TooltipComponent, CanvasRenderer]);

const compacto = new Intl.NumberFormat("es-MX", { notation: "compact", maximumFractionDigits: 1 });

/** Ejes Y con etiquetas cortas (1.2 M en vez de 1,200,000). */
function ejesCompactos(ejes: unknown): unknown {
  const conFormato = (e: Record<string, unknown>) => ({
    ...e,
    axisLabel: { formatter: (v: number) => compacto.format(v) },
  });
  if (Array.isArray(ejes)) return ejes.map(conFormato);
  return ejes && typeof ejes === "object" ? conFormato(ejes as Record<string, unknown>) : ejes;
}

const PALETA = ["#1d4e89", "#e07a1f", "#2a9d8f", "#9b2335", "#6c757d", "#b08900", "#5e548e", "#3a7d44"];

export default function Grafica({ opcion }: { opcion: Record<string, unknown> }) {
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!ref.current) return;
    const grafica = echarts.init(ref.current, undefined, { renderer: "canvas" });
    grafica.setOption({
      color: PALETA,
      textStyle: { fontFamily: "inherit" },
      grid: { left: 8, right: 16, top: 28, bottom: 48, containLabel: true },
      ...opcion,
      // El título y el periodo ya aparecen encima de la gráfica.
      title: { show: false },
      yAxis: ejesCompactos(opcion.yAxis),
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
