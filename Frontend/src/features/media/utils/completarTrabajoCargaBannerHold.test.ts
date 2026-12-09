import { afterEach, describe, expect, it, vi } from "vitest";
import {
  __resetCompletarTrabajoCargaBannerHoldForTests,
  beginCompletarTrabajoCargaBannerHold,
  endCompletarTrabajoCargaBannerHold,
  inspectorFotosPendientesReloadAction,
  isCompletarTrabajoCargaBannerHold,
} from "./completarTrabajoCargaBannerHold";
import { notifyMediaUploadSessionSettled, subscribeInspectorFotosPendientesRefresh } from "./mediaUploadSessionNotify";

vi.mock("../../../Containers/CompletarTrabajos/utils/completarTrabajoPendientesRefresh", () => ({
  notifyCompletarTrabajoPendientesRefresh: vi.fn(),
}));

import { notifyCompletarTrabajoPendientesRefresh } from "../../../Containers/CompletarTrabajos/utils/completarTrabajoPendientesRefresh";

afterEach(() => {
  __resetCompletarTrabajoCargaBannerHoldForTests();
  vi.clearAllMocks();
});

describe("aviso de fotos pendientes durante la carga activa", () => {
  it("no consulta el conteo mientras la carga sigue y sí al terminar", () => {
    expect(inspectorFotosPendientesReloadAction(true, false)).toBe("fetch");
    expect(inspectorFotosPendientesReloadAction(true, true)).toBe("skip");
    expect(inspectorFotosPendientesReloadAction(false, true)).toBe("reset");
  });

  it("congela el refresco del aviso y del listado hasta soltar la carga", () => {
    const banner = vi.fn();
    const unsub = subscribeInspectorFotosPendientesRefresh(banner);
    beginCompletarTrabajoCargaBannerHold();
    expect(isCompletarTrabajoCargaBannerHold()).toBe(true);
    notifyMediaUploadSessionSettled();
    expect(notifyCompletarTrabajoPendientesRefresh).not.toHaveBeenCalled();
    expect(banner).not.toHaveBeenCalled();

    endCompletarTrabajoCargaBannerHold();
    expect(isCompletarTrabajoCargaBannerHold()).toBe(false);
    notifyMediaUploadSessionSettled();
    expect(notifyCompletarTrabajoPendientesRefresh).toHaveBeenCalledTimes(1);
    expect(banner).toHaveBeenCalledTimes(1);
    unsub();
  });

  it("un begin anidado no suelta el congelamiento antes de tiempo", () => {
    beginCompletarTrabajoCargaBannerHold();
    beginCompletarTrabajoCargaBannerHold();
    endCompletarTrabajoCargaBannerHold();
    expect(isCompletarTrabajoCargaBannerHold()).toBe(true);
    endCompletarTrabajoCargaBannerHold();
    expect(isCompletarTrabajoCargaBannerHold()).toBe(false);
  });

  it.each(["fallo", "cancelacion", "cierre", "desmonte", "incierto", "exito"])(
    "tras %s el conteo vuelve a poder actualizarse",
    () => {
      beginCompletarTrabajoCargaBannerHold();
      expect(inspectorFotosPendientesReloadAction(true, isCompletarTrabajoCargaBannerHold())).toBe(
        "skip"
      );
      endCompletarTrabajoCargaBannerHold();
      expect(isCompletarTrabajoCargaBannerHold()).toBe(false);
      expect(inspectorFotosPendientesReloadAction(true, isCompletarTrabajoCargaBannerHold())).toBe(
        "fetch"
      );
    }
  );
});
