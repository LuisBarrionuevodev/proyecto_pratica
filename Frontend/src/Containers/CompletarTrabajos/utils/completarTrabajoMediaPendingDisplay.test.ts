import { describe, expect, it } from "vitest";
import type { ICompletarTrabajoPendienteRow } from "../../../api/completarTrabajoApi";
import {
  completarTrabajoAccionListaLabel,
  lineasEvidenciasPendientes,
  rowTieneEvidenciasPendientes,
} from "./completarTrabajoMediaPendingDisplay";

const baseRow = { ruta_item_id: 1 } as ICompletarTrabajoPendienteRow;

describe("completarTrabajoMediaPendingDisplay", () => {
  it("detecta trabajo guardado con evidencias pendientes", () => {
    const row = {
      ...baseRow,
      trabajo_guardado_evidencias_pendientes: true,
      media_resumen: {
        foto_acta: { ready: 3, pending: 2, max: 10, pendientes: 7 },
        tiene_evidencias_pendientes: true,
      },
    } as ICompletarTrabajoPendienteRow;
    expect(rowTieneEvidenciasPendientes(row)).toBe(true);
    const lines = lineasEvidenciasPendientes(row.media_resumen ?? null);
    expect(lines[0]).toContain("Actas: 3 / 10");
    expect(completarTrabajoAccionListaLabel(row)).toBe("Subir fotos");
  });

  it("lista Completar usa Completar si el trabajo no está en solo fotos", () => {
    expect(completarTrabajoAccionListaLabel(baseRow)).toBe("Completar");
  });
});
