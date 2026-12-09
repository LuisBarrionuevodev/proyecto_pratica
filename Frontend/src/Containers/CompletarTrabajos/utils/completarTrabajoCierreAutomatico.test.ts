import { describe, expect, it, vi } from "vitest";
import { MEDIA_CATEGORIA_FOTO_ACTA } from "../../../features/media/mediaConstants";
import type { MediaQueuedFile } from "../../../features/media/mediaTypes";
import {
  confirmarCierreAutomaticoTrasSeleccion,
  puedePedirCierreAutomatico,
} from "./completarTrabajoCierreAutomatico";

function queued(phase: MediaQueuedFile["phase"], archivoId: number | null = null): MediaQueuedFile {
  return {
    localId: phase,
    file: new File(["x"], "f.jpg", { type: "image/jpeg" }),
    categoria: MEDIA_CATEGORIA_FOTO_ACTA,
    tipoDocumento: null,
    phase,
    progressPct: phase === "ready" ? 100 : 0,
    errorMessage: phase === "error" ? "Red" : null,
    archivoId,
    previewUrl: null,
  };
}

function detalle(opts: { pending: number; abierto: boolean }) {
  return {
    row: {
      trabajo_guardado_evidencias_pendientes: opts.abierto,
      media_resumen: {
        tiene_evidencias_pendientes: opts.abierto,
        evidencias_pendientes_total: opts.pending,
      },
    },
    ui_policy: { solo_evidencias_pendientes: opts.abierto },
  } as never;
}

describe("puedePedirCierreAutomatico", () => {
  it("cola vacía al recargar, sin selección nueva, no es éxito", () => {
    expect(
      puedePedirCierreAutomatico({ huboSeleccionEnEstaVisita: false, queue: [] })
    ).toBe(false);
  });

  it("selección nueva terminada sí puede pedir el cierre", () => {
    expect(
      puedePedirCierreAutomatico({
        huboSeleccionEnEstaVisita: true,
        queue: [queued("ready", 1)],
      })
    ).toBe(true);
  });

  it("una foto sin confirmar no pide el cierre", () => {
    expect(
      puedePedirCierreAutomatico({
        huboSeleccionEnEstaVisita: true,
        queue: [queued("error", 3)],
      })
    ).toBe(false);
  });
});

describe("confirmarCierreAutomaticoTrasSeleccion", () => {
  it("respuesta perdida y consulta con marca aún abierta: no anuncia éxito", async () => {
    const postCerrar = vi.fn().mockRejectedValue(new Error("network"));
    const estado = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [],
      fetchDetalle: vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: true })),
      postCerrar,
    });
    expect(estado).toBe("no_confirmado");
    expect(postCerrar).toHaveBeenCalledTimes(1);
  });

  it("respuesta perdida y consulta con marca apagada y cero PENDING: éxito por consulta", async () => {
    const fetchDetalle = vi
      .fn()
      .mockResolvedValueOnce(detalle({ pending: 0, abierto: true }))
      .mockResolvedValueOnce(detalle({ pending: 0, abierto: false }));
    const estado = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [],
      fetchDetalle,
      postCerrar: vi.fn().mockRejectedValue(new Error("network")),
    });
    expect(estado).toBe("cerrado");
  });

  it("reintento idempotente con closed true anuncia éxito", async () => {
    const postCerrar = vi.fn().mockResolvedValue({ closed: true, already_closed: true });
    const estado = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [queued("ready", 2)],
      fetchDetalle: vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: false })),
      postCerrar,
    });
    expect(estado).toBe("cerrado");
  });

  it("el servidor rechaza si todavía hay PENDING, aunque el cliente haya leído cero", async () => {
    const estado = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [],
      fetchDetalle: vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: true })),
      postCerrar: vi.fn().mockResolvedValue({ closed: false, pending_count: 1 }),
    });
    expect(estado).toBe("rechazado_pending");
  });
});
