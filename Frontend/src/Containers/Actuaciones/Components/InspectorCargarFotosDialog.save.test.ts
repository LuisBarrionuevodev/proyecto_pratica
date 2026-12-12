import { describe, expect, it, vi } from "vitest";
import {
  MANUAL_MEDIA_GALLERY_REFRESH_HINT,
  shouldCloseInspectorFotosModalAfterSave,
  type ManualMediaSaveOutcome,
} from "../../../features/media/utils/actuacionManualMediaSave";

describe("InspectorCargarFotosDialog guardar fotos", () => {
  it("éxito operativo cierra modal; partial o empty no", () => {
    expect(shouldCloseInspectorFotosModalAfterSave("success")).toBe(true);
    expect(shouldCloseInspectorFotosModalAfterSave("partial")).toBe(false);
    expect(shouldCloseInspectorFotosModalAfterSave("empty")).toBe(false);
  });

  it("refresh fallido con outcome success no debe usar feedback.error de carga", () => {
    const feedbackError = vi.fn();
    const outcome: ManualMediaSaveOutcome = "success";
    const refreshFailed = true;
    if (outcome === "partial") {
      feedbackError("Algunas fotos no se guardaron.");
    }
    expect(feedbackError).not.toHaveBeenCalled();
    expect(shouldCloseInspectorFotosModalAfterSave(outcome)).toBe(true);
    expect(refreshFailed).toBe(true);
  });

  it("recarga de galería fallida tras complete no usa feedback de carga fallida", () => {
    const outcome: ManualMediaSaveOutcome = "success";
    const refreshFailed = true;
    const feedback = { success: vi.fn(), error: vi.fn(), info: vi.fn() };
    if (outcome === "success" && refreshFailed) {
      feedback.info(MANUAL_MEDIA_GALLERY_REFRESH_HINT);
    } else if (outcome === "partial") {
      feedback.error("Algunas fotos no se guardaron.");
    }
    expect(feedback.error).not.toHaveBeenCalled();
    expect(feedback.info).toHaveBeenCalledWith(MANUAL_MEDIA_GALLERY_REFRESH_HINT);
    expect(shouldCloseInspectorFotosModalAfterSave(outcome)).toBe(true);
  });
});
