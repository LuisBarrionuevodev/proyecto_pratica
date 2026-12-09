import { describe, expect, it } from "vitest";
import { MEDIA_CATEGORIA_FOTO_ACTA } from "../../../features/media/mediaConstants";
import type { MediaQueuedFile } from "../../../features/media/mediaTypes";
import { describirResultadoSeleccionCompletar } from "./completarTrabajoSeleccionMediaNotice";

function queued(
  phase: MediaQueuedFile["phase"],
  archivoId: number | null = null
): MediaQueuedFile {
  return {
    localId: phase + String(archivoId ?? "x"),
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

describe("describirResultadoSeleccionCompletar", () => {
  it("corte con cola parcial: reintenta solo esta selección", () => {
    const notice = describirResultadoSeleccionCompletar({
      queue: [queued("ready", 1), queued("error", null)],
      serverPendingTotal: 0,
      sharedPendingOpen: true,
    });
    expect(notice.kind).toBe("incompleta");
    expect(notice.offerContinueUpload).toBe(true);
    expect(notice.message).toContain("esta selección");
    expect(notice.message).not.toContain("No hay archivos pendientes conocidos");
  });

  it("carga posterior sin corte: selección lista y marca S, sin decir que fallaron", () => {
    const notice = describirResultadoSeleccionCompletar({
      queue: [],
      serverPendingTotal: 0,
      sharedPendingOpen: true,
    });
    expect(notice.kind).toBe("lista_marca_compartida");
    expect(notice.offerContinueUpload).toBe(false);
    expect(notice.message).toContain("No hay archivos pendientes conocidos");
    expect(notice.message).toContain("Finalizar por ahora");
    expect(notice.message).not.toContain("no terminaron");
  });

  it("PENDING anterior no se presenta como fallo de la última foto ni se ofrece Continuar", () => {
    const notice = describirResultadoSeleccionCompletar({
      queue: [queued("ready", 4)],
      serverPendingTotal: 1,
      sharedPendingOpen: true,
    });
    expect(notice.kind).toBe("lista_pending_servidor");
    expect(notice.offerContinueUpload).toBe(false);
    expect(notice.message).toContain("esta selección se guardaron");
    expect(notice.message).toContain("Continuar subida no los termina");
    expect(notice.message).toContain("mismo archivo");
    expect(notice.message).toContain("no se recuperan");
  });

  it("complete con respuesta perdida sigue en la selección si el ítem no está READY", () => {
    const notice = describirResultadoSeleccionCompletar({
      queue: [queued("error", 9)],
      serverPendingTotal: 1,
      sharedPendingOpen: true,
    });
    expect(notice.kind).toBe("incompleta");
    expect(notice.offerContinueUpload).toBe(true);
  });

  it("detalle ilegible no afirma ni fallo ni que no haya pendientes", () => {
    const notice = describirResultadoSeleccionCompletar({
      queue: [],
      serverPendingTotal: null,
      sharedPendingOpen: true,
    });
    expect(notice.kind).toBe("estado_desconocido");
    expect(notice.offerContinueUpload).toBe(false);
    expect(notice.message).toContain("No se afirma");
  });
});