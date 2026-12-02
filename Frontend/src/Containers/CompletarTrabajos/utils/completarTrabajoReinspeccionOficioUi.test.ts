import { describe, expect, it } from "vitest";

import {
  CONTRAPRODUCCION_NO_PAGO_DECOMISO,
  CONTRAPRODUCCION_NO_SE_RATIFICO,
  RESULTADO_NO_LEVANTAMIENTO_CLAUSURA,
  RESULTADO_NO_TRAMITES_RETIRO,
  UI_CONTRAPRODUCENCIA,
  filtrarContraproducenciaOficioPorTipoActuacion,
  labelTipoActuacionReinspeccionOficio,
  oficioResultadoPrincipalOpts,
  tipoActuacionReinspeccionOficioOpts,
} from "./completarTrabajoReinspeccionOficioUi";

describe("completarTrabajoReinspeccionOficioUi", () => {
  it("expone labels humanos para tipos de actuación por oficio", () => {
    expect(labelTipoActuacionReinspeccionOficio("RATIFICACION DE CLAUSURA")).toBe(
      "Ratificación de clausura"
    );
    expect(labelTipoActuacionReinspeccionOficio("RATIFICACION DE DECOMISO")).toBe(
      "Ratificación de decomiso"
    );
    expect(labelTipoActuacionReinspeccionOficio("VERIFICAR E INFORMAR")).toBe("Verificar e informar");
    const opts = tipoActuacionReinspeccionOficioOpts();
    expect(opts.some((o) => o.label.includes("RATIFICACION"))).toBe(false);
    expect(opts.some((o) => o.label === "Ratificación de clausura")).toBe(true);
  });

  it("arma select de clausura y decomiso", () => {
    const clausura = oficioResultadoPrincipalOpts("RATIFICACION DE CLAUSURA");
    expect(clausura.map((o) => o.value)).toContain(RESULTADO_NO_LEVANTAMIENTO_CLAUSURA);
    expect(clausura.map((o) => o.value)).not.toContain(RESULTADO_NO_TRAMITES_RETIRO);
    expect(clausura.map((o) => o.value)).toContain(UI_CONTRAPRODUCENCIA);
    expect(clausura.find((o) => o.value === UI_CONTRAPRODUCENCIA)?.label).toBe(
      "No se pudo realizar la reinspección"
    );

    const decomiso = oficioResultadoPrincipalOpts("RATIFICACION DE DECOMISO");
    expect(decomiso.map((o) => o.value)).toContain(RESULTADO_NO_TRAMITES_RETIRO);
    expect(decomiso.map((o) => o.value)).not.toContain(RESULTADO_NO_LEVANTAMIENTO_CLAUSURA);
    expect(decomiso.find((o) => o.value === UI_CONTRAPRODUCENCIA)?.label).toBe(
      "No se pudo realizar la reinspección"
    );
  });

  it("oculta contras de oficio en altas nuevas", () => {
    const base = ["LOCAL CERRADO", CONTRAPRODUCCION_NO_SE_RATIFICO, CONTRAPRODUCCION_NO_PAGO_DECOMISO];
    const clausura = filtrarContraproducenciaOficioPorTipoActuacion(base, "RATIFICACION DE CLAUSURA");
    expect(clausura).toContain("LOCAL CERRADO");
    expect(clausura).not.toContain(CONTRAPRODUCCION_NO_SE_RATIFICO);
    expect(clausura).not.toContain(CONTRAPRODUCCION_NO_PAGO_DECOMISO);

    const decomiso = filtrarContraproducenciaOficioPorTipoActuacion(base, "RATIFICACION DE DECOMISO");
    expect(decomiso).toContain("LOCAL CERRADO");
    expect(decomiso).not.toContain(CONTRAPRODUCCION_NO_PAGO_DECOMISO);
    expect(decomiso).not.toContain(CONTRAPRODUCCION_NO_SE_RATIFICO);
  });
});
