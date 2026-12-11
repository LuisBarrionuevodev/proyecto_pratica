import { describe, expect, it } from "vitest";
import {
  completarTrabajosPathConFecha,
  normalizeFechasFotosPendientes,
  parseCompletarTrabajosFechaQuery,
} from "./completarTrabajosFechaQuery";

describe("parseCompletarTrabajosFechaQuery", () => {
  it("acepta DATE calendario y rechaza timestamps", () => {
    expect(parseCompletarTrabajosFechaQuery("2026-12-09")).toBe("2026-12-09");
    expect(parseCompletarTrabajosFechaQuery("2026-12-09T03:00:00.000Z")).toBeNull();
    expect(parseCompletarTrabajosFechaQuery("09/12/2026")).toBeNull();
    expect(parseCompletarTrabajosFechaQuery("")).toBeNull();
  });
});

describe("normalizeFechasFotosPendientes", () => {
  it("tolera respuesta vieja sin fechas y deduplica", () => {
    expect(normalizeFechasFotosPendientes(undefined)).toEqual([]);
    expect(normalizeFechasFotosPendientes(null)).toEqual([]);
    expect(normalizeFechasFotosPendientes(["2026-12-09", "2020-01-15", "2026-12-09"])).toEqual([
      "2020-01-15",
      "2026-12-09",
    ]);
  });
});

describe("completarTrabajosPathConFecha", () => {
  it("arma el query de día operativo", () => {
    expect(completarTrabajosPathConFecha("2026-12-03")).toBe("/completarTrabajos?fecha=2026-12-03");
  });
});
