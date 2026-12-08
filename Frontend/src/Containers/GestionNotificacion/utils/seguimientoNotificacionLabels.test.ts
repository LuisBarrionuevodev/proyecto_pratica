import { describe, expect, it } from "vitest";

import type { IActuacionesPendientesItem } from "../../../api/actuacionesPendientesApi";
import {
  cierreNotificacionEstadoTramiteLabel,
  cierreNotificacionFilas,
  cierreNotificacionResultadoFaltasLabel,
  seguimientoNotificacionChipLabel,
  seguimientoNotificacionDeFila,
} from "./seguimientoNotificacionLabels";

describe("seguimientoNotificacionLabels", () => {
  it("tabla: sin reinspección muestra chip compacto", () => {
    expect(seguimientoNotificacionChipLabel("SIN_REINSPECCION")).toBe("Sin reinspección registrada");
  });

  it("tabla: reinspección sin resultado no inventa faltas", () => {
    expect(seguimientoNotificacionChipLabel("REINSPECCION_REALIZADA_SIN_RESULTADO")).toBe(
      "Reinspección realizada"
    );
    const seg = seguimientoNotificacionDeFila({
      id: 1,
      seguimiento_notificacion: {
        estado: "REINSPECCION_REALIZADA_SIN_RESULTADO",
        actuacion_id: 9,
        fecha_reinspeccion: "2026-04-10",
        acta_comprobacion_num: "REIN03",
        inspectores_texto: "Pérez",
        faltas_subsanadas: null,
      },
    } as IActuacionesPendientesItem);
    expect(cierreNotificacionResultadoFaltasLabel(seg)).toBe("No informado");
    expect(cierreNotificacionEstadoTramiteLabel(seg)).toBe(
      "Reinspección realizada · resultado no informado"
    );
  });

  it("tabla: faltas subsanadas y no subsanadas", () => {
    expect(seguimientoNotificacionChipLabel("FALTAS_SUBSANADAS")).toBe(
      "Faltas subsanadas (mediante reinspección)"
    );
    expect(seguimientoNotificacionChipLabel("CIERRE_ADMINISTRATIVO_DOCUMENTACION")).toBe(
      "Faltas subsanadas (por documentación presentada)"
    );
    expect(seguimientoNotificacionChipLabel("CIERRE_ADMINISTRATIVO")).toBe("Cierre administrativo");
  });

  it("documentación presentada usa la misma etiqueta con o sin expediente", () => {
    const base = {
      id: 1,
      source_type: "NOTIFICACION" as const,
      seguimiento_notificacion: {
        estado: "CIERRE_ADMINISTRATIVO_DOCUMENTACION" as const,
        actuacion_id: null,
        fecha_reinspeccion: null,
        acta_comprobacion_num: null,
        inspectores_texto: null,
        faltas_subsanadas: null,
        motivo_cierre: "DOCUMENTACION_PRESENTADA",
        motivo_cierre_etiqueta: "Presenta la documentación",
        fecha_cierre: "2026-12-07",
        responsable_cierre: "ana",
        expediente_cierre: null,
      },
    };
    const sinExpediente = cierreNotificacionFilas(base as IActuacionesPendientesItem);
    expect(sinExpediente.find((f) => f.etiqueta === "Estado del trámite")?.valor).toBe(
      "Faltas subsanadas (por documentación presentada)"
    );
    expect(sinExpediente.find((f) => f.etiqueta === "Motivo del cierre")?.valor).toBe(
      "Presenta la documentación"
    );
    expect(sinExpediente.some((f) => f.etiqueta === "Expediente")).toBe(false);
    expect(sinExpediente.some((f) => f.etiqueta === "Orden de trabajo")).toBe(false);
    expect(sinExpediente.some((f) => f.etiqueta === "Inspectores")).toBe(false);

    const conExpediente = cierreNotificacionFilas({
      ...base,
      seguimiento_notificacion: {
        ...base.seguimiento_notificacion,
        expediente_cierre: "000123/2026",
      },
    } as IActuacionesPendientesItem);
    expect(conExpediente.find((f) => f.etiqueta === "Estado del trámite")?.valor).toBe(
      "Faltas subsanadas (por documentación presentada)"
    );
    expect(conExpediente.find((f) => f.etiqueta === "Expediente")?.valor).toBe("000123/2026");
  });

  it("otro motivo administrativo no afirma documentación ni visita", () => {
    const filas = cierreNotificacionFilas({
      id: 1,
      source_type: "NOTIFICACION",
      seguimiento_notificacion: {
        estado: "CIERRE_ADMINISTRATIVO",
        actuacion_id: null,
        fecha_reinspeccion: null,
        acta_comprobacion_num: null,
        inspectores_texto: null,
        faltas_subsanadas: null,
        motivo_cierre: "CAMBIO_TITULARIDAD",
        motivo_cierre_etiqueta: "Cambio de titularidad",
        fecha_cierre: "2026-12-07",
        responsable_cierre: "ana",
        expediente_cierre: null,
      },
    } as IActuacionesPendientesItem);
    expect(filas.find((f) => f.etiqueta === "Estado del trámite")?.valor).toBe(
      "Cierre administrativo · Cambio de titularidad"
    );
    expect(filas.some((f) => f.valor.includes("documentación"))).toBe(false);
    expect(filas.some((f) => f.etiqueta === "Fecha de reinspección")).toBe(false);
    expect(filas.some((f) => f.etiqueta === "Expediente")).toBe(false);
  });

  it("reinspección presencial subsanada no cambia de etiqueta ni de filas", () => {
    expect(seguimientoNotificacionChipLabel("FALTAS_SUBSANADAS")).toBe(
      "Faltas subsanadas (mediante reinspección)"
    );
    const filas = cierreNotificacionFilas({
      id: 1,
      source_type: "NOTIFICACION",
      seguimiento_notificacion: {
        estado: "FALTAS_SUBSANADAS",
        actuacion_id: 9,
        fecha_reinspeccion: "2026-04-10",
        orden_trabajo_numero: "OT10",
        acta_inspeccion_num: "111111",
        acta_comprobacion_num: null,
        inspectores_texto: "Pérez",
        faltas_subsanadas: true,
      },
    } as IActuacionesPendientesItem);
    expect(filas.find((f) => f.etiqueta === "Estado del trámite")?.valor).toBe(
      "Faltas subsanadas (mediante reinspección)"
    );
    expect(filas.find((f) => f.etiqueta === "Fecha de reinspección")?.valor).toBe("2026-04-10");
    expect(filas.find((f) => f.etiqueta === "Orden de trabajo")?.valor).toBe("OT10");
    expect(filas.find((f) => f.etiqueta === "Inspectores")?.valor).toBe("Pérez");
    expect(filas.some((f) => f.etiqueta === "Motivo del cierre")).toBe(false);
    expect(seguimientoNotificacionChipLabel("FALTAS_NO_SUBSANADAS")).toBe("Faltas no subsanadas");
  });

  it("modal cierre: sin reinspección usa guión y no inventa motivo", () => {
    const filas = cierreNotificacionFilas({
      id: 1,
      source_type: "NOTIFICACION",
      seguimiento_notificacion: {
        estado: "SIN_REINSPECCION",
        actuacion_id: null,
        fecha_reinspeccion: null,
        acta_comprobacion_num: null,
        inspectores_texto: null,
        faltas_subsanadas: null,
      },
    } as IActuacionesPendientesItem);
    expect(filas.find((f) => f.etiqueta === "Estado del trámite")?.valor).toBe(
      "Sin reinspección registrada"
    );
    expect(filas.find((f) => f.etiqueta === "Resultado de las faltas")?.valor).toBe("—");
    expect(filas.find((f) => f.etiqueta === "Fecha de reinspección")?.valor).toBe("—");
    expect(filas.find((f) => f.etiqueta === "Orden de trabajo")?.valor).toBe("—");
    expect(filas.find((f) => f.etiqueta === "Motivos de comprobación")?.valor).toBe("—");
  });

  it("faltas no subsanadas no duplica resultado y muestra motivo", () => {
    const filas = cierreNotificacionFilas({
      id: 1,
      seguimiento_notificacion: {
        estado: "FALTAS_NO_SUBSANADAS",
        actuacion_id: 2,
        fecha_reinspeccion: "2026-04-10",
        orden_trabajo_numero: "OT1",
        acta_inspeccion_num: "111111",
        acta_comprobacion_num: "99",
        comprobacion_motivo: "Falta de higiene",
        inspectores_texto: "Gómez",
        faltas_subsanadas: false,
      },
    } as IActuacionesPendientesItem);
    const texto = filas.map((f) => `${f.etiqueta} ${f.valor}`).join(" ");
    expect(texto).toContain("Fecha de reinspección");
    expect(texto).not.toContain("segunda inspección");
    expect(filas.find((f) => f.etiqueta === "Estado del trámite")?.valor).toBe("Faltas no subsanadas");
    expect(filas.find((f) => f.etiqueta === "Resultado de las faltas")).toBeUndefined();
    expect(filas.find((f) => f.etiqueta === "Motivos de comprobación")?.valor).toBe("Falta de higiene");
    expect(filas.find((f) => f.etiqueta === "Acta de inspección N.º")?.valor).toBe("111111");
    expect(filas.find((f) => f.etiqueta === "Orden de trabajo")?.valor).toBe("OT1");
  });

  it("muestra todos los motivos de comprobación en compacto", () => {
    const filas = cierreNotificacionFilas({
      id: 1,
      seguimiento_notificacion: {
        estado: "FALTAS_NO_SUBSANADAS",
        actuacion_id: 2,
        fecha_reinspeccion: "2026-04-10",
        acta_comprobacion_num: "99",
        comprobacion_motivo: "Falta de higiene",
        motivos_comprobacion: ["Falta de higiene", "Falta de habilitación"],
      },
    } as IActuacionesPendientesItem);
    expect(filas.find((f) => f.etiqueta === "Motivos de comprobación")?.valor).toBe(
      "Falta de higiene · Falta de habilitación"
    );
  });

  it("reinspección sin resultado informa faltas y no inventa motivo", () => {
    const filas = cierreNotificacionFilas({
      id: 1,
      seguimiento_notificacion: {
        estado: "REINSPECCION_REALIZADA_SIN_RESULTADO",
        actuacion_id: 3,
        fecha_reinspeccion: "2026-04-10",
        acta_comprobacion_num: "REIN03",
        inspectores_texto: "Pérez",
        faltas_subsanadas: null,
      },
    } as IActuacionesPendientesItem);
    expect(filas.find((f) => f.etiqueta === "Resultado de las faltas")?.valor).toBe("No informado");
    expect(filas.find((f) => f.etiqueta === "Motivos de comprobación")?.valor).toBe("—");
  });
});
