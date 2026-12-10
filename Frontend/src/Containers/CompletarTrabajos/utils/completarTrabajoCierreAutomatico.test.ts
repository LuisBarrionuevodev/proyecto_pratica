import { describe, expect, it, vi } from "vitest";
import { MEDIA_CATEGORIA_FOTO_ACTA } from "../../../features/media/mediaConstants";
import type { MediaQueuedFile } from "../../../features/media/mediaTypes";
import {
  COMPLETAR_TRABAJO_CIERRE_EXPLICITO_AVISO_COMPARTIDO,
  COMPLETAR_TRABAJO_CIERRE_EXPLICITO_PREGUNTA,
  COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE,
  COMPLETAR_TRABAJO_FOTOS_MINIATURAS_MESSAGE,
  confirmarCierreAutomaticoTrasSeleccion,
  confirmarCierreExplicitoPeseACargaIncompleta,
  decidirPasoCierreTrasSeleccion,
  huellaColaConfirmada,
  puedePedirCierreAutomatico,
  textoBurbujaFotosPendientesModal,
  textoDialogoCierreExplicitoFotos,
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

function detalle(opts: { pending: number; abierto: boolean; gen?: number }) {
  return {
    row: {
      trabajo_guardado_evidencias_pendientes: opts.abierto,
      media_resumen: {
        tiene_evidencias_pendientes: opts.abierto,
        evidencias_pendientes_total: opts.pending,
        evidencias_cierre_gen: opts.gen ?? 0,
      },
    },
    ui_policy: { solo_evidencias_pendientes: opts.abierto },
  } as never;
}

describe("textos de fotos pendientes", () => {
  it("sin carga anterior incierta, la burbuja es solo el aviso de miniaturas", () => {
    const texto = textoBurbujaFotosPendientesModal({
      mostrarMiniaturas: true,
      hayCargaAnteriorIncierta: false,
    });
    expect(texto).toBe(COMPLETAR_TRABAJO_FOTOS_MINIATURAS_MESSAGE);
    expect(texto).not.toContain(COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE);
  });

  it("unifica miniaturas y carga anterior en una sola burbuja", () => {
    const texto = textoBurbujaFotosPendientesModal({
      mostrarMiniaturas: true,
      hayCargaAnteriorIncierta: true,
    });
    expect(texto).toContain(COMPLETAR_TRABAJO_FOTOS_MINIATURAS_MESSAGE);
    expect(texto).toContain(COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE);
    expect(texto?.startsWith(COMPLETAR_TRABAJO_FOTOS_MINIATURAS_MESSAGE)).toBe(true);
  });

  it("con galería cargando, solo el aviso de carga anterior si aplica", () => {
    expect(
      textoBurbujaFotosPendientesModal({
        mostrarMiniaturas: false,
        hayCargaAnteriorIncierta: true,
      })
    ).toBe(COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE);
    expect(
      textoBurbujaFotosPendientesModal({
        mostrarMiniaturas: false,
        hayCargaAnteriorIncierta: false,
      })
    ).toBeNull();
  });

  it("el diálogo junta la pregunta y el aviso de trabajo compartido", () => {
    const texto = textoDialogoCierreExplicitoFotos();
    expect(texto).toContain(COMPLETAR_TRABAJO_CIERRE_EXPLICITO_PREGUNTA);
    expect(texto).toContain(COMPLETAR_TRABAJO_CIERRE_EXPLICITO_AVISO_COMPARTIDO);
    expect(texto).toContain("trabajo compartido");
  });
});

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
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [],
      fetchDetalle: vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: true })),
      postCerrar,
    });
    expect(r.estado).toBe("no_confirmado");
    expect(postCerrar).toHaveBeenCalledTimes(1);
  });

  it("respuesta perdida y consulta con marca apagada y cero PENDING: éxito por consulta", async () => {
    const fetchDetalle = vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: false }));
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [],
      fetchDetalle,
      postCerrar: vi.fn().mockRejectedValue(new Error("network")),
    });
    expect(r.estado).toBe("cerrado");
    expect(r.alreadyClosed).toBe(true);
    expect(fetchDetalle).toHaveBeenCalledTimes(1);
  });

  it("reintento con closed true anuncia éxito", async () => {
    const postCerrar = vi.fn().mockResolvedValue({ closed: true, already_closed: true });
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [queued("ready", 2)],
      fetchDetalle: vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: false })),
      postCerrar,
    });
    expect(r.estado).toBe("cerrado");
    expect(r.alreadyClosed).toBe(true);
  });

  it("el servidor rechaza si todavía hay PENDING, aunque el cliente haya leído cero", async () => {
    const postCerrar = vi.fn().mockResolvedValue({
      closed: false,
      pending_count: 1,
      evidencias_cierre_gen: 4,
    });
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [],
      fetchDetalle: vi.fn().mockResolvedValue(detalle({ pending: 0, abierto: true })),
      postCerrar,
    });
    expect(r.estado).toBe("rechazado_pending");
    expect(r.evidenciasCierreGen).toBe(4);
    expect(postCerrar).toHaveBeenCalledTimes(1);
  });

  it("si el detalle informa PENDING, igual se pide el cierre y el servidor decide", async () => {
    const postCerrar = vi.fn().mockResolvedValue({
      closed: false,
      pending_count: 1,
      evidencias_cierre_gen: 2,
    });
    const fetchDetalle = vi.fn().mockResolvedValue(detalle({ pending: 1, abierto: true }));
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [queued("ready", 1)],
      fetchDetalle,
      postCerrar,
    });
    expect(r.estado).toBe("rechazado_pending");
    expect(postCerrar).toHaveBeenCalledTimes(1);
    expect(fetchDetalle).not.toHaveBeenCalled();
  });

  it("una confirmación lenta sigue en curso y, si responde a tiempo, cierra", async () => {
    vi.useFakeTimers();
    try {
      const postCerrar = vi.fn(
        () =>
          new Promise((resolve) => {
            setTimeout(() => resolve({ closed: true, evidencias_cierre_gen: 1 }), 12_000);
          })
      );
      let settled = false;
      const pending = confirmarCierreAutomaticoTrasSeleccion({
        rutaItemId: 1,
        huboSeleccionEnEstaVisita: true,
        queue: [],
        fetchDetalle: vi.fn(),
        postCerrar: postCerrar as never,
        timeoutMs: 20_000,
      }).then((value) => {
        settled = true;
        return value;
      });
      await vi.advanceTimersByTimeAsync(8_000);
      expect(settled).toBe(false);
      await vi.advanceTimersByTimeAsync(4_000);
      await expect(pending).resolves.toMatchObject({ estado: "cerrado" });
    } finally {
      vi.useRealTimers();
    }
  });

  it("carga normal: cola READY y closed true cierra el modal sin pregunta", async () => {
    const postCerrar = vi.fn().mockResolvedValue({ closed: true, pending_count: 0, evidencias_cierre_gen: 1 });
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [queued("ready", 4)],
      postCerrar,
    });
    expect(r.estado).toBe("cerrado");
    expect(postCerrar).toHaveBeenCalledWith(1);
    expect(
      decidirPasoCierreTrasSeleccion({ seleccionActualConfirmada: true, estadoServidor: r.estado })
    ).toBe("cerrar_modal");
  });

  it("corte y continuación sin salir: cola incompleta no pide cierre; al quedar READY sí", () => {
    const cortada = [queued("ready", 1), queued("error", 2)];
    expect(
      puedePedirCierreAutomatico({ huboSeleccionEnEstaVisita: true, queue: cortada })
    ).toBe(false);
    expect(
      decidirPasoCierreTrasSeleccion({
        seleccionActualConfirmada: false,
        estadoServidor: "rechazado_pending",
      })
    ).toBe("seguir_recuperando");
    const reanudada = [queued("ready", 1), queued("ready", 2)];
    expect(
      puedePedirCierreAutomatico({ huboSeleccionEnEstaVisita: true, queue: reanudada })
    ).toBe(true);
    expect(huellaColaConfirmada(reanudada)).not.toBe(huellaColaConfirmada([queued("ready", 1)]));
    expect(
      decidirPasoCierreTrasSeleccion({
        seleccionActualConfirmada: true,
        estadoServidor: "cerrado",
      })
    ).toBe("cerrar_modal");
  });

  it("reingreso: selección nueva READY y PENDING anterior → pregunta, no cierra solo", async () => {
    const postCerrar = vi.fn().mockResolvedValue({
      closed: false,
      pending_count: 1,
      evidencias_cierre_gen: 3,
    });
    const r = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [queued("ready", 10)],
      postCerrar,
    });
    expect(r.estado).toBe("rechazado_pending");
    expect(r.evidenciasCierreGen).toBe(3);
    expect(postCerrar.mock.calls[0][1]).toBeUndefined();
    expect(
      decidirPasoCierreTrasSeleccion({ seleccionActualConfirmada: true, estadoServidor: r.estado })
    ).toBe("confirmar_carga_anterior");
  });

  it("nuevo fallo de la selección actual no abre la confirmación", () => {
    expect(
      decidirPasoCierreTrasSeleccion({
        seleccionActualConfirmada: false,
        estadoServidor: "no_aplica",
      })
    ).toBe("seguir_recuperando");
  });

  it("si la confirmación no responde, vence en incierto y la respuesta tardía no es éxito", async () => {
    vi.useFakeTimers();
    try {
      let release: (value: unknown) => void = () => undefined;
      const hung = new Promise((resolve) => {
        release = resolve;
      });
      const pending = confirmarCierreAutomaticoTrasSeleccion({
        rutaItemId: 1,
        huboSeleccionEnEstaVisita: true,
        queue: [],
        fetchDetalle: () => hung as Promise<never>,
        postCerrar: () => hung as Promise<never>,
        timeoutMs: 20_000,
      });
      await vi.advanceTimersByTimeAsync(19_000);
      let settled = false;
      void pending.then(() => {
        settled = true;
      });
      await Promise.resolve();
      expect(settled).toBe(false);
      await vi.advanceTimersByTimeAsync(1_000);
      await expect(pending).resolves.toMatchObject({ estado: "no_confirmado" });
      release(detalle({ pending: 0, abierto: false }));
      await vi.advanceTimersByTimeAsync(5_000);
      await expect(pending).resolves.toMatchObject({ estado: "no_confirmado" });
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("confirmarCierreExplicitoPeseACargaIncompleta", () => {
  it("Cerrar pendiente: respuesta closed cierra aunque quede PENDING", async () => {
    const postCerrar = vi.fn().mockResolvedValue({
      closed: true,
      pending_count: 1,
      accepted_incomplete: true,
      evidencias_cierre_gen: 2,
    });
    const r = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 9,
      evidenciasCierreGen: 2,
      postCerrar,
    });
    expect(r.estado).toBe("cerrado");
    expect(postCerrar).toHaveBeenCalledWith(9, {
      aceptarCargaIncompleta: true,
      evidenciasCierreGen: 2,
    });
  });

  it("already_closed no afirma quién cerró", async () => {
    const r = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: 1,
      postCerrar: vi.fn().mockResolvedValue({
        closed: true,
        already_closed: true,
        evidencias_cierre_gen: 1,
      }),
    });
    expect(r.estado).toBe("cerrado");
    expect(r.alreadyClosed).toBe(true);
  });

  it("stale descarta la pregunta y no actualiza la gen congelada en el POST", async () => {
    const postCerrar = vi.fn().mockResolvedValue({
      closed: false,
      stale: true,
      evidencias_cierre_gen: 9,
    });
    const r = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: 4,
      postCerrar,
    });
    expect(r.estado).toBe("stale");
    expect(
      decidirPasoCierreTrasSeleccion({
        seleccionActualConfirmada: true,
        estadoServidor: r.estado,
      })
    ).toBe("descartar_pregunta");
    expect(postCerrar).toHaveBeenCalledWith(1, {
      aceptarCargaIncompleta: true,
      evidenciasCierreGen: 4,
    });
  });

  it("Seguir revisando no llama al cierre explícito", () => {
    const postCerrar = vi.fn();
    expect(
      decidirPasoCierreTrasSeleccion({
        seleccionActualConfirmada: true,
        estadoServidor: "rechazado_pending",
      })
    ).toBe("confirmar_carga_anterior");
    expect(postCerrar).not.toHaveBeenCalled();
  });

  it("respuesta perdida no se confirma por GET aunque la marca esté apagada", async () => {
    const fetchDetalle = vi.fn().mockResolvedValue(detalle({ pending: 2, abierto: false, gen: 2 }));
    const r = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: 2,
      postCerrar: vi.fn().mockRejectedValue(new Error("network")),
      fetchDetalle,
    });
    expect(r.estado).toBe("no_confirmado");
    expect(fetchDetalle).not.toHaveBeenCalled();
  });

  it("reintento con la misma gen después de perder la respuesta: POST otra vez", async () => {
    const postCerrar = vi
      .fn()
      .mockRejectedValueOnce(new Error("network"))
      .mockResolvedValueOnce({ closed: true, already_closed: true, evidencias_cierre_gen: 2 });
    const perdido = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: 2,
      postCerrar,
    });
    expect(perdido.estado).toBe("no_confirmado");
    const reintento = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: 2,
      postCerrar,
    });
    expect(reintento.estado).toBe("cerrado");
    expect(reintento.alreadyClosed).toBe(true);
    expect(postCerrar).toHaveBeenNthCalledWith(2, 1, {
      aceptarCargaIncompleta: true,
      evidenciasCierreGen: 2,
    });
  });

  it("reintento con gen vieja tras intent nuevo: stale, no cierra", async () => {
    const postCerrar = vi.fn().mockResolvedValue({
      closed: false,
      stale: true,
      evidencias_cierre_gen: 5,
    });
    const r = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: 4,
      postCerrar,
    });
    expect(r.estado).toBe("stale");
  });

  it("dos sesiones: el automático rechaza; el explícito manda la gen congelada", async () => {
    const auto = vi.fn().mockResolvedValue({
      closed: false,
      pending_count: 1,
      evidencias_cierre_gen: 7,
    });
    const explicito = vi.fn().mockResolvedValue({ closed: true, pending_count: 1, evidencias_cierre_gen: 7 });
    const primero = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: 1,
      huboSeleccionEnEstaVisita: true,
      queue: [queued("ready", 3)],
      postCerrar: auto,
    });
    expect(primero.estado).toBe("rechazado_pending");
    expect(primero.evidenciasCierreGen).toBe(7);
    const segundo = await confirmarCierreExplicitoPeseACargaIncompleta({
      rutaItemId: 1,
      evidenciasCierreGen: primero.evidenciasCierreGen as number,
      postCerrar: explicito,
    });
    expect(segundo.estado).toBe("cerrado");
    expect(auto.mock.calls[0][1]).toBeUndefined();
    expect(explicito).toHaveBeenCalledWith(1, {
      aceptarCargaIncompleta: true,
      evidenciasCierreGen: 7,
    });
  });
});
