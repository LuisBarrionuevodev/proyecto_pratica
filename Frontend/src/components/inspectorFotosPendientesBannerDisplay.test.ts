import { describe, expect, it } from "vitest";
import {
  etiquetaFechaFotosPendientes,
  fechasFotosPendientesParaMostrar,
} from "./inspectorFotosPendientesBannerDisplay";

describe("fechasFotosPendientesParaMostrar", () => {
  const fechas = ["2020-01-15", "2026-12-03", "2026-12-09"];

  it("en escritorio muestra todas", () => {
    expect(fechasFotosPendientesParaMostrar({ fechas, expandido: false, esMovil: false })).toEqual({
      visibles: fechas,
      ocultas: 0,
    });
  });

  it("en móvil muestra pocas y Ver todas cubre el resto", () => {
    expect(fechasFotosPendientesParaMostrar({ fechas, expandido: false, esMovil: true })).toEqual({
      visibles: ["2020-01-15", "2026-12-03"],
      ocultas: 1,
    });
    expect(fechasFotosPendientesParaMostrar({ fechas, expandido: true, esMovil: true }).ocultas).toBe(0);
  });
});

describe("etiquetaFechaFotosPendientes", () => {
  it("usa DD/MM/YYYY de calendario", () => {
    expect(etiquetaFechaFotosPendientes("2026-12-03")).toBe("03/12/2026");
  });
});
