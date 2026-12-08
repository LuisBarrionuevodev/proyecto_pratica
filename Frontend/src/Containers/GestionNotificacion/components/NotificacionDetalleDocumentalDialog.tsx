import { useEffect, useState } from "react";
import { Alert, Box, CircularProgress, Stack, Typography } from "@mui/material";

import {
  anularNotificacionSolicitudInspeccion,
  deleteNotificacionProrrogaExpediente,
  fetchNotificacionProrrogaExpedientes,
  MOTIVOS_CIERRE_ADMINISTRATIVO,
  patchNotificacionProrrogaExpediente,
  patchNotificacionSolicitudInspeccion,
  registrarCierreAdministrativo,
  type IActuacionesPendientesItem,
  type INotificacionProrrogaExpedienteItem,
  type INotificacionProrrogaExpedientesResponse,
  type MotivoCierreAdministrativo,
} from "../../../api/actuacionesPendientesApi";
import {
  CrudDialogActions,
  CrudDialogHeader,
  CrudFormSlot,
  CrudGlassDialog,
  useNotifyModalApiError,
} from "../../../components/crudDialog";
import { useAppFeedback } from "../../../components/feedback";
import { DocumentalCrudSection } from "../../../components/documental/documentalCrudLayout";
import { crudFieldGridSx } from "../../../styles/crudDialogTokens";
import {
  DOC_MODAL_BLOCK_STACK_SPACING,
  docModalEmptyStateSx,
  documentalGlassAlertSx,
} from "../../../styles/documentalModalTokens";
import { AppButton, AppSelect, AppTextField, ConfirmDialog } from "../../../ui";
import { estaBloqueadoParaGestionDocumental } from "../../../utils/operRutaPoolAcciones";
import type { GuardarProrrogaResult } from "../utils/prorrogaSuccessMessage";
import {
  EXPEDIENTE_ACTUALIZADO_MSG,
  EXPEDIENTE_ELIMINADO_MSG,
  SOLICITUD_ANULADA_MSG,
} from "../utils/prorrogaSuccessMessage";

export type TipoGestionNotificacion = "PRORROGA" | "SOLICITUD_INSPECCION" | "CIERRE_ADMINISTRATIVO";

export const MSG_SOLICITUD_YA_VIGENTE =
  "Ya hay una solicitud de inspección vigente para esta notificación. Anulala para registrar otra. El expediente anterior se conserva.";

export const MSG_CIERRE_BLOQUEA_GESTION =
  "Para modificar esta gestión, primero anulá el cierre del trámite";

export function hayCierreAdministrativoVigenteEnDetalle(
  detalle: INotificacionProrrogaExpedientesResponse
): boolean {
  return Boolean(
    detalle.plazo_notificacion?.cierre_administrativo_vigente ||
      detalle.edicion?.cierre_administrativo_vigente ||
      detalle.items?.some((it) => it.motivo_bloqueo === MSG_CIERRE_BLOQUEA_GESTION)
  );
}

function esSolicitudItem(it: INotificacionProrrogaExpedienteItem): boolean {
  return it.tipo_expediente === "SOLICITUD_INSPECCION";
}

function etiquetaTipoExpediente(tipo: string): string {
  if (tipo === "SOLICITUD_INSPECCION") return "Solicita inspección";
  if (tipo === "PRORROGA_NOTIFICACION") return "Prórroga";
  return tipo;
}
import { perfTimed } from "../../../utils/perfLog";
import {
  notificacionModalSubtitulo,
  notificacionModalTitulo,
  type NotificacionDetalleModalVariant,
} from "../utils/notificacionModalDisplay";
import {
  DocumentalBloque,
  DocumentalFila,
  textoValor,
} from "../../ActasComprobacion/components/comprobacionOperativoBlocks";
import { formatActuacionListDomicilioLinea } from "../../../utils/formatDomicilioLineaVisible";
import { humanizarTipoActuacion } from "../../ActasComprobacion/utils/documentalLabelFormat";
import { CierreAdministrativoHistorial } from "./CierreAdministrativoHistorial";

type DocumentalCardShell = "glass" | "actuacion";

function contribuyenteLinea(row: IActuacionesPendientesItem): string {
  const rs = (row.razon_social ?? "").trim();
  if (rs) return rs;
  const a = (row.contrib_apellido ?? "").trim();
  const n = (row.contrib_nombre ?? "").trim();
  const t = [a, n].filter(Boolean).join(", ");
  return t || "—";
}

function domicilioLinea(row: IActuacionesPendientesItem): string {
  const t = formatActuacionListDomicilioLinea(row).trim();
  return t || "—";
}

function diasPlazoLinea(row: IActuacionesPendientesItem): string {
  if (row.dias_restantes === null || row.dias_restantes === undefined) return "—";
  if (row.dias_restantes === 0) return "0 (vencido o vence hoy)";
  return `${row.dias_restantes} días`;
}

function inspectoresLinea(row: IActuacionesPendientesItem): string {
  const t = (row.inspectores_texto ?? "").trim();
  if (t) return t;
  const parts = [row.inspector1, row.inspector2, row.inspector3]
    .map((s) => (s ?? "").trim())
    .filter(Boolean);
  return parts.length ? parts.join(" · ") : "—";
}

function motivosNotificacionLista(row: IActuacionesPendientesItem): string[] {
  return [row.notificacion_motivo_1, row.notificacion_motivo_2, row.notificacion_motivo_3]
    .map((s) => (s ?? "").trim())
    .filter(Boolean);
}

function extractApiDetail(e: unknown): string | null {
  if (e && typeof e === "object" && "response" in e) {
    return (e as { response?: { data?: { detail?: string } } }).response?.data?.detail ?? null;
  }
  return null;
}

/**
 * Resumen de plazos (sin contadores ni expediente en actas; los ítems van abajo).
 */
function PlazosNotificacionResumenFilas({
  detalle,
  diasRestantes,
}: {
  detalle: INotificacionProrrogaExpedientesResponse;
  diasRestantes: string;
}) {
  return (
    <>
      <DocumentalFila
        etiqueta="Fecha de notificación"
        valor={textoValor(detalle.plazo_notificacion?.fecha_notificacion)}
      />
      <DocumentalFila etiqueta="Vencimiento" valor={textoValor(detalle.plazo_notificacion?.fecha_vencimiento)} />
      {detalle.plazo_notificacion?.prorrogas_suspendidas ? (
        <Typography variant="caption" sx={{ display: "block", mt: 0.5, opacity: 0.8 }}>
          Vencimiento registrado, con los días de prórroga. Queda suspendido mientras la solicitud esté vigente
          y no se vuelve a calcular.
        </Typography>
      ) : null}
      <DocumentalFila etiqueta="Días restantes" valor={diasRestantes} />
      <DocumentalFila
        etiqueta="Plazo legal (días hábiles)"
        valor={textoValor(detalle.plazo_notificacion?.plazo_legal_dias)}
      />
      <DocumentalFila
        etiqueta="Prórroga total (días)"
        valor={textoValor(detalle.plazo_notificacion?.prorroga_total_dias)}
      />
    </>
  );
}

/**
 * Lista de prórrogas / expedientes: resumen + ítems; edición (PATCH) y eliminación (DELETE) con refresco.
 */
function NotificacionProrrogaExpedientesCard({
  loading,
  error,
  detalle,
  actuacionId,
  onExpedienteMutacionExitosa,
  diasRestantes,
}: {
  loading: boolean;
  error: string | null;
  detalle: INotificacionProrrogaExpedientesResponse | null;
  actuacionId?: number;
  /** Tras PATCH/DELETE exitoso: toast, refresh bandejas y cierre del modal (padre). */
  onExpedienteMutacionExitosa?: (
    mensaje: string,
    alcance?: { solicitud?: boolean; cierre?: boolean }
  ) => void | Promise<void>;
  diasRestantes: string;
}) {
  const feedback = useAppFeedback();
  const ed = detalle?.edicion;
  const [editingId, setEditingId] = useState<number | null>(null);
  const [exNum, setExNum] = useState("");
  const [exFecha, setExFecha] = useState("");
  const [exPlazo, setExPlazo] = useState("");
  const [savingEx, setSavingEx] = useState(false);
  const [errEx, setErrEx] = useState<string | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<number | null>(null);
  const [delSaving, setDelSaving] = useState(false);

  const beginEdit = (it: INotificacionProrrogaExpedienteItem) => {
    setEditingId(it.id);
    setExNum(it.numero_expediente ?? "");
    setExFecha((it.fecha_expediente ?? "").slice(0, 10));
    setExPlazo(it.plazo_otorgado != null ? String(it.plazo_otorgado) : "0");
    setErrEx(null);
  };

  const cancelEdit = () => {
    setEditingId(null);
    setErrEx(null);
  };

  const guardarExpediente = async () => {
    if (editingId == null || actuacionId == null) return;
    setErrEx(null);
    if (!exNum.trim() || !exFecha) {
      setErrEx("Completá número y fecha del expediente.");
      return;
    }
    const item = detalle?.items?.find((it) => it.id === editingId);
    const esSolicitud = item != null && esSolicitudItem(item);
    const po = Number(exPlazo.trim());
    if (!esSolicitud && (Number.isNaN(po) || po < 0)) {
      setErrEx("El plazo otorgado debe ser un entero mayor o igual a 0.");
      return;
    }
    setSavingEx(true);
    try {
      if (esSolicitud) {
        await patchNotificacionSolicitudInspeccion(actuacionId, editingId, {
          numero_expediente: exNum.trim(),
          fecha_expediente: exFecha,
        });
      } else {
        await patchNotificacionProrrogaExpediente(actuacionId, editingId, {
          numero_expediente: exNum.trim(),
          fecha_expediente: exFecha,
          plazo_otorgado: po,
        });
      }
      cancelEdit();
      await onExpedienteMutacionExitosa?.(EXPEDIENTE_ACTUALIZADO_MSG, { solicitud: esSolicitud });
    } catch (e: unknown) {
      const detail = extractApiDetail(e);
      setErrEx(typeof detail === "string" ? detail : "No se pudo guardar el expediente.");
    } finally {
      setSavingEx(false);
    }
  };

  const cierreVigente = detalle != null && hayCierreAdministrativoVigenteEnDetalle(detalle);
  const puedeEditarItem = (it: INotificacionProrrogaExpedienteItem) =>
    !cierreVigente &&
    Boolean((it.puede_editar ?? ed?.puede_editar_expediente_prorroga) && actuacionId != null);
  const puedeEliminarItem = (it: INotificacionProrrogaExpedienteItem) =>
    !cierreVigente &&
    Boolean(
      (it.puede_eliminar ?? it.puede_editar ?? ed?.puede_eliminar_expediente_prorroga ?? ed?.puede_editar_expediente_prorroga) &&
        actuacionId != null
    );
  const bloqueoGlobal = Boolean(
    detalle?.items?.some((it) => !esSolicitudItem(it)) &&
      (ed?.reinspeccion_operativamente_usada ?? ed?.notificacion_usada_como_iniciador)
  );

  useEffect(() => {
    if (errEx) feedback.error(errEx);
  }, [errEx, feedback]);

  return (
    <DocumentalBloque overline="Plazos y prórrogas" layout="stack">
      {loading ? (
        <Box sx={{ display: "flex", justifyContent: "center", py: 2 }}>
          <CircularProgress size={28} />
        </Box>
      ) : error ? (
        <Typography variant="body2" sx={{ ...docModalEmptyStateSx, fontStyle: "normal" }}>
          {error}
        </Typography>
      ) : detalle ? (
        <>
          <PlazosNotificacionResumenFilas detalle={detalle} diasRestantes={diasRestantes} />

          {cierreVigente ? (
            <Alert severity="warning" sx={{ mt: 1.5, ...documentalGlassAlertSx }}>
              <Typography variant="body2">
                {ed?.motivos_bloqueo_expediente?.[0] ?? MSG_CIERRE_BLOQUEA_GESTION}
              </Typography>
            </Alert>
          ) : bloqueoGlobal || detalle.plazo_notificacion?.prorrogas_suspendidas ? (
            <Alert severity="warning" sx={{ mt: 1.5, ...documentalGlassAlertSx }}>
              <Typography variant="body2" fontWeight={600} sx={{ mb: 0.5 }}>
                Edición y eliminación bloqueadas
              </Typography>
              <Typography variant="body2">
                {ed?.motivos_bloqueo_expediente?.[0] ??
                  (detalle.plazo_notificacion?.prorrogas_suspendidas
                    ? "Las prórrogas están suspendidas mientras la solicitud de inspección esté vigente. Siguen visibles, pero no se pueden editar ni eliminar."
                    : "Este expediente de prórroga ya fue utilizado en una reinspección completada y no puede modificarse desde esta vista.")}
              </Typography>
            </Alert>
          ) : null}

          {!detalle.items?.length ? (
            <Typography variant="body2" sx={{ ...docModalEmptyStateSx, mt: 1.25 }}>
              Sin prórrogas ni solicitudes de inspección.
            </Typography>
          ) : (
            <Stack spacing={1.5} sx={{ mt: 1.5 }}>
              <Typography component="div" variant="subtitle2" sx={{ fontWeight: 600 }}>
                Expedientes
              </Typography>
              {detalle.items.map((it, idx) => (
                <Box
                  key={it.id}
                  sx={{
                    pt: idx === 0 ? 0 : 1.25,
                    borderTop: idx === 0 ? "none" : "1px solid rgba(255,255,255,0.08)",
                  }}
                >
                  <Typography component="div" variant="subtitle2" sx={{ mb: 0.75, fontWeight: 600 }}>
                    Expediente {idx + 1} · {etiquetaTipoExpediente(it.tipo_expediente)}
                  </Typography>
                  <Box sx={crudFieldGridSx}>
                    {puedeEditarItem(it) && editingId === it.id ? (
                      <>
                        <CrudFormSlot label="Número de expediente" mode="edit">
                          <AppTextField
                            appearance="glass"
                            label="Número de expediente"
                            value={exNum}
                            onChange={(e) => setExNum(e.target.value)}
                            fullWidth
                          />
                        </CrudFormSlot>
                        <CrudFormSlot label="Fecha de expediente" mode="edit">
                          <AppTextField
                            appearance="glass"
                            label="Fecha de expediente"
                            type="date"
                            value={exFecha}
                            onChange={(e) => setExFecha(e.target.value)}
                            InputLabelProps={{ shrink: true }}
                            fullWidth
                          />
                        </CrudFormSlot>
                        {esSolicitudItem(it) ? null : (
                          <CrudFormSlot label="Plazo otorgado (días)" mode="edit">
                            <AppTextField
                              appearance="glass"
                              label="Plazo otorgado (días)"
                              type="number"
                              value={exPlazo}
                              onChange={(e) => setExPlazo(e.target.value)}
                              fullWidth
                              inputProps={{ min: 0 }}
                            />
                          </CrudFormSlot>
                        )}
                      </>
                    ) : (
                      <>
                        <CrudFormSlot
                          label="Número / año"
                          mode="view"
                          value={
                            it.numero_expediente && it.anio
                              ? `${it.numero_expediente} / ${it.anio}`
                              : it.numero_expediente || it.anio || "—"
                          }
                        />
                        <CrudFormSlot label="Fecha de expediente" mode="view" value={it.fecha_expediente} />
                        {esSolicitudItem(it) ? (
                          <CrudFormSlot label="Tipo" mode="view" value="Solicita inspección" />
                        ) : (
                          <CrudFormSlot
                            label="Plazo otorgado (días)"
                            mode="view"
                            value={it.plazo_otorgado != null ? String(it.plazo_otorgado) : "—"}
                          />
                        )}
                      </>
                    )}
                  </Box>

                  {puedeEditarItem(it) && editingId !== it.id ? (
                    <Box
                      sx={{
                        display: "flex",
                        gap: 1,
                        flexWrap: "wrap",
                        justifyContent: "flex-end",
                        mt: 1,
                        pt: 0.75,
                        borderTop: "1px solid rgba(255,255,255,0.06)",
                      }}
                    >
                      <AppButton dsVariant="primary" dsSize="sm" onClick={() => beginEdit(it)} disabled={savingEx || delSaving}>
                        Editar
                      </AppButton>
                      {puedeEliminarItem(it) ? (
                        <AppButton
                          dsVariant="danger"
                          dsSize="sm"
                          onClick={() => {
                            setConfirmDeleteId(it.id);
                            setErrEx(null);
                          }}
                          disabled={savingEx || delSaving}
                        >
                          {esSolicitudItem(it) ? "Anular" : "Eliminar"}
                        </AppButton>
                      ) : null}
                    </Box>
                  ) : null}

                  {!puedeEditarItem(it) && it.motivo_bloqueo && !cierreVigente ? (
                    <Alert severity="warning" sx={{ ...documentalGlassAlertSx, mt: 1 }}>
                      {it.motivo_bloqueo}
                    </Alert>
                  ) : null}

                  {puedeEditarItem(it) && editingId === it.id ? (
                    <Box sx={{ display: "flex", gap: 1, flexWrap: "wrap", mt: 1.25 }}>
                      <AppButton dsVariant="ghost" dsSize="sm" onClick={cancelEdit} disabled={savingEx}>
                        Cancelar
                      </AppButton>
                      <AppButton dsVariant="primary" dsSize="sm" disabled={savingEx} onClick={() => void guardarExpediente()}>
                        {savingEx ? "Guardando…" : "Guardar cambios"}
                      </AppButton>
                    </Box>
                  ) : null}
                </Box>
              ))}
            </Stack>
          )}
        </>
      ) : null}
      <ConfirmDialog
        open={confirmDeleteId != null}
        onClose={() => {
          if (!delSaving) setConfirmDeleteId(null);
        }}
        title={
          detalle?.items?.some((it) => it.id === confirmDeleteId && esSolicitudItem(it))
            ? "Anular solicitud de inspección"
            : "Eliminar expediente de prórroga"
        }
        destructive
        loading={delSaving}
        onConfirm={async () => {
          if (confirmDeleteId == null || actuacionId == null) return;
          setDelSaving(true);
          setErrEx(null);
          try {
            const item = detalle?.items?.find((it) => it.id === confirmDeleteId);
            const esSolicitud = item != null && esSolicitudItem(item);
            if (esSolicitud) {
              await anularNotificacionSolicitudInspeccion(actuacionId, confirmDeleteId);
            } else {
              await deleteNotificacionProrrogaExpediente(actuacionId, confirmDeleteId);
            }
            if (editingId === confirmDeleteId) cancelEdit();
            setConfirmDeleteId(null);
            await onExpedienteMutacionExitosa?.(
              esSolicitud ? SOLICITUD_ANULADA_MSG : EXPEDIENTE_ELIMINADO_MSG,
              { solicitud: esSolicitud }
            );
          } catch (e: unknown) {
            const detail = extractApiDetail(e);
            setErrEx(typeof detail === "string" ? detail : "No se pudo eliminar el expediente.");
          } finally {
            setDelSaving(false);
          }
        }}
      >
        <Typography variant="body2" sx={{ color: "rgba(255,255,255,0.85)" }}>
          {detalle?.items?.some((it) => it.id === confirmDeleteId && esSolicitudItem(it))
            ? "Se anula la solicitud y se conserva el expediente. Si la notificación sigue en plazo y esta era la única habilitación anticipada, deja de poder gestionarse antes del vencimiento. Si ya está en pool o en ruta, hay que retirarla por ese flujo."
            : "Se marcará como eliminado este expediente de prórroga. El plazo total y el vencimiento se recalculan con las prórrogas que queden activas."}
        </Typography>
      </ConfirmDialog>
    </DocumentalBloque>
  );
}

/** Referencia de la notificación: vista completa (historial) u operativa (solo contexto útil). */
function BloqueReferenciaNotificacion({
  row,
  perfil = "documental",
}: {
  row: IActuacionesPendientesItem;
  shell?: DocumentalCardShell;
  perfil?: "documental" | "operativa";
}) {
  if (perfil === "operativa") {
    return (
      <DocumentalBloque overline="Referencia de la notificación">
        <DocumentalFila etiqueta="Domicilio" valor={domicilioLinea(row)} />
        <DocumentalFila etiqueta="Contribuyente / razón social" valor={contribuyenteLinea(row)} />
      </DocumentalBloque>
    );
  }

  return (
    <DocumentalBloque overline="Referencia de la notificación">
      <DocumentalFila etiqueta="Domicilio" valor={domicilioLinea(row)} />
      <DocumentalFila etiqueta="Contribuyente / razón social" valor={contribuyenteLinea(row)} />
      <DocumentalFila etiqueta="Documento" valor={textoValor(row.doc_nro)} />
      <DocumentalFila etiqueta="Rubro" valor={textoValor(row.rubro_nombre)} />
    </DocumentalBloque>
  );
}

/** `documental`: ficha completa + prórrogas API (historial). `soloExpediente`: gestión de expedientes de plazo (operativa). */
export type { NotificacionDetalleModalVariant } from "../utils/notificacionModalDisplay";

export type NotificacionDetalleDocumentalDialogProps = {
  open: boolean;
  onClose: () => void;
  disablePortal?: boolean;
  row: IActuacionesPendientesItem | null;
  variant: NotificacionDetalleModalVariant;
  /** Bandeja de reinspección por notificación vencida (título contextual). */
  esReinspeccionNotificacion?: boolean;
  expNumero: string;
  onExpNumeroChange: (v: string) => void;
  expFecha: string;
  onExpFechaChange: (v: string) => void;
  prorrogaDias: string;
  onProrrogaDiasChange: (v: string) => void;
  tipoGestion?: TipoGestionNotificacion;
  onTipoGestionChange?: (v: TipoGestionNotificacion) => void;
  fieldErrors: Record<string, string>;
  modalApiError: string | null;
  saving: boolean;
  /** Alta de un **nuevo** expediente (solo cuerpo del modal operativo). */
  onGuardar: () => GuardarProrrogaResult | Promise<GuardarProrrogaResult>;
  /** Tras PATCH/DELETE exitoso de expediente de prórroga. */
  onExpedienteMutacionExitosa?: (
    mensaje: string,
    alcance?: { solicitud?: boolean; cierre?: boolean }
  ) => void | Promise<void>;
  /** Permite pintar el bloqueo de una solicitud ya vigente sin esperar el fetch. */
  solicitudVigenteInicial?: boolean;
};

/**
 * Detalle de notificación: modo `documental` (ficha completa) o `soloExpediente` (expedientes de plazo).
 */
export function NotificacionDetalleDocumentalDialog({
  open,
  onClose,
  disablePortal,
  row,
  variant,
  esReinspeccionNotificacion = false,
  expNumero,
  onExpNumeroChange,
  expFecha,
  onExpFechaChange,
  prorrogaDias,
  onProrrogaDiasChange,
  tipoGestion = "PRORROGA",
  onTipoGestionChange,
  fieldErrors,
  modalApiError,
  saving,
  onGuardar,
  onExpedienteMutacionExitosa,
  solicitudVigenteInicial = false,
}: NotificacionDetalleDocumentalDialogProps) {
  const isSoloExpediente = variant === "soloExpediente";
  useNotifyModalApiError(modalApiError, open);

  const handleClose = () => {
    if (isSoloExpediente && saving) return;
    onClose();
  };

  const [prorrogaDetalle, setProrrogaDetalle] = useState<INotificacionProrrogaExpedientesResponse | null>(null);
  const [prorrogaLoading, setProrrogaLoading] = useState(false);
  const [prorrogaError, setProrrogaError] = useState<string | null>(null);
  const [prorrogaDetalleRefresh] = useState(0);
  const [motivoCierre, setMotivoCierre] = useState<MotivoCierreAdministrativo>("DOCUMENTACION_PRESENTADA");
  const feedback = useAppFeedback();
  const prorrogasSuspendidas = Boolean(prorrogaDetalle?.plazo_notificacion?.prorrogas_suspendidas);
  const solicitudVigente = prorrogasSuspendidas || solicitudVigenteInicial;
  const esCierre = tipoGestion === "CIERRE_ADMINISTRATIVO";
  const bloqueadaEnPlanificacion = row != null && estaBloqueadoParaGestionDocumental(row);
  const visitaYaResuelta = row?.estado_operativo_pool === "resuelto";

  useEffect(() => {
    if (solicitudVigente && tipoGestion === "SOLICITUD_INSPECCION") {
      onTipoGestionChange?.("PRORROGA");
    }
  }, [onTipoGestionChange, solicitudVigente, tipoGestion]);

  useEffect(() => {
    if (!open || !row) {
      setProrrogaDetalle(null);
      setProrrogaError(null);
      setProrrogaLoading(false);
      return;
    }
    if (row.source_type === "COMPROBACION") {
      setProrrogaDetalle(null);
      setProrrogaError(null);
      setProrrogaLoading(false);
      return;
    }

    let cancelled = false;
    setProrrogaLoading(true);
    setProrrogaError(null);
    setProrrogaDetalle(null);

    void perfTimed(
      "notificaciones.modal.expedientesProrroga",
      () => fetchNotificacionProrrogaExpedientes(row.id),
      (data) => ({ actuacionId: row.id, items: data.items?.length ?? 0 })
    )
      .then((data) => {
        if (!cancelled) {
          setProrrogaDetalle(data);
        }
      })
      .catch((err: unknown) => {
        if (cancelled) return;
        const detail =
          err && typeof err === "object" && "response" in err
            ? (err as { response?: { data?: { detail?: string } } }).response?.data?.detail
            : null;
        setProrrogaError(typeof detail === "string" ? detail : "No se pudo cargar el detalle de prórrogas.");
      })
      .finally(() => {
        if (!cancelled) setProrrogaLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, row?.id, row?.source_type, variant, prorrogaDetalleRefresh]);

  const ejecutarAlta = async () => {
    if (!esCierre) {
      await onGuardar();
      return;
    }
    if (!row) return;
    const hayNumero = expNumero.trim() !== "";
    const hayFecha = expFecha.trim() !== "";
    if (hayNumero !== hayFecha) {
      feedback.error("Si cargás un expediente, completá número y fecha. También podés cerrar sin expediente.");
      return;
    }
    try {
      await registrarCierreAdministrativo(row.id, {
        motivo: motivoCierre,
        numero_expediente: hayNumero ? expNumero.trim() : null,
        fecha_expediente: hayFecha ? expFecha : null,
      });
      await onExpedienteMutacionExitosa?.("Trámite cerrado.", { cierre: true });
    } catch (e: unknown) {
      const detail =
        e && typeof e === "object" && "response" in e
          ? (e as { response?: { data?: { detail?: string } } }).response?.data?.detail
          : null;
      feedback.error(typeof detail === "string" ? detail : "No se pudo cerrar el trámite.");
    }
  };

  const headerTitulo = row != null ? notificacionModalTitulo(variant, esReinspeccionNotificacion) : "Notificación";
  const headerSubtitulo = row != null ? notificacionModalSubtitulo(row) : null;

  return (
    <CrudGlassDialog
      open={open}
      disablePortal={disablePortal}
      hideBackdrop={disablePortal}
      onClose={handleClose}
      onCloseButtonClick={handleClose}
      maxWidth="md"
      title={
        <CrudDialogHeader
          domainChip="Notificación"
          titulo={headerTitulo}
          subtitulo={headerSubtitulo}
        />
      }
      actions={
        isSoloExpediente ? (
          <CrudDialogActions
            mode="edit"
            onSave={() => void ejecutarAlta()}
            loading={saving}
            saveDisabled={
              (solicitudVigente && !esCierre) ||
              (esCierre && (bloqueadaEnPlanificacion || visitaYaResuelta))
            }
            saveLabel={
              saving ? "Guardando…" : esCierre ? "Cerrar trámite" : "Guardar expediente"
            }
          />
        ) : undefined
      }
    >
      {!row ? null : isSoloExpediente ? (
        <Stack spacing={DOC_MODAL_BLOCK_STACK_SPACING} component="section" aria-label="Expedientes de prórroga">
          <BloqueReferenciaNotificacion row={row} perfil="operativa" />
          {row.source_type !== "COMPROBACION" ? (
            <NotificacionProrrogaExpedientesCard
              loading={prorrogaLoading}
              error={prorrogaError}
              detalle={prorrogaDetalle}
              actuacionId={row.id}
              diasRestantes={diasPlazoLinea(row)}
              onExpedienteMutacionExitosa={onExpedienteMutacionExitosa}
            />
          ) : null}

          {row.source_type !== "COMPROBACION" ? (
            <DocumentalCrudSection title="Gestionar notificación">
              <CrudFormSlot label="Tipo de gestión" mode="edit">
                <AppSelect
                  appearance="glass"
                  label="Tipo de gestión"
                  value={tipoGestion}
                  onChange={(e) => {
                    const value = String(e.target.value);
                    const next: TipoGestionNotificacion =
                      value === "SOLICITUD_INSPECCION" || value === "CIERRE_ADMINISTRATIVO"
                        ? value
                        : "PRORROGA";
                    onTipoGestionChange?.(next);
                  }}
                  fullWidth
                  disabled={saving}
                  options={[
                    {
                      value: "PRORROGA",
                      label: "Prórroga",
                      disabled: solicitudVigente,
                    },
                    {
                      value: "SOLICITUD_INSPECCION",
                      label: "Solicita inspección",
                      disabled: solicitudVigente,
                    },
                    {
                      value: "CIERRE_ADMINISTRATIVO",
                      label: "Cerrar trámite",
                    },
                  ]}
                />
              </CrudFormSlot>
              {solicitudVigente && !esCierre ? (
                <Typography variant="caption" sx={{ display: "block", mb: 1, opacity: 0.8 }}>
                  {MSG_SOLICITUD_YA_VIGENTE}
                </Typography>
              ) : null}
              {prorrogaDetalle?.plazo_notificacion?.prorrogas_suspendidas && !esCierre ? (
                <Typography variant="caption" sx={{ display: "block", mb: 1, opacity: 0.8 }}>
                  No se puede cargar otra prórroga mientras la solicitud de inspección esté vigente.
                </Typography>
              ) : null}
              {esCierre ? (
                <AppSelect
                  appearance="glass"
                  label="Motivo del cierre"
                  value={motivoCierre}
                  onChange={(e) => setMotivoCierre(e.target.value as MotivoCierreAdministrativo)}
                  fullWidth
                  disabled={saving}
                  options={MOTIVOS_CIERRE_ADMINISTRATIVO.map((item) => ({
                    value: item.value,
                    label: item.label,
                  }))}
                />
              ) : null}
              {esCierre && bloqueadaEnPlanificacion ? (
                <Alert severity="warning" sx={{ ...documentalGlassAlertSx }}>
                  No se puede cerrar el trámite mientras la notificación está en el pool o en una ruta.
                  Retirala por el flujo de planificación si ese flujo lo permite. Desde aquí no se
                  modifica la ruta, la orden de trabajo ni el trabajo.
                </Alert>
              ) : null}
              {esCierre && visitaYaResuelta ? (
                <Alert severity="warning" sx={{ ...documentalGlassAlertSx }}>
                  Ya hay una reinspección realizada. El cierre administrativo no la reemplaza.
                </Alert>
              ) : null}
              <CrudFormSlot
                label="Número de expediente"
                mode="edit"
                required={!esCierre}
                error={Boolean(fieldErrors.expNumero)}
                helperText={fieldErrors.expNumero}
              >
                <AppTextField
                  appearance="glass"
                  label="Número de expediente"
                  value={expNumero}
                  onChange={(e) => onExpNumeroChange(e.target.value)}
                  fullWidth
                  required={!esCierre}
                  disabled={saving || (solicitudVigente && !esCierre)}
                  error={Boolean(fieldErrors.expNumero)}
                  helperText={
                    fieldErrors.expNumero ||
                    (esCierre ? "Opcional para todos los motivos." : undefined)
                  }
                />
              </CrudFormSlot>
              <CrudFormSlot
                label="Fecha de expediente"
                mode="edit"
                required={!esCierre}
                error={Boolean(fieldErrors.expFecha)}
                helperText={fieldErrors.expFecha}
              >
                <AppTextField
                  appearance="glass"
                  label="Fecha de expediente"
                  type="date"
                  value={expFecha}
                  onChange={(e) => onExpFechaChange(e.target.value)}
                  InputLabelProps={{ shrink: true }}
                  fullWidth
                  required={!esCierre}
                  disabled={saving || (solicitudVigente && !esCierre)}
                  error={Boolean(fieldErrors.expFecha)}
                  helperText={fieldErrors.expFecha || undefined}
                />
              </CrudFormSlot>
              {tipoGestion === "SOLICITUD_INSPECCION" || esCierre ? null : (
                <CrudFormSlot label="Plazo otorgado (días)" mode="edit" required error={Boolean(fieldErrors.prorrogaDias)} helperText={fieldErrors.prorrogaDias}>
                  <AppTextField
                    appearance="glass"
                    label="Plazo otorgado (días)"
                    type="number"
                    value={prorrogaDias}
                    onChange={(e) => onProrrogaDiasChange(e.target.value)}
                    fullWidth
                    required
                    disabled={saving || solicitudVigente}
                    error={Boolean(fieldErrors.prorrogaDias)}
                    helperText={fieldErrors.prorrogaDias || undefined}
                    inputProps={{ min: 0 }}
                  />
                </CrudFormSlot>
              )}
            </DocumentalCrudSection>
          ) : null}
        </Stack>
      ) : (
        <Stack spacing={DOC_MODAL_BLOCK_STACK_SPACING} component="section" aria-label="Historial de la notificación">
          <BloqueReferenciaNotificacion row={row} perfil="documental" />

          <DocumentalBloque overline="Inspección de origen">
            <DocumentalFila etiqueta="Fecha de actuación" valor={textoValor(row.fecha_actuacion)} />
            <DocumentalFila etiqueta="Orden de trabajo" valor={textoValor(row.orden_trabajo_numero)} />
            <DocumentalFila etiqueta="Inspectores" valor={inspectoresLinea(row)} />
            <DocumentalFila etiqueta="Tipo de actuación" valor={humanizarTipoActuacion(row.tipo_actuacion)} />
            <DocumentalFila etiqueta="Acta de inspección N.º" valor={textoValor(row.acta_inspeccion_num)} />
          </DocumentalBloque>

          <DocumentalBloque overline="Motivos de notificación">
            {motivosNotificacionLista(row).length > 0 ? (
              <CrudFormSlot
                label="Motivos"
                mode="view"
                value={motivosNotificacionLista(row).join(" · ")}
              />
            ) : (
              <DocumentalFila etiqueta="Motivos" valor="—" />
            )}
          </DocumentalBloque>

          {row.source_type !== "COMPROBACION" ? (
            <NotificacionProrrogaExpedientesCard
              loading={prorrogaLoading}
              error={prorrogaError}
              detalle={prorrogaDetalle}
              actuacionId={row.id}
              diasRestantes={diasPlazoLinea(row)}
              onExpedienteMutacionExitosa={onExpedienteMutacionExitosa}
            />
          ) : null}

          {row.source_type !== "COMPROBACION" ? (
            <CierreAdministrativoHistorial
              open={open}
              actuacionId={row.id}
              row={row}
              onMutacion={(mensaje) => onExpedienteMutacionExitosa?.(mensaje, { cierre: true })}
            />
          ) : null}
        </Stack>
      )}
    </CrudGlassDialog>
  );
}

/** @internal Exportado para tests de layout de plazos/expedientes. */
export { PlazosNotificacionResumenFilas, NotificacionProrrogaExpedientesCard };
