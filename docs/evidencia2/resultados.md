# Caso de negocio: resultados del modelo

Generado por `docs/evidencia2/caso_negocio.py`. Costo por consulta: cloud_2026-12-05.json.

## Flujo del escenario base (nube, millones de MXN)

| Concepto | Año 0 | Año 1 | Año 2 | Año 3 |
| --- | ---: | ---: | ---: | ---: |
| Productividad | 0.00 | 0.53 | 1.06 | 1.33 |
| Capital de trabajo | 0.00 | 1.63 | 3.26 | 3.26 |
| Beneficio total | 0.00 | 2.16 | 4.32 | 4.59 |
| Costo de API | 0.00 | 0.03 | 0.06 | 0.08 |
| Costo total | 2.93 | 1.12 | 1.16 | 1.17 |
| Flujo neto | -2.93 | 1.04 | 3.17 | 3.42 |

- VPN a 3 años (12%): **2.95 M MXN**
- ROI acumulado: **73%**
- Payback: **19 meses**

## TCO a 3 años por opción de despliegue (millones de MXN)

| Opción | Inversión | Operación 3 años | TCO | VPN | Nota |
| --- | ---: | ---: | ---: | ---: | --- |
| Nube | 2.93 | 3.45 | 6.38 | 2.95 | Sonnet 5.5 y Haiku 5.5 vía API; calidad medida en la evaluación. |
| Híbrido | 3.00 | 3.85 | 6.84 | 2.57 | Clasificación local, respuesta en la nube con respaldo local. |
| Local | 3.71 | 4.16 | 7.87 | 1.60 | Modelo abierto en sitio; calidad por validar con make eval MODEL=local. |

Local iguala a la nube a partir de ≈ 7,552 consultas diarias (hoy: 1,080 en el año 3).

## Escenarios (nube)

| Escenario | VPN (M MXN) | ROI | Payback (meses) |
| --- | ---: | ---: | ---: |
| Pesimista | -1.59 | -16% | > 36 |
| Base | 2.95 | 73% | 19 |
| Optimista | 10.96 | 222% | 12 |

## Sensibilidad del VPN, un factor a la vez (M MXN)

| Supuesto | VPN bajo | VPN alto | Rango |
| --- | ---: | ---: | ---: |
| Reducción de DSO (0.25 – 1.0 días) | -0.24 | 9.32 | 9.56 |
| Ventas anuales (−25 % – +25 %) | 1.36 | 4.54 | 3.19 |
| Tasa de financiamiento (8 % – 12 %) | 1.67 | 4.22 | 2.55 |
| Captura del tiempo liberado (35 % – 65 %) | 2.27 | 3.63 | 1.36 |
| Adopción (40 % – 75 %) | 2.24 | 3.48 | 1.24 |
| Tasa de descuento (15 % – 10 %) | 2.61 | 3.19 | 0.58 |
| Costo por consulta (×3 – ×0.5) | 2.68 | 3.02 | 0.34 |

## Puntos de equilibrio

- Reducción de DSO con la que el VPN es cero: **0.27 días**
- Sin efecto en cartera (solo productividad): VPN -3.43 M MXN, ROI -54%

## Supuestos

| Supuesto | Valor | Unidad | Fuente |
| --- | --- | --- | --- |
| ventas_anuales | 23,800 M | MXN/año | Supuesto: 1.4 Mt vendidas (≈ 88 % de la capacidad de 1.6 Mt, México Industry, jun-2026) × 17,000 MXN/t (precio medio de los datos sintéticos). TYASA no publica sus ventas. |
| tipo_cambio | 18.5 | MXN/USD | Supuesto de planeación. |
| usuarios | [60, 120, 150] | usuarios | Plan de adopción: año 1 Ventas y Finanzas; año 2 Operaciones y Compras; año 3 Producción y dirección. ≈ 5 % de una plantilla de más de 3,000 personas. |
| adopcion | 0.6 | fracción | Supuesto: usuarios activos semanales / habilitados. |
| grupos | Dirección: (0.05, 1200, 1.5); Gerencias y jefaturas: (0.2, 500, 2.0); Vendedores: (0.45, 220, 2.0); Analistas: (0.18, 200, 3.0); Almacén y producción: (0.12, 250, 1.5) | (fracción, MXN/h, h/sem) | Costo hora: sueldo mensual de referencia × 1.35 de carga social / 176 h (DataMéxico, 2026-T1, como piso: analistas en finanzas 11.3 k MXN/mes). Horas ahorradas: fracción de las ~7.5 h semanales que un trabajador del conocimiento dedica a buscar información (McKinsey Global Institute, 2012). |
| semanas | 46 | semanas/año | 52 menos vacaciones y días feriados. |
| captura | 0.5 | fracción | Supuesto conservador: solo la mitad del tiempo liberado se convierte en trabajo de valor. |
| reduccion_dso | 0.5 | días | Supuesto: medio día menos de cartera por validación de crédito al proponer pedidos y consulta inmediata de cartera vencida. |
| rampa_dso | [0.5, 1.0, 1.0] | fracción por año | Ventas y Finanzas entran en el año 1; el efecto completo llega en el año 2. |
| tasa_financiamiento | 0.1 | anual | Tasa objetivo de Banxico 6.25 % (nov-2026) + diferencial corporativo supuesto de 3.75 puntos. |
| consultas_dia | 12 | por usuario activo | Supuesto. |
| dias_laborables | 230 | días/año | Supuesto. |
| costo_consulta_usd | 0.017275910447761195 | USD/consulta | Medido: cloud_2026-12-05.json. |
| inversion | Equipo de desarrollo (3 personas × 4 meses): 1200000; Integración con el ERP productivo (consultoría SAP): 600000; Pruebas de seguridad y red-teaming externo: 250000; Capacitación y gestión del cambio: 300000; Gobernanza, aviso de privacidad y revisión legal: 200000 | MXN | Supuesto: 100 k MXN/mes de costo cargado por persona; cotizaciones típicas de mercado para consultoría y pruebas de penetración. |
| contingencia | 0.15 | fracción | Práctica habitual. |
| operacion | Ingeniería de mantenimiento (0.5 FTE): 600000.0; Responsable de datos y gobernanza (0.2 FTE): 192000.00000000003; Evaluación continua y red-teaming: 100000 | MXN/año | Supuesto. |
| tasa_descuento | 0.12 | anual | Supuesto de costo de capital (WACC) para una industrial mexicana. |
