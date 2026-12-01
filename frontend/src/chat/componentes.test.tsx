import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { filtrosDeUrl } from "../erp/PantallaTabla";
import { TarjetaTransaccion } from "./TarjetaTransaccion";
import type { DatosTarjeta } from "./TarjetaTransaccion";
import { TextoRespuesta } from "./TextoRespuesta";

const propuesta: DatosTarjeta = {
  id: "tx-1",
  tipo: "registrar_pago",
  resumen: "Registrar pago de 50,000.00 MXN a F-0001",
  detalle: { factura: "F-0001", monto: 50000, metodo: "transferencia" },
  validaciones: [
    { regla: "factura_con_saldo", ok: true, detalle: "Saldo de F-0001: 80,000.00 MXN" },
    { regla: "referencia_unica", ok: true, detalle: "Referencia nueva" },
  ],
  ejecutable: true,
  mensaje: "Revisa y aprueba.",
};

const respuesta = (cuerpo: unknown, status = 200) =>
  new Response(JSON.stringify(cuerpo), { status, headers: { "Content-Type": "application/json" } });

describe("TarjetaTransaccion", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("aprueba solo tras el clic y muestra el resultado", async () => {
    const fetchFalso = vi.fn().mockResolvedValue(
      respuesta({ ...propuesta, estatus: "aprobada", resultado: { factura: "F-0001", pago_id: 9 }, mensaje: "Se registró el pago." }),
    );
    vi.stubGlobal("fetch", fetchFalso);
    render(<TarjetaTransaccion datos={propuesta} />);
    expect(fetchFalso).not.toHaveBeenCalled();
    expect(screen.getByText("Pendiente de aprobación")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Aprobar" }));
    expect(fetchFalso.mock.calls[0][0]).toBe("/api/transacciones/tx-1/aprobar");
    expect(await screen.findByText("Aprobada y ejecutada")).toBeInTheDocument();
    expect(screen.getByText("Se registró el pago.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Aprobar" })).not.toBeInTheDocument();
  });

  it("muestra el 409 del servidor y el estatus real", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        respuesta(
          { detail: { codigo: "expirada", mensaje: "La propuesta expiró; pídela de nuevo.", transaccion: { estatus: "expirada" } } },
          409,
        ),
      ),
    );
    render(<TarjetaTransaccion datos={propuesta} />);
    await userEvent.click(screen.getByRole("button", { name: "Aprobar" }));
    expect(await screen.findByText("La propuesta expiró; pídela de nuevo.")).toBeInTheDocument();
    expect(screen.getByText("Expirada")).toBeInTheDocument();
  });

  it("no ofrece aprobar si una validación falla", () => {
    render(
      <TarjetaTransaccion
        datos={{ ...propuesta, ejecutable: false, validaciones: [{ regla: "x", ok: false, detalle: "Sin saldo" }] }}
      />,
    );
    expect(screen.queryByRole("button", { name: "Aprobar" })).not.toBeInTheDocument();
    expect(screen.getByText(/No se puede aprobar/)).toBeInTheDocument();
  });

  it("rechaza con motivo", async () => {
    const fetchFalso = vi.fn().mockResolvedValue(respuesta({ ...propuesta, estatus: "rechazada", mensaje: "Rechazada." }));
    vi.stubGlobal("fetch", fetchFalso);
    render(<TarjetaTransaccion datos={propuesta} />);
    await userEvent.click(screen.getByRole("button", { name: "Rechazar" }));
    await userEvent.type(screen.getByLabelText("Motivo del rechazo"), "monto equivocado");
    await userEvent.click(screen.getByRole("button", { name: "Confirmar rechazo" }));
    await waitFor(() => expect(screen.getByText("Rechazada")).toBeInTheDocument());
    expect(JSON.parse(fetchFalso.mock.calls[0][1].body)).toEqual({ motivo: "monto equivocado" });
  });
});

describe("TextoRespuesta", () => {
  const fuentes = {
    "POL-CRED-01 §3": {
      cita: "POL-CRED-01 §3",
      documento: "POL-CRED-01",
      titulo: "Política de crédito",
      seccion: "Plazos",
      origen: "sintetico" as const,
      texto: "Un distribuidor nuevo inicia con 30 días.",
      sospechoso: false,
    },
  };

  it("dibuja las citas y muestra el fragmento al abrirlas", async () => {
    render(
      <MemoryRouter>
        <TextoRespuesta texto="El plazo es de 30 días [POL-CRED-01 §3]." fuentes={fuentes} />
      </MemoryRouter>,
    );
    await userEvent.click(screen.getByRole("button", { name: "POL-CRED-01 §3" }));
    const ficha = screen.getByRole("note", { name: "Fuente POL-CRED-01 §3" });
    expect(ficha).toHaveTextContent("Un distribuidor nuevo inicia con 30 días.");
    expect(ficha).toHaveTextContent("Sintético");
    await userEvent.click(screen.getByRole("button", { name: "Cerrar fuente" }));
    expect(screen.queryByRole("note")).not.toBeInTheDocument();
  });

  it("marca una cita sin fuente y no interpreta HTML", () => {
    const { container } = render(
      <MemoryRouter>
        <TextoRespuesta texto={'Dato [INVENTADO-9 §1] <img src=x onerror="alert(1)">'} fuentes={fuentes} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("button", { name: "INVENTADO-9 §1" })).toHaveAttribute(
      "title",
      "Cita no encontrada entre las fuentes de este turno",
    );
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("filtrosDeUrl", () => {
  it("toma solo los filtros que la pantalla acepta", () => {
    const pantalla = {
      clave: "pedidos",
      titulo: "Pedidos",
      area: "ventas",
      ruta: "/ventas/pedidos",
      filtros: [
        { nombre: "cliente", etiqueta: "Cliente", tipo: "texto" as const, opciones: [], ayuda: "" },
        { nombre: "atrasados", etiqueta: "Atrasados", tipo: "si" as const, opciones: [], ayuda: "" },
      ],
    };
    const p = new URLSearchParams("cliente=%20C0001%20&atrasados=si&pagina=2&otro=x&cedis=");
    expect(filtrosDeUrl(p, pantalla)).toEqual({ cliente: "C0001", atrasados: "si" });
  });
});
