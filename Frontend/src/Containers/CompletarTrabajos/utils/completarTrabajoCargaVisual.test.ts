import { describe, expect, it } from "vitest";
import { presentarCargaCompletarTrabajo, puedeAnunciarExitoCargaFotos } from "./completarTrabajoCargaVisual";

describe("presentarCargaCompletarTrabajo", () => {
  it("al recargar, con la cola vacía, vuelve el modo de pendientes y no anuncia éxito", () => {
    expect(
      presentarCargaCompletarTrabajo({
        fase: "idle",
        sessionActive: false,
        queueIncomplete: false,
        soloEvidencias: true,
      })
    ).toEqual({ ocultarModoPendiente: false, confirmar: false, aviso: null });
  });

  it("en reposo, con fotos todavía por subir, deja visible el modo de pendientes", () => {
    expect(
      presentarCargaCompletarTrabajo({
        fase: "idle",
        sessionActive: false,
        queueIncomplete: true,
        soloEvidencias: true,
      })
    ).toEqual({ ocultarModoPendiente: false, confirmar: false, aviso: null });
  });

  it("durante la subida oculta el modo de pendientes y no anuncia confirmación", () => {
    expect(
      presentarCargaCompletarTrabajo({
        fase: "activa",
        sessionActive: true,
        queueIncomplete: true,
        soloEvidencias: true,
      })
    ).toEqual({ ocultarModoPendiente: true, confirmar: false, aviso: null });
  });

  it("antes de que arranque la sesión muestra subida, no el modo de pendientes", () => {
    expect(
      presentarCargaCompletarTrabajo({
        fase: "activa",
        sessionActive: false,
        queueIncomplete: true,
        soloEvidencias: true,
      }).aviso
    ).toBe("subiendo");
  });

  it("con la cola local terminada mantiene Confirmando y no el modo de pendientes", () => {
    const view = presentarCargaCompletarTrabajo({
      fase: "activa",
      sessionActive: false,
      queueIncomplete: false,
      soloEvidencias: true,
    });
    expect(view).toEqual({
      ocultarModoPendiente: true,
      confirmar: true,
      aviso: "confirmando",
    });
  });

  it("guardar el trabajo, antes del modo de fotos, no cambia el formulario", () => {
    expect(
      presentarCargaCompletarTrabajo({
        fase: "activa",
        sessionActive: false,
        queueIncomplete: true,
        soloEvidencias: false,
      })
    ).toEqual({ ocultarModoPendiente: false, confirmar: false, aviso: null });
  });
});

describe("puedeAnunciarExitoCargaFotos", () => {
  it("anuncia éxito solo con el cierre confirmado y la visita vigente", () => {
    expect(puedeAnunciarExitoCargaFotos({ estado: "cerrado", descartada: false })).toBe(true);
  });

  it("no anuncia éxito si el resultado es incierto, falló, se canceló, se cerró o se desmontó", () => {
    for (const estado of ["no_confirmado", "rechazado_pending", "no_aplica", "stale"] as const) {
      expect(puedeAnunciarExitoCargaFotos({ estado, descartada: false })).toBe(false);
    }
    expect(puedeAnunciarExitoCargaFotos({ estado: "cerrado", descartada: true })).toBe(false);
  });
});
