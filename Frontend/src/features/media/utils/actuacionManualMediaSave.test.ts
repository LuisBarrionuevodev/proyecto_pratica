import { describe, expect, it, vi } from "vitest";
import type { MediaQueuedFile } from "../mediaTypes";
import { MEDIA_CATEGORIA_FOTO_ACTA } from "../mediaConstants";
import {
  countIncompleteQueueItems,
  countUploadableQueueItems,
  manualMediaSavePrimaryLabel,
  runManualMediaSave,
  shouldCloseInspectorFotosModalAfterSave,
} from "./actuacionManualMediaSave";

function pendingItem(id: string): MediaQueuedFile {
  return {
    localId: id,
    file: new File(["x"], "a.jpg", { type: "image/jpeg" }),
    categoria: MEDIA_CATEGORIA_FOTO_ACTA,
    tipoDocumento: null,
    phase: "pending",
    progressPct: 0,
    errorMessage: null,
    archivoId: null,
    previewUrl: null,
  };
}

describe("actuacionManualMediaSave", () => {
  it("cola vacía no llama uploadAll", async () => {
    const uploadAll = vi.fn();
    const result = await runManualMediaSave({
      rutaItemId: 1,
      uploadAll,
      getQueueItems: () => [],
      clearUploadedFromQueue: vi.fn(),
      reloadServer: vi.fn(),
    });
    expect(result.outcome).toBe("empty");
    expect(uploadAll).not.toHaveBeenCalled();
  });

  it("éxito completo limpia cola y refresca", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a")];
    const uploadAll = vi.fn(async () => {
      items = items.map((x) => ({ ...x, phase: "ready" as const, archivoId: 9 }));
    });
    const clear = vi.fn(() => {
      items = items.filter((x) => x.phase !== "ready");
    });
    const reload = vi.fn();
    const result = await runManualMediaSave({
      rutaItemId: 2,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: reload,
    });
    expect(uploadAll).toHaveBeenCalledTimes(1);
    expect(clear).toHaveBeenCalled();
    expect(reload).toHaveBeenCalled();
    expect(result.outcome).toBe("success");
  });

  it("refresh fallido tras éxito no cambia outcome", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a")];
    const uploadAll = vi.fn(async () => {
      items = [{ ...pendingItem("a"), phase: "ready", archivoId: 1 }];
    });
    const result = await runManualMediaSave({
      rutaItemId: 3,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: () => {
        items = [];
      },
      reloadServer: vi.fn(async () => {
        throw new Error("network");
      }),
    });
    expect(result.outcome).toBe("success");
    expect(result.refreshFailed).toBe(true);
  });

  it("complete exitoso no se considera fallido si después falla la recarga de la galería", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a")];
    const uploadAll = vi.fn(async () => {
      items = [{ ...pendingItem("a"), phase: "ready", archivoId: 42 }];
    });
    const feedbackError = vi.fn();
    const result = await runManualMediaSave({
      rutaItemId: 4,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: () => {
        items = [];
      },
      reloadServer: vi.fn(async () => {
        throw new Error("gallery GET failed");
      }),
    });
    expect(uploadAll).toHaveBeenCalledTimes(1);
    expect(result.outcome).toBe("success");
    expect(result.refreshFailed).toBe(true);
    expect(shouldCloseInspectorFotosModalAfterSave(result.outcome)).toBe(true);
    if (result.outcome === "partial") {
      feedbackError("Algunas fotos no se guardaron.");
    }
    expect(feedbackError).not.toHaveBeenCalled();
  });

  it("fallo parcial no limpia cola", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a"), pendingItem("b")];
    const uploadAll = vi.fn(async () => {
      items = [
        { ...pendingItem("a"), phase: "ready", archivoId: 1 },
        { ...pendingItem("b"), phase: "error", errorMessage: "Red" },
      ];
    });
    const clear = vi.fn();
    const result = await runManualMediaSave({
      rutaItemId: 4,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: vi.fn(),
    });
    expect(result.outcome).toBe("partial");
    expect(clear).not.toHaveBeenCalled();
  });

  it("subida completa READY + refresh de galería rechazado → éxito operativo y cola limpia", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a")];
    const uploadAll = vi.fn(async () => {
      items = [{ ...pendingItem("a"), phase: "ready", archivoId: 10 }];
    });
    const clear = vi.fn(() => {
      items = [];
    });
    const reload = vi.fn(async () => {
      throw new Error("refresh failed");
    });
    const result = await runManualMediaSave({
      rutaItemId: 5,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: reload,
    });
    expect(result.outcome).toBe("success");
    expect(result.refreshFailed).toBe(true);
    expect(clear).toHaveBeenCalled();
    expect(items).toHaveLength(0);
    expect(uploadAll).toHaveBeenCalledTimes(1);
    expect(reload).toHaveBeenCalledTimes(1);
  });

  it("ítems READY tras upload no se interpretan como fallo parcial", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a"), pendingItem("b")];
    const uploadAll = vi.fn(async () => {
      items = items.map((x, i) => ({ ...x, phase: "ready" as const, archivoId: i + 1 }));
    });
    const clear = vi.fn(() => {
      items = [];
    });
    const result = await runManualMediaSave({
      rutaItemId: 6,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: vi.fn(),
    });
    expect(result.outcome).toBe("success");
    expect(clear).toHaveBeenCalled();
  });

  it("error previo en cola + nuevo guardado exitoso → outcome success", async () => {
    let items: MediaQueuedFile[] = [
      { ...pendingItem("fail"), phase: "error", errorMessage: "Red anterior", archivoId: null },
    ];
    const uploadAll = vi.fn(async () => {
      items = [{ ...pendingItem("fail"), phase: "ready", archivoId: 99, errorMessage: null }];
    });
    const clear = vi.fn(() => {
      items = [];
    });
    const result = await runManualMediaSave({
      rutaItemId: 7,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: vi.fn(),
    });
    expect(result.outcome).toBe("success");
    expect(items).toHaveLength(0);
  });

  it("error con archivoId reconcilia con servidor sin re-subir", async () => {
    let items: MediaQueuedFile[] = [
      { ...pendingItem("a"), phase: "ready", archivoId: 1 },
      { ...pendingItem("b"), phase: "error", archivoId: 2, errorMessage: "Red anterior" },
    ];
    const uploadAll = vi.fn();
    const clear = vi.fn(() => {
      items = [];
    });
    const applyQueueItems = vi.fn((next: MediaQueuedFile[]) => {
      items = next;
    });
    const result = await runManualMediaSave({
      rutaItemId: 8,
      uploadAll,
      getQueueItems: () => items,
      applyQueueItems,
      clearUploadedFromQueue: clear,
      reloadServer: vi.fn(),
      fetchArchivosForReconcile: vi.fn().mockResolvedValue({
        foto_acta: [
          { ...pendingItem("a"), archivo_id: 1 },
          { ...pendingItem("b"), archivo_id: 2 },
        ].map((x, i) => ({
          archivo_id: i === 0 ? 1 : 2,
          original_filename: "a.jpg",
          content_type: "image/jpeg",
          byte_size: 1,
          uploaded_at: "2026-01-01",
          categoria: MEDIA_CATEGORIA_FOTO_ACTA,
        })),
        foto_documentacion_local: [],
        foto_inspeccion: [],
      }),
    });
    expect(uploadAll).toHaveBeenCalledTimes(1);
    expect(result.outcome).toBe("success");
    expect(clear).toHaveBeenCalled();
  });

  it("error con archivoId sin READY en servidor no se omite: reintenta uploadAll y queda parcial", async () => {
    let items: MediaQueuedFile[] = [
      { ...pendingItem("b"), phase: "error", archivoId: 2, errorMessage: "complete falló" },
    ];
    const uploadAll = vi.fn(async () => {
      items = [{ ...items[0], phase: "error", archivoId: 2, errorMessage: "complete falló" }];
    });
    const result = await runManualMediaSave({
      rutaItemId: 81,
      uploadAll,
      getQueueItems: () => items,
      applyQueueItems: (next) => {
        items = next;
      },
      clearUploadedFromQueue: vi.fn(),
      reloadServer: vi.fn(),
      fetchArchivosForReconcile: vi.fn().mockResolvedValue({
        foto_acta: [],
        foto_documentacion_local: [],
        foto_inspeccion: [],
      }),
    });
    expect(uploadAll).toHaveBeenCalledTimes(1);
    expect(result.outcome).toBe("partial");
  });

  it("tras upload, error stale con archivoId reconcilia a success si el servidor confirma", async () => {
    let items: MediaQueuedFile[] = [pendingItem("a")];
    const uploadAll = vi.fn(async () => {
      items = [
        { ...pendingItem("a"), phase: "ready", archivoId: 5 },
        { ...pendingItem("b"), phase: "error", archivoId: 6, errorMessage: "timeout previo" },
      ];
    });
    const clear = vi.fn(() => {
      items = [];
    });
    const result = await runManualMediaSave({
      rutaItemId: 9,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: vi.fn(),
      fetchArchivosForReconcile: vi.fn().mockResolvedValue({
        foto_acta: [
          {
            archivo_id: 5,
            original_filename: "a.jpg",
            content_type: "image/jpeg",
            byte_size: 1,
            uploaded_at: "2026-01-01",
            categoria: MEDIA_CATEGORIA_FOTO_ACTA,
          },
          {
            archivo_id: 6,
            original_filename: "b.jpg",
            content_type: "image/jpeg",
            byte_size: 1,
            uploaded_at: "2026-01-01",
            categoria: MEDIA_CATEGORIA_FOTO_ACTA,
          },
        ],
        foto_documentacion_local: [],
        foto_inspeccion: [],
      }),
    });
    expect(result.outcome).toBe("success");
    expect(clear).toHaveBeenCalled();
  });

  it("countUploadableQueueItems ignora READY", () => {
    expect(
      countUploadableQueueItems([
        { ...pendingItem("a"), phase: "ready", archivoId: 1 },
      ])
    ).toBe(0);
  });

  it("countIncompleteQueueItems incluye error con archivoId (no es READY)", () => {
    expect(
      countIncompleteQueueItems([
        { ...pendingItem("b"), phase: "error", archivoId: 9, errorMessage: "Red" },
      ])
    ).toBe(1);
    expect(
      countIncompleteQueueItems([{ ...pendingItem("a"), phase: "ready", archivoId: 1 }])
    ).toBe(0);
  });

  it("upload lanza pero servidor tiene archivo → success (reconciliación)", async () => {
    let items: MediaQueuedFile[] = [
      { ...pendingItem("a"), phase: "error", archivoId: null, errorMessage: "Red" },
    ];
    const uploadAll = vi.fn(async () => {
      items = [{ ...pendingItem("a"), phase: "error", archivoId: 55, errorMessage: "Red" }];
    });
    const clear = vi.fn(() => {
      items = [];
    });
    const result = await runManualMediaSave({
      rutaItemId: 10,
      uploadAll,
      getQueueItems: () => items,
      clearUploadedFromQueue: clear,
      reloadServer: vi.fn(),
      fetchArchivosForReconcile: vi.fn().mockResolvedValue({
        foto_acta: [
          {
            archivo_id: 55,
            original_filename: "a.jpg",
            content_type: "image/jpeg",
            byte_size: 1,
            uploaded_at: "2026-01-01",
            categoria: MEDIA_CATEGORIA_FOTO_ACTA,
          },
        ],
        foto_documentacion_local: [],
        foto_inspeccion: [],
      }),
    });
    expect(result.outcome).toBe("success");
    expect(clear).toHaveBeenCalled();
  });

  it("manualMediaSavePrimaryLabel usa CONTINUAR SUBIDA con reintentos", () => {
    expect(manualMediaSavePrimaryLabel(2, true)).toBe("CONTINUAR SUBIDA");
    expect(manualMediaSavePrimaryLabel(0, false)).toBe("GUARDAR FOTOS");
  });
});
