import { describe, expect, it } from "vitest";
import {
  buildOperativaNotificacionFiltroPayload,
  operativaNotificacionTieneFiltro,
} from "./buildOperativaNotificacionFiltroPayload";
import {
  buildMotivoSeleccionOptions,
  motivoSeleccionEsTodos,
  parseMotivoSeleccion,
} from "./motivoComposicion";

describe("selector único de motivos", () => {
  it("Todos no recorta y no cuenta como filtro operativo", () => {
    expect(motivoSeleccionEsTodos("todos")).toBe(true);
    expect(parseMotivoSeleccion("todos")).toEqual({});
    const payload = buildOperativaNotificacionFiltroPayload({
      desde: null,
      hasta: null,
      numeroNotificacion: "",
      calleQ: "",
      motivoSeleccion: "todos",
    });
    expect(operativaNotificacionTieneFiltro(payload)).toBe(false);
  });

  it("Solo refacciones y un motivo individual son excluyentes", () => {
    expect(parseMotivoSeleccion("solo_refacciones")).toEqual({
      motivoComposicion: "solo_refacciones",
    });
    expect(parseMotivoSeleccion("motivo:8")).toEqual({ motivoId: 8 });
    const options = buildMotivoSeleccionOptions([
      { id: 8, nombre: "Refacciones" },
      { id: 3, nombre: "Desinfeccion" },
    ]);
    expect(options.map((option) => option.label)).toEqual([
      "Todos",
      "Solo refacciones",
      "Sin refacciones",
      "Refacciones",
      "Desinfeccion",
    ]);
    const payload = buildOperativaNotificacionFiltroPayload({
      desde: null,
      hasta: null,
      numeroNotificacion: "",
      calleQ: "san martin",
      motivoSeleccion: "motivo:8",
    });
    expect(payload.motivoSeleccion).toBe("motivo:8");
    expect(operativaNotificacionTieneFiltro(payload)).toBe(true);
  });
});
