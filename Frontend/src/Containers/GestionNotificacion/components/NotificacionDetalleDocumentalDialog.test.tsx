/** @jsxImportSource react */
import { createTheme, ThemeProvider } from "@mui/material/styles";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";

import type { IActuacionesPendientesItem } from "../../../api/actuacionesPendientesApi";
import type { ICierreAdministrativo } from "../../../api/actuacionesPendientesApi";
import {
  CierreAdministrativoAcciones,
  CierreAdministrativoCuerpo,
  CIERRE_ELIMINAR_CONFIRMACION,
  CIERRE_LIBERAR_EXPEDIENTE_CONFIRMACION,
} from "../components/CierreAdministrativoHistorial";
import {
  MSG_CIERRE_BLOQUEA_GESTION,
  NotificacionDetalleDocumentalDialog,
  NotificacionProrrogaExpedientesCard,
  PlazosNotificacionResumenFilas,
} from "../components/NotificacionDetalleDocumentalDialog";

vi.mock("../../../components/feedback", () => ({
  useAppFeedback: () => ({
    warning: vi.fn(),
    success: vi.fn(),
    error: vi.fn(),
    info: vi.fn(),
  }),
}));

vi.mock("../../../api/actuacionesPendientesApi", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../../../api/actuacionesPendientesApi")>();
  return {
    ...mod,
    fetchNotificacionProrrogaExpedientes: vi.fn().mockResolvedValue({ items: [] }),
  };
});

const theme = createTheme();

function render(ui: React.ReactElement) {
  return renderToStaticMarkup(<ThemeProvider theme={theme}>{ui}</ThemeProvider>);
}

const detalleMock = {
  actuacion_id: 1,
  notificacion_id: 10,
  plazos_otorgados: 2,
  plazo_notificacion: {
    plazo_legal_dias: 5,
    prorroga_total_dias: 15,
    fecha_notificacion: "2026-06-01",
    fecha_vencimiento: "2026-07-20",
  },
  items: [
    {
      id: 1,
      numero_expediente: "969717",
      anio: "2026",
      fecha_expediente: "2026-06-04",
      created_at: null,
      tipo_expediente: "PRORROGA_NOTIFICACION",
      plazo_otorgado: 10,
    },
  ],
  edicion: {
    puede_editar_expediente_prorroga: true,
    motivos_bloqueo_expediente: [],
  },
};

const baseRow = {
  id: 1,
  acta_notificacion_num: "000000",
  fecha_actuacion: "2026-06-01",
  dias_restantes: 15,
  source_type: "NOTIFICACION",
  calle: "San Martín",
  numero: "100",
} as IActuacionesPendientesItem;

const dialogProps = {
  open: true,
  disablePortal: true,
  expNumero: "",
  onExpNumeroChange: () => undefined,
  expFecha: "",
  onExpFechaChange: () => undefined,
  prorrogaDias: "0",
  onProrrogaDiasChange: () => undefined,
  fieldErrors: {},
  modalApiError: null,
  saving: false,
  onGuardar: async () => ({ ok: true, volvioEnPlazo: false }),
  onClose: () => undefined,
};

describe("NotificacionDetalleDocumentalDialog", () => {
  it("header limpio: chip, título y solo número de acta en subtítulo", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog
        {...dialogProps}
        row={baseRow}
        variant="documental"
        esReinspeccionNotificacion
      />
    );
    expect(html).toContain("Notificación");
    expect(html).toContain("Notificación detalle");
    expect(html).toContain("Número de acta de notificación N.º 000000");
    expect(html).not.toContain("Estado:");
    expect(html).not.toContain("Fecha: 2026-06-01");
    expect(html).not.toContain("15 días restantes");
  });

  it("modo prórroga operativo usa mismo header limpio", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog
        {...dialogProps}
        row={baseRow}
        variant="soloExpediente"
        esReinspeccionNotificacion
      />
    );
    expect(html).toContain("Notificación detalle");
    expect(html).toContain("Número de acta de notificación N.º 000000");
    expect(html).not.toContain("Fecha de actuación");
    expect(html).toContain("Gestionar notificación");
    expect(html).toContain("Tipo de gestión");
    expect(html).toContain("Prórroga");
    expect(html).toContain('value="PRORROGA"');
    expect(html).not.toContain("Cierre documental");
  });

  it("deshabilita otra solicitud mientras hay una vigente", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog
        {...dialogProps}
        row={baseRow}
        variant="soloExpediente"
        solicitudVigenteInicial
      />
    );
    expect(html).toContain(
      "Ya hay una solicitud de inspección vigente para esta notificación. Anulala para registrar otra. El expediente anterior se conserva."
    );
    expect(html).toContain("Mui-disabled");
    expect(html).toContain('disabled=""');
    expect(html).toContain("Guardar expediente");
  });

  it("con solicitud vigente, Cerrar trámite no muestra el aviso ni bloquea el cierre", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog
        {...dialogProps}
        row={baseRow}
        variant="soloExpediente"
        solicitudVigenteInicial
        tipoGestion="CIERRE_ADMINISTRATIVO"
      />
    );
    expect(html).not.toContain("Ya hay una solicitud de inspección vigente");
    expect(html).not.toContain("No se puede cargar otra prórroga");
    expect(html).toContain("Cerrar trámite");
    expect(html).toContain("Presenta la documentación");
    expect(html).toContain("Opcional para todos los motivos.");
    expect(html).not.toContain("Guardar expediente");
  });

  it("historial relata las cuatro etapas con fecha de origen", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog {...dialogProps} row={baseRow} variant="documental" />
    );
    expect(html).toContain("Inspección de origen");
    expect(html).toContain("Fecha de actuación");
    expect(html).toContain("2026-06-01");
    expect(html).toContain("Motivos de notificación");
    expect(html).toContain("Plazos y prórrogas");
    expect(html).toContain("Reinspección y cierre");
    expect(html.indexOf("Inspección de origen")).toBeLessThan(html.indexOf("Motivos de notificación"));
    expect(html.indexOf("Motivos de notificación")).toBeLessThan(html.indexOf("Plazos y prórrogas"));
    expect(html.indexOf("Plazos y prórrogas")).toBeLessThan(html.indexOf("Reinspección y cierre"));
    expect(html).not.toContain("La visita");
    expect(html).not.toContain("Cierre de la notificación");
    expect(html).not.toContain("segunda inspección");
  });

  it("Reinspección y cierre no duplica faltas no subsanadas y muestra motivo", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog
        {...dialogProps}
        row={{
          ...baseRow,
          seguimiento_notificacion: {
            estado: "FALTAS_NO_SUBSANADAS",
            actuacion_id: 8,
            fecha_reinspeccion: "2026-04-10",
            orden_trabajo_numero: "OT99",
            acta_inspeccion_num: "654321",
            acta_comprobacion_num: "REIN02",
            comprobacion_motivo: "Higiene del local",
            inspectores_texto: "Pérez",
            faltas_subsanadas: false,
          },
        }}
        variant="documental"
      />
    );
    expect(html).toContain("Reinspección y cierre");
    expect(html).toContain("Faltas no subsanadas");
    expect(html).toContain("Motivos de comprobación");
    expect(html).toContain("Higiene del local");
    expect(html).toContain("Acta de inspección N.º");
    expect(html).toContain("OT99");
    expect(html).not.toContain("Resultado de las faltas");
  });

  it("histórico incompleto muestra resultado no informado", () => {
    const html = render(
      <NotificacionDetalleDocumentalDialog
        {...dialogProps}
        row={{
          ...baseRow,
          seguimiento_notificacion: {
            estado: "REINSPECCION_REALIZADA_SIN_RESULTADO",
            actuacion_id: 8,
            fecha_reinspeccion: "2026-04-10",
            acta_comprobacion_num: "REIN03",
            inspectores_texto: "Pérez",
            faltas_subsanadas: null,
          },
        }}
        variant="documental"
      />
    );
    expect(html).toContain("Reinspección realizada · resultado no informado");
    expect(html).toContain("No informado");
    expect(html).toContain("Motivos de comprobación");
    expect(html).not.toContain("Faltas subsanadas");
  });
});

describe("PlazosNotificacionResumenFilas", () => {
  it("muestra plazos sin expediente en actas ni contador de expedientes", () => {
    const html = render(
      <PlazosNotificacionResumenFilas detalle={detalleMock} diasRestantes="15 días" />
    );
    expect(html).toContain("Fecha de notificación");
    expect(html).toContain("2026-06-01");
    expect(html).toContain("Vencimiento");
    expect(html).toContain("2026-07-20");
    expect(html).toContain("Días restantes");
    expect(html).toContain("Plazo legal (días hábiles)");
    expect(html).toContain("Prórroga total (días)");
    expect(html).not.toContain("Expediente en actas");
    expect(html).not.toContain("Plazos otorgados");
  });
});

describe("NotificacionProrrogaExpedientesCard", () => {
  it("lista expedientes abajo sin fila resumen de cantidad", () => {
    const html = render(
      <NotificacionProrrogaExpedientesCard
        loading={false}
        error={null}
        detalle={detalleMock}
        actuacionId={1}
        diasRestantes="15 días"
      />
    );
    expect(html).toContain("Expedientes");
    expect(html).toContain("Prórroga");
    expect(html).toContain("969717");
    expect(html).toContain("Plazo otorgado");
    expect(html).not.toContain("Expediente en actas");
  });

  it("muestra la solicitud en ruta y no ofrece editarla ni anularla", () => {
    const html = render(
      <NotificacionProrrogaExpedientesCard
        loading={false}
        error={null}
        detalle={{
          ...detalleMock,
          items: [
            {
              id: 9,
              numero_expediente: "111111",
              anio: "2026",
              fecha_expediente: "2026-06-04",
              created_at: null,
              tipo_expediente: "SOLICITUD_INSPECCION",
              plazo_otorgado: null,
              puede_editar: false,
              puede_eliminar: false,
              motivo_bloqueo:
                "La solicitud sigue visible, pero no se puede editar ni anular mientras la notificación está en una ruta.",
            },
          ],
        }}
        actuacionId={1}
        diasRestantes="15 días"
      />
    );
    expect(html).toContain("111111");
    expect(html).toContain("Solicita inspección");
    expect(html).toContain("no se puede editar ni anular");
    expect(html).not.toContain(">Editar<");
    expect(html).not.toContain(">Anular<");
  });

  it("con cierre vigente muestra prórroga y solicitud sin botones", () => {
    const html = render(
      <NotificacionProrrogaExpedientesCard
        loading={false}
        error={null}
        detalle={{
          ...detalleMock,
          plazo_notificacion: {
            ...detalleMock.plazo_notificacion,
            cierre_administrativo_vigente: true,
            prorrogas_suspendidas: true,
          },
          edicion: {
            puede_editar_expediente_prorroga: false,
            puede_eliminar_expediente_prorroga: false,
            motivos_bloqueo_expediente: [MSG_CIERRE_BLOQUEA_GESTION],
          },
          items: [
            {
              ...detalleMock.items[0],
              puede_editar: false,
              puede_eliminar: false,
              motivo_bloqueo: MSG_CIERRE_BLOQUEA_GESTION,
            },
            {
              id: 9,
              numero_expediente: "111111",
              anio: "2026",
              fecha_expediente: "2026-06-04",
              created_at: null,
              tipo_expediente: "SOLICITUD_INSPECCION",
              plazo_otorgado: null,
              puede_editar: false,
              puede_eliminar: false,
              motivo_bloqueo: MSG_CIERRE_BLOQUEA_GESTION,
            },
          ],
        }}
        actuacionId={1}
        diasRestantes="15 días"
      />
    );
    expect(html).toContain("969717");
    expect(html).toContain("111111");
    expect(html).toContain("Prórroga");
    expect(html).toContain("Solicita inspección");
    expect(html).toContain(MSG_CIERRE_BLOQUEA_GESTION);
    expect(html).not.toContain("Las prórrogas están suspendidas");
    expect(html).not.toContain(">Editar<");
    expect(html).not.toContain(">Eliminar<");
    expect(html).not.toContain(">Anular<");
  });

  it("bloquea prórroga y solicitud aunque el flag de plazo no venga", () => {
    const html = render(
      <NotificacionProrrogaExpedientesCard
        loading={false}
        error={null}
        detalle={{
          ...detalleMock,
          plazo_notificacion: {
            ...detalleMock.plazo_notificacion,
            prorrogas_suspendidas: true,
          },
          edicion: {
            puede_editar_expediente_prorroga: true,
            puede_eliminar_expediente_prorroga: true,
            motivos_bloqueo_expediente: [],
          },
          items: [
            {
              ...detalleMock.items[0],
              puede_editar: true,
              puede_eliminar: true,
              motivo_bloqueo: MSG_CIERRE_BLOQUEA_GESTION,
            },
            {
              id: 9,
              numero_expediente: "111111",
              anio: "2026",
              fecha_expediente: "2026-06-04",
              created_at: null,
              tipo_expediente: "SOLICITUD_INSPECCION",
              plazo_otorgado: null,
              puede_editar: true,
              puede_eliminar: true,
              motivo_bloqueo: MSG_CIERRE_BLOQUEA_GESTION,
            },
          ],
        }}
        actuacionId={1}
        diasRestantes="15 días"
      />
    );
    expect(html).toContain("969717");
    expect(html).toContain("111111");
    expect(html).toContain(MSG_CIERRE_BLOQUEA_GESTION);
    expect(html).not.toContain(">Editar<");
    expect(html).not.toContain(">Eliminar<");
    expect(html).not.toContain(">Anular<");
  });

  it("al anular el cierre, la solicitud vigente vuelve a bloquear solo las prórrogas", () => {
    const html = render(
      <NotificacionProrrogaExpedientesCard
        loading={false}
        error={null}
        detalle={{
          ...detalleMock,
          plazo_notificacion: {
            ...detalleMock.plazo_notificacion,
            cierre_administrativo_vigente: false,
            prorrogas_suspendidas: true,
          },
          edicion: {
            puede_editar_expediente_prorroga: false,
            motivos_bloqueo_expediente: [
              "Las prórrogas están suspendidas mientras la solicitud de inspección esté vigente. Siguen visibles, pero no se pueden editar ni eliminar.",
            ],
          },
          items: [
            {
              ...detalleMock.items[0],
              puede_editar: false,
              puede_eliminar: false,
            },
            {
              id: 9,
              numero_expediente: "111111",
              anio: "2026",
              fecha_expediente: "2026-06-04",
              created_at: null,
              tipo_expediente: "SOLICITUD_INSPECCION",
              plazo_otorgado: null,
              puede_editar: true,
              puede_eliminar: true,
            },
          ],
        }}
        actuacionId={1}
        diasRestantes="15 días"
      />
    );
    expect(html).toContain("969717");
    expect(html).toContain("111111");
    expect(html).toContain("Las prórrogas están suspendidas");
    expect(html).not.toContain(MSG_CIERRE_BLOQUEA_GESTION);
    expect(html).toContain(">Editar<");
    expect(html).toContain(">Anular<");
    expect(html).not.toContain(">Eliminar<");
  });
});

const cierreMock: ICierreAdministrativo = {
  id: 1,
  notificacion_id: 10,
  motivo: "DOCUMENTACION_PRESENTADA",
  motivo_etiqueta: "Presenta la documentación",
  vigente: true,
  documentacion_presentada: true,
  created_at: "2026-06-07T12:00:00",
  created_by_user_id: 4,
  created_by_username: "qa.local",
  anulado_at: null,
  anulado_by_user_id: null,
  anulado_by_username: null,
  expediente_id: 88,
  numero_expediente: "445566",
  fecha_expediente: "2026-06-02",
  anio_expediente: "2026",
  puede_editar: true,
  puede_anular: true,
  puede_desvincular_expediente: true,
};

const cierreCuerpoProps = {
  cierre: cierreMock,
  motivo: "DOCUMENTACION_PRESENTADA" as const,
  numero: "445566",
  fecha: "2026-06-02",
  saving: false,
  onMotivoChange: () => undefined,
  onNumeroChange: () => undefined,
  onFechaChange: () => undefined,
  onEditar: () => undefined,
  onEliminar: () => undefined,
  onGuardar: () => undefined,
  onCancelar: () => undefined,
};

describe("CierreAdministrativoAcciones", () => {
  it("usa Editar y Eliminar, y la confirmación conserva el antecedente", () => {
    const html = render(
      <CierreAdministrativoAcciones
        puedeEditar
        puedeEliminar
        onEditar={() => undefined}
        onEliminar={() => undefined}
      />
    );
    expect(html).toContain(">Editar<");
    expect(html).toContain(">Eliminar<");
    expect(html).not.toContain("Editar cierre");
    expect(html).not.toContain("Desvincular expediente");
    expect(html).not.toContain("Anular cierre");
    expect(CIERRE_ELIMINAR_CONFIRMACION).toContain("conserva el antecedente");
    expect(CIERRE_ELIMINAR_CONFIRMACION).toContain("según su plazo");
    expect(CIERRE_ELIMINAR_CONFIRMACION).toContain("solicitud de inspección vigente");
    expect(CIERRE_LIBERAR_EXPEDIENTE_CONFIRMACION).toContain("el cierre sigue vigente");
  });
});

describe("CierreAdministrativoCuerpo", () => {
  it("en consulta muestra motivo y expediente una vez, con Editar y Eliminar", () => {
    const html = render(<CierreAdministrativoCuerpo {...cierreCuerpoProps} editando={false} />);
    expect(html).toContain("Presenta la documentación");
    expect(html).toContain("445566/2026");
    expect(html).toContain("2026-06-07");
    expect(html).toContain("qa.local");
    expect(html).toContain(">Editar<");
    expect(html).toContain(">Eliminar<");
    expect(html).not.toContain("Motivo del cierre");
    expect(html).not.toContain(">Guardar<");
    expect(html).not.toContain(">Cancelar<");
    expect(html.match(/Presenta la documentación/g)?.length).toBe(1);
    expect(html.match(/445566/g)?.length).toBe(1);
  });

  it("en edición reemplaza motivo y expediente y conserva fecha y responsable", () => {
    const html = render(<CierreAdministrativoCuerpo {...cierreCuerpoProps} editando />);
    expect(html).toContain("Motivo del cierre");
    expect(html).toContain("Número de expediente");
    expect(html).toContain("Fecha de expediente");
    expect(html).toContain("2026-06-07");
    expect(html).toContain("qa.local");
    expect(html).toContain(">Guardar<");
    expect(html).toContain(">Cancelar<");
    expect(html).not.toContain(">Editar<");
    expect(html).not.toContain(">Eliminar<");
    expect(html).not.toContain("Forma de cierre");
    expect(html).not.toContain("445566/2026");
    expect(html).not.toContain(">Motivo<");
  });
});
