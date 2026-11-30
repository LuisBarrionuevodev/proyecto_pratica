import { describe, expect, it } from "vitest";
import {
  inspectorRowOffersPhotoUpload,
  MENSAJE_FOTOS_SIN_RUTA_ITEM,
} from "./actuacionInspectorPhotoAccess";

describe("inspectorRowOffersPhotoUpload", () => {
  it("ofrece el botón en filas de listado sin ancla ni policy", () => {
    expect(inspectorRowOffersPhotoUpload({})).toBe(true);
  });

  it("ofrece el botón cuando hay ítem de ruta y policy true", () => {
    expect(
      inspectorRowOffersPhotoUpload({
        ruta_item_id: 12,
        ui_policy: { puede_gestionar_fotos_propias: true },
      })
    ).toBe(true);
  });

  it("oculta la carga si no hay ítem de ruta", () => {
    expect(inspectorRowOffersPhotoUpload({ ruta_item_id: null })).toBe(false);
    expect(
      inspectorRowOffersPhotoUpload({
        ruta_item_id: null,
        ui_policy: { puede_gestionar_fotos_propias: false },
      })
    ).toBe(false);
  });

  it("oculta la carga si la policy del detalle la niega", () => {
    expect(
      inspectorRowOffersPhotoUpload({
        ruta_item_id: 12,
        ui_policy: { puede_gestionar_fotos_propias: false },
      })
    ).toBe(false);
  });

  it("explica el caso sin ruta", () => {
    expect(MENSAJE_FOTOS_SIN_RUTA_ITEM).toMatch(/ítem de ruta/i);
  });
});
