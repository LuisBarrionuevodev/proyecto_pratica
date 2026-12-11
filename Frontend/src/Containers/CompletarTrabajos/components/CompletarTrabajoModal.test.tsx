/** @jsxImportSource react */
import { createTheme, ThemeProvider } from "@mui/material/styles";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import type { ICompletarTrabajoPendienteRow } from "../../../api/completarTrabajoApi";
import { CompletarTrabajoModal } from "./CompletarTrabajoModal";

vi.mock("../../../features/media/components/MediaUploadProgress", () => ({
  MediaUploadProgress: () => null,
}));

vi.mock("../../../components/feedback", () => ({
  useAppFeedback: () => ({
    warning: vi.fn(),
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  }),
}));

vi.mock("../../../api/completarTrabajoApi", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../../../api/completarTrabajoApi")>();
  return {
    ...mod,
    getCompletarTrabajoDetalle: vi.fn().mockRejectedValue(new Error("offline")),
  };
});

const theme = createTheme();

function render(ui: React.ReactElement) {
  return renderToStaticMarkup(<ThemeProvider theme={theme}>{ui}</ThemeProvider>);
}

function buildRow(
  overrides: Partial<ICompletarTrabajoPendienteRow> = {}
): ICompletarTrabajoPendienteRow {
  return {
    id: 9,
    ruta_item_id: 9,
    actuacion_id: 42,
    ruta_trabajo_id: 1,
    ruta_grupo_id: 1,
    iniciador_ruta_id: 1,
    grupo_nombre: "Grupo Norte",
    tipo_iniciador: "RELEVAMIENTO",
    fecha_actuacion: "2026-05-10",
    orden_trabajo_numero: "123456",
    iniciador_estado: "EN_PROCESO",
    domicilio_texto: "San Martín 450",
    estado_operativo: "PENDIENTE",
    observaciones_ejecucion: null,
    calle: "San Martín",
    numero: "450",
    rubro_nombre: "Carnicería",
    doc_nro: "1234567",
    contrib_apellido: "Pérez",
    contrib_nombre: "Juan",
    razon_social: null,
    nombre_local: null,
    tipo_actuacion: null,
    contraproducencia: null,
    inspectores: ["García", "López"],
    inspector1: "García",
    inspector2: "López",
    inspector3: null,
    ...overrides,
  };
}

const catalogs = {
  motivos: ["Falta de habilitación"],
  motivosComprobacion: ["Incumplimiento"],
  contraproducencias: ["No", "Sí"],
  inspectores: ["García", "López"],
  rubros: ["Carnicería"],
};

describe("CompletarTrabajoModal", () => {
  it("usa shell CRUD glass como Actuaciones", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow()}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Completar trabajo");
    expect(html).toContain("Guardar trabajo");
    expect(html).not.toContain("Cancelar");
  });

  it("no muestra Alert error inline duplicado para validación", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow()}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).not.toContain("MuiAlert-standardError");
  });

  it("header incluye referencia OT con texto semántico", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({ orden_trabajo_numero: "998877" })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("OT 998877");
    expect(html).not.toMatch(/reference[^>]*color:\s*#fff/i);
  });

  it("header muestra chip Completar trabajo sin chip Edición", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({ tipo_iniciador: "REINSPECCION_OFICIO", fecha_actuacion: "2026-06-28" })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Completar trabajo");
    expect(html).not.toContain("Edición");
    expect(html.match(/Completar trabajo/g)?.length).toBe(1);
  });

  it("header usa tipo de iniciador como título y fecha como subtítulo", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({ tipo_iniciador: "REINSPECCION_OFICIO", fecha_actuacion: "2026-06-28" })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Reinspección por oficio");
    expect(html).toContain("Fecha: 2026-06-28");
    expect(html).not.toContain("Cierre operativo");
    expect(html).not.toContain("Tipo de iniciador:");
  });

  it("ratificación promovida muestra título humanizado de ratificación", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "RATIFICACION_CLAUSURA_OFICIO",
          tipo_actuacion: "RATIFICACION DE CLAUSURA",
          fecha_actuacion: "2026-07-01",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Ratificación de clausura");
    expect(html).not.toContain("Reinspección por oficio");
  });

  it("verificar e informar promovido muestra pregunta de nueva inspección", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "VERIFICAR_INFORMAR_OFICIO",
          tipo_actuacion: "VERIFICAR E INFORMAR",
          fecha_actuacion: "2026-07-02",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Verificar e informar");
    expect(html).toContain("¿Realizó nueva inspección?");
    expect(html).not.toContain("¿Dio cumplimiento?");
    expect(html).not.toContain("N° acta de inspección");
  });

  it("ratificación promovida no muestra nueva inspección", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "RATIFICACION_DECOMISO_OFICIO",
          tipo_actuacion: "RATIFICACION DE DECOMISO",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("¿Dio cumplimiento?");
    expect(html).not.toContain("¿Realizó nueva inspección?");
  });

  it("reinspección por notificación muestra notificación origen readonly", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_NOTIFICACION",
          tipo_actuacion: "REINSPECCION",
          notificacion_origen_texto: "000123/2026",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Notificación origen (solo lectura)");
    expect(html).toContain("Notif. 000123/2026");
    expect(html).toContain("La actuación proviene de una reinspección y el domicilio no puede modificarse.");
    expect(html).not.toContain("N° acta de notificación");
  });

  it("reinspección por notificación sin origen muestra guión", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_NOTIFICACION",
          tipo_actuacion: "REINSPECCION",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Notificación origen (solo lectura)");
    expect(html).toContain("—");
  });

  it("REINSPECCION_OFICIO sin subtipo muestra selector y oculta inspección normal", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_OFICIO",
          tipo_actuacion: "REINSPECCION",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Cierre por oficio");
    expect(html).toContain("Tipo de actuación");
    expect(html).not.toContain("N° acta de inspección");
    expect(html).not.toContain("N° acta de notificación");
    expect(html).not.toContain("Contraproducencia");
  });

  it("REINSPECCION_OFICIO con ratificación clausura muestra cumplimiento sin inspección normal", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_OFICIO",
          tipo_actuacion: "RATIFICACION DE CLAUSURA",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("¿Dio cumplimiento?");
    expect(html).not.toContain("N° acta de inspección");
    expect(html).not.toContain("N° acta de notificación");
  });

  it("REINSPECCION_OFICIO con ratificación decomiso muestra cumplimiento sin inspección normal", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_OFICIO",
          tipo_actuacion: "RATIFICACION DE DECOMISO",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("¿Dio cumplimiento?");
    expect(html).not.toContain("N° acta de inspección");
  });

  it("con contraproducencia persistida sigue mostrando el catálogo de contras", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "RATIFICACION_CLAUSURA_OFICIO",
          tipo_actuacion: "RATIFICACION DE CLAUSURA",
          contraproducencia: "LOCAL CERRADO",
        })}
        catalogs={{ ...catalogs, contraproducencias: ["LOCAL CERRADO", "INCLEMENCIA DEL TIEMPO"] }}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Contraproducencia");
  });

  it("REINSPECCION_OFICIO verificar e informar sin nueva inspección no muestra actas normales", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_OFICIO",
          tipo_actuacion: "VERIFICAR E INFORMAR",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("¿Realizó nueva inspección?");
    expect(html).not.toContain("N° acta de inspección");
    expect(html).not.toContain("N° acta de notificación");
  });

  it("MEDIA.2D: ratificación con cumplimiento muestra tres galerías (CUMPLE y NO_CUMPLE)", () => {
    for (const resultado of ["CUMPLE", "NO_CUMPLE"] as const) {
      for (const tipo of [
        { ini: "RATIFICACION_CLAUSURA_OFICIO", act: "RATIFICACION DE CLAUSURA" },
        { ini: "RATIFICACION_DECOMISO_OFICIO", act: "RATIFICACION DE DECOMISO" },
      ]) {
        const html = render(
          <CompletarTrabajoModal
            open
            disablePortal
            row={buildRow({
              tipo_iniciador: tipo.ini,
              tipo_actuacion: tipo.act,
              resultado_cumplimiento_oficio: resultado,
            })}
            catalogs={catalogs}
            catalogsReady
            onClose={() => undefined}
            onSuccess={() => undefined}
          />
        );
        expect(html).toContain("Fotos de las actas");
        expect(html).toContain("Fotos de la documentación del local");
        expect(html).toContain("Fotos de la inspección");
        expect((html.match(/Seleccionar archivos/g) ?? []).length).toBe(3);
      }
    }
  });

  it("MEDIA.2D: no alerta ni botón superior duplicados de reintento global", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const src = readFileSync(join(here, "CompletarTrabajoModal.tsx"), "utf8");
    expect(src).not.toContain("showGlobalMediaRetry");
    expect(src).not.toContain("REINTENTAR FOTOS PENDIENTES");
    expect(src).not.toMatch(
      /soloEvidenciasUi[\s\S]{0,400}Alert[\s\S]{0,200}Trabajo guardado/i
    );
  });

  it("opción S: no cierra el pendiente compartido por sync de READY", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const src = readFileSync(join(here, "CompletarTrabajoModal.tsx"), "utf8");
    expect(src).toContain("confirmarCierreAutomaticoTrasSeleccion");
    expect(src).toContain("visitaTuvoSeleccionRef");
    expect(src).toContain("getLatestQueueItems");
    expect(src).toContain("de esta selección");
    expect(src).toContain("postCerrarEvidenciasConfirmadas");
    expect(src).toContain("notifyMediaUploadSessionSettled");
    expect(src).toContain("presentarCargaCompletarTrabajo");
    expect(src).toContain("Confirmando…");
    expect(src).toContain("ocultarModoPendiente");
    expect(src).toContain("descartarCargaVisual");
    expect(src).toContain("puedeAnunciarExitoCargaFotos");
    expect(src).toContain("textoBurbujaFotosPendientesModal");
    expect(src).toContain("textoDialogoCierreExplicitoFotos");
    expect(src).toContain("completarFotosPendientesBurbujaSx");
    expect(src).toContain("stackActionsOnXs");
    expect(src).toContain("confirmDialogBodyTextSx");
    expect(src).not.toContain('color: "rgba(255,255,255,0.85)"');
    expect(src).not.toMatch(
      /Las miniaturas son fotos ya guardadas[\s\S]{0,400}COMPLETAR_TRABAJO_CIERRE_RECHAZADO_PENDING_MESSAGE/
    );
    expect(src).toContain("COMPLETAR_TRABAJO_CIERRE_STALE_MESSAGE");
    expect(src).toContain("COMPLETAR_TRABAJO_CIERRE_YA_CERRADO_MESSAGE");
    expect(src).toContain("cierreExplicitoGenRef");
    expect(src).toContain("confirmarCierreExplicitoPeseACargaIncompleta");
    expect(src).toContain("Seguir revisando");
    expect(src).toContain("Cerrar pendiente");
  });

  it("MEDIA-PENDIENTES.1: Finalizar por ahora notifica banner y no promete segundo plano", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const src = readFileSync(join(here, "CompletarTrabajoModal.tsx"), "utf8");
    expect(src).toContain("notifyMediaUploadSessionSettled");
    expect(src).toContain("Mis actuaciones → Cargar más fotos");
    expect(src).toContain("dejará de aparecer como pendiente de fotos");
    expect(src).toContain("readyGalleryStatus");
    expect(src).toContain("Cargando fotos ya guardadas");
  });

  it("MEDIA.1B: tres galerías de carga sin selector de tipo", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow()}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Fotos de las actas");
    expect(html).toContain("Fotos de la documentación del local");
    expect(html).toContain("Fotos de la inspección");
    expect(html).toContain("comprobación, decomiso");
    expect(html).toContain("irregularidades");
    expect(html).not.toContain("Tipo de documento");
    expect((html.match(/Seleccionar archivos/g) ?? []).length).toBe(3);
  });

  it("MEDIA.2E.1A: cierre con subida activa usa confirmación y pauseActiveUpload", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const src = readFileSync(join(here, "CompletarTrabajoModal.tsx"), "utf8");
    expect(src).toContain("shouldConfirmPauseMediaUploadOnClose");
    expect(src).toContain("uploadExitConfirmOpen");
    expect(src).toContain("Continuar subiendo");
    expect(src).toContain("Salir y pausar subida");
    expect(src).toContain("La subida no continúa en segundo plano");
    expect(src).toContain("mediaQueues.pauseActiveUpload");
    expect(src).not.toContain("Podés seguir la subida en segundo plano");
    expect(src).toMatch(/onClose=\{handleDialogClose\}/);
    expect(src).toMatch(/onCloseButtonClick=\{handleClose\}/);
    expect(src).not.toMatch(/handleClose[\s\S]{0,80}if\s*\(\s*saving\s*\)\s*return/);
  });

  it("reinspección por notificación usa el selector segmentado azul de condiciones", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const src = readFileSync(join(here, "CompletarTrabajoModal.tsx"), "utf8");
    expect(src).toContain("InspeccionActaSegmentedRow");
    expect(src).toContain("¿Se subsanaron las faltas por las cuales se labró la notificación?");
    expect(src).toContain("faltas_notificacion_subsanadas");
  });

  it("reinspección por notificación mantiene flujo sin regresión de oficio", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow({
          tipo_iniciador: "REINSPECCION_NOTIFICACION",
          tipo_actuacion: "REINSPECCION",
          notificacion_origen_texto: "000123/2026",
        })}
        catalogs={catalogs}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Notificación origen (solo lectura)");
    expect(html).not.toContain("Cierre por oficio");
    expect(html).not.toContain("Tipo de actuación");
  });

  it("Actas labradas: atención visible y deshabilitada sin acta válida", () => {
    const html = render(
      <CompletarTrabajoModal
        open
        disablePortal
        row={buildRow()}
        catalogs={{
          ...catalogs,
          itemsActaInspeccion: [
            { id: 1, codigo: "TIENE_BANO", nombre: "Baño", orden: 1, tipo_respuesta: "ESTADO" },
            { id: 2, codigo: "TIENE_SALON", nombre: "Salón", orden: 2, tipo_respuesta: "ESTADO" },
          ],
        }}
        catalogsReady
        onClose={() => undefined}
        onSuccess={() => undefined}
      />
    );
    expect(html).toContain("Actas labradas");
    expect(html).toContain("N° acta de inspección");
    expect(html).toContain("Carácter de quien atendió");
    expect(html).toContain("contrato de retiro de residuos sólidos urbanos");
    expect(html).toContain("Condiciones verificadas");
    expect(html).toContain("FAMILIAR / BIEN");
    expect(html).toContain("Salón");
    expect(html).toContain("Mui-disabled");
    expect(html).not.toContain("Atención en el establecimiento");
    const iActa = html.indexOf("N° acta de inspección");
    const iCaracter = html.indexOf("Carácter de quien atendió");
    const iContrato = html.indexOf("contrato de retiro de residuos sólidos urbanos");
    const iCond = html.indexOf("Condiciones verificadas");
    expect(iActa).toBeGreaterThan(-1);
    expect(iCaracter).toBeGreaterThan(iActa);
    expect(iContrato).toBeGreaterThan(iCaracter);
    expect(iCond).toBeGreaterThan(iContrato);
  });

  it("Actas labradas conserva el orden de atención en el fuente", () => {
    const here = dirname(fileURLToPath(import.meta.url));
    const src = readFileSync(join(here, "CompletarTrabajoModal.tsx"), "utf8");
    const iActa = src.indexOf('label="N° acta de inspección"');
    const iAtencion = src.indexOf("<InspeccionAtencionEstablecimientoFields");
    const iChecklist = src.indexOf("<InspeccionChecklistFields");
    expect(iActa).toBeGreaterThan(-1);
    expect(iAtencion).toBeGreaterThan(iActa);
    expect(iChecklist).toBeGreaterThan(iAtencion);
    expect(src).not.toContain('title="Atención en el establecimiento"');
  });
});
