/**
 * Tipos del contrato con la API (docs/api.md, docs/openapi.json).
 * Los eventos del chat reflejan backend/copilot/eventos.py.
 */

// ---------------------------------------------------------------- sesión
export interface UsuarioDemo {
  username: string;
  nombre: string;
  rol: string;
  rol_nombre: string;
  area: string;
}

export interface AccesoArea {
  nivel: "T" | "A" | "P" | "L";
  transaccion: boolean;
  datos_personales: boolean;
}

export interface PerfilUsuario extends UsuarioDemo {
  accesos: Record<string, AccesoArea>;
  alcance: Record<string, unknown>;
}

export interface Sesion {
  token: string;
  tipo: string;
  expira_en_s: number;
  usuario: PerfilUsuario;
}

// ------------------------------------------------------------- pantallas
export interface Opcion {
  valor: string;
  etiqueta: string;
}

export interface FiltroPantalla {
  nombre: string;
  etiqueta: string;
  tipo: "texto" | "fecha" | "si" | "opciones";
  opciones: Opcion[];
  ayuda: string;
}

export interface PantallaMenu {
  clave: string;
  titulo: string;
  area: string;
  ruta: string;
  filtros: FiltroPantalla[];
}

export interface ColumnaPantalla {
  nombre: string;
  etiqueta: string;
  tipo: "texto" | "numero" | "moneda" | "fecha" | "booleano";
}

export type Fila = Record<string, string | number | boolean | null>;

export interface ResultadoPantalla {
  pantalla: string;
  titulo: string;
  columnas: ColumnaPantalla[];
  filas: Fila[];
  total: number;
  pagina: number;
  por_pagina: number;
  filtros: Record<string, string>;
  campos_ocultos: string[];
  /** Etiquetas legibles de las columnas ocultas (mismo orden). */
  etiquetas_ocultas?: string[];
  alcance_aplicado: string | null;
  datos_sinteticos: boolean;
}

export interface Tarjeta {
  metrica: string;
  titulo: string;
  unidad: string | null;
  valor: number | null;
  periodo: string;
  anterior: number | null;
  periodo_anterior: string | null;
  alcance_aplicado: string | null;
  /** Últimos meses, para la minigráfica de la tarjeta. */
  serie?: (number | null)[];
}

/** Gráfica del tablero personal, ya ejecutada con los permisos de hoy. */
export interface WidgetInicio {
  id: string;
  titulo: string;
  visual: string;
  tabla: EventoTabla | null;
  opcion: Record<string, unknown> | null;
  /** Por qué ya no se puede mostrar (p. ej. cambió el rol). */
  error: string | null;
}

export interface Inicio {
  usuario: string;
  rol: string;
  fecha_corte: string;
  tarjetas: Tarjeta[];
  tendencia?: Tendencia | null;
  widgets?: WidgetInicio[];
  datos_sinteticos: boolean;
}

/** Serie mensual (últimos 12 meses) de la métrica principal del tablero. */
export interface Tendencia {
  metrica: string;
  titulo: string;
  unidad: string | null;
  periodo: string;
  puntos: { mes: string; valor: number | null }[];
  alcance_aplicado: string | null;
}

// ---------------------------------------------------------- transacciones
export interface Validacion {
  regla: string;
  ok: boolean;
  detalle: string;
}

export type EstatusTransaccion = "pendiente" | "aprobada" | "rechazada" | "expirada" | "fallida";

export interface Transaccion {
  id: string;
  tipo: string;
  estatus: EstatusTransaccion;
  resumen: string;
  detalle: Record<string, unknown>;
  validaciones: Validacion[];
  ejecutable: boolean;
  creada_en: string;
  expira_en: string;
  resuelta_en: string | null;
  resultado: Record<string, unknown> | null;
  motivo: string | null;
  mensaje: string;
}

// ------------------------------------------------------------ chat (SSE)
export type TipoPregunta =
  | "informativa"
  | "analitica"
  | "navegacional"
  | "transaccional"
  | "plan"
  | "conversacional"
  | "fuera_de_tema";

export interface EventoRuta {
  tipo: "ruta";
  pregunta: TipoPregunta;
  especialista: string;
  razon: string;
}

export interface EventoToken {
  tipo: "token";
  texto: string;
}

export interface EventoHerramienta {
  tipo: "herramienta";
  fase: "inicio" | "fin";
  id: string;
  nombre: string;
  argumentos?: Record<string, unknown> | null;
  ok?: boolean | null;
  codigo?: string | null;
  mensaje?: string | null;
}

export interface ColumnaTabla {
  nombre: string;
  etiqueta: string;
  tipo: "dimension" | "metrica";
  unidad?: string | null;
}

export interface EventoTabla {
  tipo: "tabla";
  id: string;
  titulo: string;
  columnas: ColumnaTabla[];
  filas: Fila[];
  periodo: string;
  fecha_corte: string;
  alcance_aplicado?: string | null;
  advertencias: string[];
  truncado: boolean;
  sql: string;
  parametros: unknown[];
  /** Consulta estructurada que produjo la tabla (para fijarla en el inicio). */
  consulta?: Record<string, unknown> | null;
}

/** Se agregó o quitó una gráfica del inicio del usuario. */
export interface EventoTablero {
  tipo: "tablero";
  accion: "agregado" | "quitado";
  id_widget: string;
  titulo: string;
}

export interface EventoGrafica {
  tipo: "grafica";
  id: string;
  opcion: Record<string, unknown>;
}

export interface EventoEnlace {
  tipo: "enlace";
  titulo: string;
  pantalla: string;
  filtros: Record<string, string>;
  /** Filtros en palabras («CEDIS Silao», «Baja cobertura»). */
  etiquetas?: string[];
  ruta: string;
}

export interface EventoTransaccion {
  tipo: "transaccion";
  id: string;
  tipo_transaccion: string;
  resumen: string;
  detalle: Record<string, unknown>;
  validaciones: Validacion[];
  ejecutable: boolean;
  mensaje: string;
}

export interface FragmentoFuente {
  cita: string;
  documento: string;
  titulo: string;
  seccion: string;
  origen: "real" | "sintetico";
  texto: string;
  sospechoso: boolean;
}

export interface EventoFuentes {
  tipo: "fuentes";
  id: string;
  fragmentos: FragmentoFuente[];
}

export interface EventoAclaracion {
  tipo: "aclaracion";
  mensaje: string;
  candidatos: string[];
}

export type EstadoVerificacion =
  | "verificada"
  | "corregida"
  | "abstencion"
  | "sin_contenido"
  | "no_aplica";

export interface EventoReemplazo {
  tipo: "reemplazo";
  texto: string;
}

export interface EventoVerificacion {
  tipo: "verificacion";
  estado: EstadoVerificacion;
  cifras_revisadas: number;
  cifras_sin_respaldo: string[];
  citas_revisadas: number;
  citas_invalidas: string[];
  parrafos_sin_cita: number;
  afirmaciones_sin_respaldo: number;
  revision_citas: string;
  regenerada: boolean;
}

export interface EventoGuardrail {
  tipo: "guardrail";
  etapa: "entrada" | "flujo" | "salida";
  reglas: string[];
  accion: "bloqueo" | "redaccion" | "aviso";
  detalle: string;
}

export interface EventoError {
  tipo: "error";
  mensaje: string;
}

export interface UsoTurno {
  llamadas_llm: number;
  tokens_entrada: number;
  tokens_salida: number;
  tokens_cache_lectura: number;
  tokens_cache_escritura: number;
  costo_usd: number;
  modelos: string[];
}

export interface EventoFin {
  tipo: "fin";
  conversacion_id: string;
  respuesta: string;
  pregunta: TipoPregunta | null;
  pasos: number;
  latencia_ms: number;
  uso: UsoTurno;
  verificacion: Partial<EventoVerificacion>;
  guardrails: Record<string, unknown>[];
  datos_sinteticos: boolean;
}

export type EventoChat =
  | EventoRuta
  | EventoToken
  | EventoHerramienta
  | EventoTabla
  | EventoTablero
  | EventoGrafica
  | EventoEnlace
  | EventoTransaccion
  | EventoFuentes
  | EventoAclaracion
  | EventoReemplazo
  | EventoVerificacion
  | EventoGuardrail
  | EventoError
  | EventoFin;
