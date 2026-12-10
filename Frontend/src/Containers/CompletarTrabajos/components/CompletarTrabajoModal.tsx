import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import {
  Alert,
  Autocomplete,
  Box,
  Chip,
  CircularProgress,
  LinearProgress,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from "@mui/material";

import type {
  ICompletarTrabajoInspectorGrupo,
  ICompletarTrabajoPendienteRow,
  ICompletarTrabajoUiPolicy,
} from "../../../api/completarTrabajoApi";
import { getCompletarTrabajoDetalle } from "../../../api/completarTrabajoApi";
import { formatActuacionListDomicilioLinea } from "../../../utils/formatDomicilioLineaVisible";
import {
  CrudDialogActions,
  CrudDialogHeader,
  CrudDialogSection,
  CrudGlassDialog,
  useCrudDialogScrollContainer,
} from "../../../components/crudDialog";
import { formatCrudDialogOtReference } from "../../../components/crudDialog/crudDialogReference";
import { DOC_MODAL_BLOCK_STACK_SPACING } from "../../../styles/documentalModalTokens";
import { GLASS_COLORS } from "../../../styles/GlassStyles";
import { CSS_VAR_NAMES as V } from "../../../theme/applyCssVariables";
import { AppButton, AppSelect, AppTextField, ResponsiveFormGrid } from "../../../ui";
import { useAppFeedback } from "../../../components/feedback";
import { ActaNumFieldLazy } from "../../Actuaciones/Components/ActaNumFieldLazy";
import {
  InspeccionChecklistFields,
  isValidActaInspeccionNum,
} from "../../Actuaciones/Components/InspeccionChecklistFields";
import { InspeccionActaSegmentedRow } from "../../Actuaciones/Components/InspeccionActaSegmentedRow";
import { InspeccionAtencionEstablecimientoFields } from "../../Actuaciones/Components/InspeccionAtencionEstablecimientoFields";
import {
  caracterPersonaAtendioFromRow,
  contratoResiduosFromRow,
  type CaracterPersonaAtendio,
} from "../../Actuaciones/utils/inspeccionAtencion";
import {
  PersonasSinCarnetField,
  isValidActaNotificacionNum,
} from "../../Actuaciones/Components/PersonasSinCarnetField";
import {
  checklistWriteFromEstados,
} from "../utils/completarTrabajoVerificarInformarPrefill";
import {
  estadosMapFromRow,
  planChecklistHydration,
  type ChecklistUxValue,
} from "../../Actuaciones/utils/inspeccionChecklistSubmit";
import { NumeroEsquinaFreeEditor } from "../../Actuaciones/Components/NumeroEsquinaFreeEditor";
import {
  MENSAJE_VALIDACION_LOCAL,
  notifyActuacionFormValidationResult,
} from "../../Actuaciones/utils/actuacionSaveFeedback";
import { scrollActuacionFormToFirstFieldError } from "../../Actuaciones/utils/actuacionFormScroll";
import { commitActaNumInputValue } from "../../Actuaciones/validations/actuacionFormNormalize";
import {
  submitCompletarTrabajoCierreFromRow,
  type SubmitCompletarTrabajoCierreOptions,
} from "../completion/submitCompletarTrabajoCierre";
import {
  CIERRE_NETWORK_MESSAGE,
  isLikelyNetworkCierreError,
  runCompletarTrabajoFinalizeFlow,
  type CompletarTrabajoFinalizeFlowOutcome,
} from "../utils/completarTrabajoFinalizeFlow";
import { tryRecoverCompletarTrabajoTrasErrorRed } from "../utils/completarTrabajoPostErrorRecovery";
import {
  COMPLETAR_TRABAJO_CIERRE_STALE_MESSAGE,
  COMPLETAR_TRABAJO_CIERRE_YA_CERRADO_MESSAGE,
  confirmarCierreAutomaticoTrasSeleccion,
  confirmarCierreExplicitoPeseACargaIncompleta,
  decidirPasoCierreTrasSeleccion,
  huellaColaConfirmada,
  puedePedirCierreAutomatico,
  textoBurbujaFotosPendientesModal,
  textoDialogoCierreExplicitoFotos,
  type CierreAutomaticoEstado,
} from "../utils/completarTrabajoCierreAutomatico";
import { presentarCargaCompletarTrabajo, puedeAnunciarExitoCargaFotos } from "../utils/completarTrabajoCargaVisual";
import {
  beginCompletarTrabajoCargaBannerHold,
  endCompletarTrabajoCargaBannerHold,
} from "../../../features/media/utils/completarTrabajoCargaBannerHold";
import { getRutaItemMediaUploadSnapshot } from "../../../features/media/rutaItemMediaUploadStore";
import { newCompletarTrabajoCierreIdempotencyKey } from "../utils/completarTrabajoCierreIdempotency";
import type { MediaQuotaAddResult } from "../utils/completarTrabajoMediaQuota";
import { emitGestionNotificacionReinspeccionRefresh } from "../../GestionNotificacion/gestionNotificacionReinspeccionRefresh";
import type { CompletarTrabajoCatalogs } from "../hooks/completarTrabajoCatalogsCache";
import type { IItemActaInspeccionCatalogItem } from "../../../api/itemActaInspeccionCatalogApi";
import {
  completarTrabajoHeaderSubtitulo,
  completarTrabajoHeaderTitulo,
  completarTrabajoShowDomicilioEnDetalle,
} from "../utils/completarTrabajoModalDisplay";
import { prefillOperativoReinspeccionNotificacion } from "../utils/completarTrabajoReinspeccionNotificacionPrefill";
import { operativoHydrationFromRow } from "../utils/completarTrabajoVerificarInformarPrefill";
import { domicilioRowParaHidratacionCompletarTrabajo } from "../../../utils/domicilioCalleUi";
import { formatNotificacionOrigenReadonly, showContribuyenteDomicilioEditableEnCompletarTrabajo } from "../utils/completarTrabajoReinspeccionNotificacionUi";
import {
  identityFieldsEditableEnCompletarTrabajo,
  showIdentityVerificarInformarEnCompletarTrabajo,
} from "../utils/completarTrabajoIdentityModeUi";
import {
  TIPO_ACTUACION_REINSPECCION_OFICIO,
  UI_CONTRAPRODUCENCIA,
  esResultadoOficioVisitaRealizada,
  oficioResultadoPrincipalOpts,
  resultadoOficioPermitidoParaTipo,
  tipoActuacionInicialReinspeccionOficio,
  tipoActuacionReinspeccionOficioOpts,
} from "../utils/completarTrabajoReinspeccionOficioUi";
import { resolveCumplimientoUiFromPersisted } from "../../../shared/reinspeccionOficio/resolveReinspeccionOficioFormContext";
import {
  AYUDA_NO_PERMITE_INSPECCION_CIERRE,
  esMotivoComprobacionNoPermiteInspeccion,
  esNoPermiteInspeccionContraproducencia,
  MOTIVO_COMPROBACION_NO_PERMITE_INSPECCION,
} from "../utils/completarTrabajoContraproducencia";
import { actuacionCompletarTrabajoValidationContext } from "../../Actuaciones/validations/actuacionFormValidation";
import { mergeCompletarTrabajoSubmitValidation } from "../utils/completarTrabajoSubmitValidation";
import { filtrarContraproducenciasPorTipoIniciador } from "../utils/contraproducenciasPorTipoIniciador";
import {
  esFlujoCierreOficio,
  esFlujoCumplimientoRatificacion,
  esFlujoVerificarInformar,
  esRatificacionOficio,
  esReinspeccionOficioGenerico,
  esReinspeccionOficioPendienteSubtipo,
  esVerificarInformarOficio,
  TIPO_ACTUACION_VERIFICAR_INFORMAR,
  tipoActuacionEfectivoOficio,
  tipoActuacionFijoDesdeIniciadorOficio,
} from "../utils/completarTrabajoTipoIniciadorUi";
import { getContraproducenciaUxHint } from "../utils/contraproducenciaUxHint";
import {
  applyCompletarTrabajoFieldErrorsFromApi,
  formatCompletarTrabajoApiError,
  isCompletarTrabajoCierreNoEnProcesoError,
} from "../utils/completarTrabajoErrors";
import { isCompletarTrabajoSoloFotosMode } from "../utils/completarTrabajoSoloFotosMode";
import {
  MOTIVOS_NOTIFICACION_MAX,
  mergeMotivosNotifCatalogStrings,
  slotsToMotivosApi,
} from "../../../utils/motivosNotificacionSlots";
import {
  mergeMotivosCompCatalogStrings,
  orderedMotivosComprobacion,
  primerMotivoComprobacionLegado,
} from "../../../utils/motivosComprobacion";
import { ReinspeccionOficioResultadoFields } from "../../../shared/reinspeccionOficio/ReinspeccionOficioResultadoFields";
import { usaInspeccionNormalReinspeccionOficio } from "../../../shared/reinspeccionOficio/usaInspeccionNormalReinspeccionOficio";
import { FONT_FAMILY_UI } from "../../../theme/typography";
import { MSG_DOMICILIO_BLOQUEADO_REINSPECCION } from "../../../shared/domicilio/domicilioEditBlockedMessages";
import {
  mostrarBloqueSolicitudCarnet,
  mostrarBloqueSubsanacionNotificacion,
} from "../utils/actaSeguimientoUi";
import { useCompletarTrabajoMediaQueues } from "../../../features/media/hooks/useMediaUploadCoordinator";
import { useRutaItemReadyArchivos } from "../../../features/media/hooks/useRutaItemReadyArchivos";
import { useMediaUploadPanelHold } from "../../../features/media/hooks/useMediaUploadPanelHold";
import { useScrollMediaUploadPanelOnUploadStart } from "../../../features/media/hooks/useScrollMediaUploadPanelOnUploadStart";
import { scheduleScrollMediaUploadPanelIntoView } from "../../../features/media/utils/scrollMediaUploadPanelIntoView";
import { notifyCompletarTrabajoPendientesRefresh } from "../utils/completarTrabajoPendientesRefresh";
import { notifyMediaUploadSessionSettled } from "../../../features/media/utils/mediaUploadSessionNotify";
import {
  applyCompletarTrabajoRecoveredUploadSuccess,
  COMPLETAR_TRABAJO_FOTOS_SUCCESS_MESSAGE,
  runCompletarTrabajoSoloEvidenciasFlow,
} from "../utils/completarTrabajoRecoveredUploadFinal";
import { isLocalCompletarTrabajoMediaQueueFinished } from "../utils/completarTrabajoEvidenciasConfirm";
import { hasIncompleteUploadInQueue } from "../../../features/media/utils/actuacionManualMediaSave";
import { patchRowSinEvidenciasPendientes } from "../utils/completarTrabajoRecoveredUploadFinal";
import {
  shouldBlockCompletarTrabajoModalClose,
  shouldConfirmPauseMediaUploadOnClose,
} from "../utils/completarTrabajoModalExitDuringUpload";
import { MediaUploadProgress } from "../../../features/media/components/MediaUploadProgress";
import { MediaUploadSection } from "../../../features/media/components/MediaUploadSection";
import { MediaUploadPanelErrorBoundary } from "../../../features/media/components/MediaUploadPanelErrorBoundary";
import { postCerrarEvidenciasConfirmadas, postFinalizarFotosPorAhora } from "../../../api/mediaApi";
import { ConfirmDialog } from "../../../ui";
import { safeFilesFromFileList } from "../../../features/media/utils/safeFileSelection";
import type { MediaArchivoListItem, RutaItemArchivosListResponse } from "../../../features/media/mediaTypes";

const modalAuxInputSx = {
  "& .MuiInputBase-input": { color: GLASS_COLORS.textPrimary },
  "& .MuiInputLabel-root": { color: GLASS_COLORS.textSecondary },
  "& .MuiOutlinedInput-notchedOutline": { borderColor: GLASS_COLORS.borderMedium },
  "& .MuiFormHelperText-root": { color: GLASS_COLORS.textMuted },
} as const;

const detalleLabelSx = {
  color: GLASS_COLORS.textPrimary,
  fontWeight: 700,
  fontFamily: FONT_FAMILY_UI,
} as const;

const detalleValueSx = {
  color: GLASS_COLORS.textSecondary,
  fontWeight: 500,
  fontFamily: FONT_FAMILY_UI,
} as const;

const labelMutedSx = {
  color: GLASS_COLORS.textMuted,
  fontFamily: FONT_FAMILY_UI,
} as const;

const modalChipSx = {
  bgcolor: `var(${V.surfacePanelSubtle})`,
  color: GLASS_COLORS.textPrimary,
  border: `1px solid ${GLASS_COLORS.borderMedium}`,
  "& .MuiChip-deleteIcon": { color: GLASS_COLORS.textSecondary },
} as const;

const modalInsetPanelSx = {
  bgcolor: `var(${V.surfacePanelSubtle})`,
} as const;

const completarAlertSx = {
  borderRadius: 2,
  "& .MuiAlert-message": { color: GLASS_COLORS.textPrimary, width: "100%" },
} as const;

const completarFotosPendientesBurbujaSx = {
  ...completarAlertSx,
  py: { xs: 0.75, sm: 1 },
  px: { xs: 1, sm: 1.5 },
  "& .MuiAlert-message": {
    color: GLASS_COLORS.textPrimary,
    width: "100%",
    fontSize: { xs: "0.8125rem", sm: "0.875rem" },
    lineHeight: 1.4,
  },
  "& .MuiAlert-icon": {
    mr: { xs: 1, sm: 1.5 },
    py: { xs: 0.5, sm: 0.75 },
  },
} as const;

const modalToggleGroupSx = {
  "& .MuiToggleButton-root": {
    flex: 1,
    textTransform: "none" as const,
    fontFamily: FONT_FAMILY_UI,
    fontSize: "0.8125rem",
    color: GLASS_COLORS.textSecondary,
    borderColor: GLASS_COLORS.borderMedium,
  },
  "& .Mui-selected": {
    bgcolor: `var(${V.actionSelected}) !important`,
    color: `${GLASS_COLORS.textPrimary} !important`,
  },
} as const;

const completarModalFormGridSx = {
  gridTemplateColumns: { md: "repeat(2, minmax(0, 1fr))" },
  alignItems: "end",
} as const;

function CompletarBloque({ title, children }: { title: string; children: ReactNode }) {
  return (
    <CrudDialogSection title={title} variant="plain">
      {children}
    </CrudDialogSection>
  );
}

function actaNumForPayload(value: string): string {
  return commitActaNumInputValue(value) ?? "";
}

function buildCompletarTrabajoValidationForm(
  resolvedRow: ICompletarTrabajoPendienteRow,
  params: {
    contraproducencia: string;
    calle: string;
    numero: string;
    rubroNombre: string;
    docNro: string;
    contribApellido: string;
    contribNombre: string;
    razonSocial: string;
    titularModo: TitularModoCompletarTrabajo;
    nombreLocal: string;
    actaInspeccion: string;
    actaNotificacion: string;
    notifMotivosSeleccion: string[];
    actaComprobacion: string;
    comprobacionMotivo: string;
    compMotivosSeleccion: string[];
    actaClausura: string;
    actaDecomiso: string;
    decomisoKilos: string;
    inspectoresList: string[];
  }
) {
  const notifSlotsPre = slotsToMotivosApi(params.notifMotivosSeleccion);
  const titular =
    params.titularModo === "persona"
      ? {
          contrib_apellido: params.contribApellido,
          contrib_nombre: params.contribNombre,
          razon_social: null as string | null,
        }
      : {
          contrib_apellido: null as string | null,
          contrib_nombre: null as string | null,
          razon_social: params.razonSocial,
        };

  return {
    contraproducencia: params.contraproducencia,
    calle: params.calle,
    numero: params.numero,
    rubro_nombre: params.rubroNombre,
    doc_nro: params.docNro,
    ...titular,
    nombre_local: params.nombreLocal,
    fecha_actuacion: resolvedRow.fecha_actuacion,
    tipo_actuacion: resolvedRow.tipo_actuacion,
    acta_inspeccion_num: params.actaInspeccion,
    acta_comprobacion_num: params.actaComprobacion,
    comprobacion_motivo: params.comprobacionMotivo,
    motivos_comprobacion: params.compMotivosSeleccion,
    acta_notificacion_num: params.actaNotificacion,
    notificacion_motivo_1: notifSlotsPre.m1,
    notificacion_motivo_2: notifSlotsPre.m2,
    notificacion_motivo_3: notifSlotsPre.m3,
    acta_clausura_num: params.actaClausura,
    acta_decomiso_num: params.actaDecomiso,
    decomiso_kilos_total:
      params.decomisoKilos === "" ? null : Number(params.decomisoKilos),
    inspector1: params.inspectoresList[0] ?? null,
    inspector2: params.inspectoresList[1] ?? null,
    inspector3: params.inspectoresList[2] ?? null,
    inspectores: params.inspectoresList,
  };
}

const ACTA_KEYS_EMPTY = {
  acta_inspeccion_num: "",
  acta_notificacion_num: "",
  notificacion_motivo_1: "",
  notificacion_motivo_2: "",
  notificacion_motivo_3: "",
  acta_comprobacion_num: "",
  comprobacion_motivo: "",
  motivos_comprobacion: [] as string[],
  acta_clausura_num: "",
  acta_decomiso_num: "",
  decomiso_kilos_total: "",
} as const;

function mergeCatalogOpts(catalog: string[], current: string | null | undefined): { value: string; label: string }[] {
  const set = new Set<string>(catalog);
  const c = (current ?? "").trim();
  if (c) set.add(c);
  return [{ value: "", label: "—" }, ...[...set].sort().map((v) => ({ value: v, label: v }))];
}

function domicilioResumen(r: ICompletarTrabajoPendienteRow): string {
  const fromApi = r.domicilio_texto?.trim();
  if (fromApi) return fromApi;
  const line = formatActuacionListDomicilioLinea(r).trim();
  return line || "—";
}

function domicilioCamposDesdeRow(row: ICompletarTrabajoPendienteRow): {
  calle: string;
  numero: string;
  numeroTipo: "NUMERO" | "ESQUINA";
} {
  const h = domicilioRowParaHidratacionCompletarTrabajo(row);
  return {
    calle: h.calle ?? "",
    numero: h.numero ?? "",
    numeroTipo: h.numero_tipo === "ESQUINA" ? "ESQUINA" : "NUMERO",
  };
}

function dedupeInspectoresPreserveOrder(names: string[]): string[] {
  const seen = new Set<string>();
  const out: string[] = [];
  for (const n of names) {
    const t = n.trim();
    if (!t || seen.has(t)) continue;
    seen.add(t);
    out.push(t);
  }
  return out;
}

/** FIX.10A: lista visible siempre se envía; `[]` solo si el usuario vació el selector. */
function resolveInspectoresExplicitos(list: string[], dirty: boolean): string[] | undefined {
  if (list.length > 0) return dedupeInspectoresPreserveOrder(list);
  if (dirty) return [];
  return undefined;
}

/**
 * Lista inicial: grupo de ruta (orden estable); si no hay, `inspectores[]` o slots 1–3 de la fila.
 */
function initialInspectoresList(
  row: ICompletarTrabajoPendienteRow,
  grupo: ICompletarTrabajoInspectorGrupo[]
): string[] {
  if (grupo.length > 0) {
    return dedupeInspectoresPreserveOrder(grupo.map((g) => (g.nombre ?? "").trim()).filter(Boolean));
  }
  if (Array.isArray(row.inspectores) && row.inspectores.length > 0) {
    return dedupeInspectoresPreserveOrder(row.inspectores.map((x) => String(x)));
  }
  return dedupeInspectoresPreserveOrder([
    (row.inspector1 ?? "").trim(),
    (row.inspector2 ?? "").trim(),
    (row.inspector3 ?? "").trim(),
  ].filter(Boolean));
}

/** Titular del domicilio: persona física (apellido + nombre) o razón social (PJ). */
type TitularModoCompletarTrabajo = "persona" | "razon_social";

const TIPO_ACTUACION_REINSPECCION_OFICIO_OPTS = tipoActuacionReinspeccionOficioOpts();

function titularModoInicialDesdeRow(r: ICompletarTrabajoPendienteRow): TitularModoCompletarTrabajo {
  const rs = (r.razon_social ?? "").trim();
  return rs ? "razon_social" : "persona";
}

type OperativoFieldSetters = {
  setCalle: (v: string) => void;
  setNumero: (v: string) => void;
  setNumeroTipo: (v: "NUMERO" | "ESQUINA") => void;
  setRubroNombre: (v: string) => void;
  setDocNro: (v: string) => void;
  setContribApellido: (v: string) => void;
  setContribNombre: (v: string) => void;
  setRazonSocial: (v: string) => void;
  setTitularModo: (v: TitularModoCompletarTrabajo) => void;
  setNombreLocal: (v: string) => void;
  setActaInspeccion: (v: string) => void;
  setChecklistEstados: (v: Record<number, ChecklistUxValue>) => void;
  setPersonasSinCarnet: (v: string) => void;
  setChecklistItemsTouched: (v: boolean) => void;
  setPersonasSinCarnetTouched: (v: boolean) => void;
  setActaNotificacion: (v: string) => void;
  setNotifMotivosSeleccion: (v: string[]) => void;
  setActaComprobacion: (v: string) => void;
  setCompMotivosSel: (v: string[]) => void;
  setActaClausura: (v: string) => void;
  setActaDecomiso: (v: string) => void;
  setDecomisoKilos: (v: string) => void;
  setCaracterPersonaAtendio: (v: CaracterPersonaAtendio | null) => void;
  setContratoResiduos: (v: boolean | null) => void;
};

function hydrateOperativoFieldsFromRow(
  row: ICompletarTrabajoPendienteRow,
  set: OperativoFieldSetters,
  catalog: IItemActaInspeccionCatalogItem[]
): void {
  const h = operativoHydrationFromRow(row, catalog);
  set.setCalle(h.calle);
  set.setNumero(h.numero);
  set.setNumeroTipo(h.numeroTipo);
  set.setRubroNombre(h.rubroNombre);
  set.setDocNro(h.docNro);
  set.setContribApellido(h.contribApellido);
  set.setContribNombre(h.contribNombre);
  set.setRazonSocial(h.razonSocial);
  set.setTitularModo(titularModoInicialDesdeRow(row));
  set.setNombreLocal(h.nombreLocal);
  set.setActaInspeccion(h.actaInspeccion);
  set.setPersonasSinCarnet(h.personasSinCarnet);
  set.setPersonasSinCarnetTouched(false);
  set.setActaNotificacion(h.actaNotificacion);
  set.setNotifMotivosSeleccion(h.notifMotivosSeleccion);
  set.setActaComprobacion(h.actaComprobacion);
  set.setCompMotivosSel(h.compMotivosSeleccion);
  set.setActaClausura(h.actaClausura);
  set.setActaDecomiso(h.actaDecomiso);
  set.setDecomisoKilos(h.decomisoKilos);
  set.setCaracterPersonaAtendio(caracterPersonaAtendioFromRow(row));
  set.setContratoResiduos(contratoResiduosFromRow(row));
}

function clearOperativoFields(set: OperativoFieldSetters): void {
  set.setCalle("");
  set.setNumero("");
  set.setNumeroTipo("NUMERO");
  set.setRubroNombre("");
  set.setDocNro("");
  set.setContribApellido("");
  set.setContribNombre("");
  set.setRazonSocial("");
  set.setTitularModo("persona");
  set.setNombreLocal("");
  set.setActaInspeccion("");
  set.setChecklistEstados({});
  set.setPersonasSinCarnet("0");
  set.setChecklistItemsTouched(false);
  set.setPersonasSinCarnetTouched(false);
  set.setActaNotificacion("");
  set.setNotifMotivosSeleccion([]);
  set.setActaComprobacion("");
  set.setCompMotivosSel([]);
  set.setActaClausura("");
  set.setActaDecomiso("");
  set.setDecomisoKilos("");
  set.setCaracterPersonaAtendio(null);
  set.setContratoResiduos(null);
}

export type CompletarTrabajoModalProps = {
  open: boolean;
  /** Fila del listado al abrir; el modal refresca con GET detalle antes de editar. */
  row: ICompletarTrabajoPendienteRow | null;
  catalogs: CompletarTrabajoCatalogs | null;
  catalogsReady: boolean;
  onClose: () => void;
  onSuccess: (rutaItemId: number) => void;
  /** SSR/tests: evita portal MUI para renderizar título y acciones en el markup. */
  disablePortal?: boolean;
};

/**
 * Cierre Completar trabajo: cabecera fija.
 * Al abrir, carga `GET /actuaciones/completar-trabajo/detalle/:ruta_item_id` para fila fresca,
 * inspectores del grupo y referencia de tipo; si falla, usa la fila del listado.
 * - `REINSPECCION_OFICIO` / ratificaciones promovidas: tipo (si aplica) + dio cumplimiento + observaciones.
 * - Resto: editables en orden cerrado, actas solo sin contraproducencia.
 */
export function CompletarTrabajoModal({
  open,
  row,
  catalogs,
  catalogsReady,
  onClose,
  onSuccess,
  disablePortal,
}: CompletarTrabajoModalProps) {
  const feedback = useAppFeedback();
  const scrollContainerRef = useCrudDialogScrollContainer();
  const cat = catalogs ?? {
    motivos: [],
    motivosComprobacion: [],
    contraproducencias: [],
    inspectores: [],
    rubros: [],
    itemsActaInspeccion: [],
  };
  const [contraproducencia, setContraproducencia] = useState("");
  const [calle, setCalle] = useState("");
  const [numero, setNumero] = useState("");
  const [numeroTipo, setNumeroTipo] = useState<"NUMERO" | "ESQUINA">("NUMERO");
  const [rubroNombre, setRubroNombre] = useState("");
  const [docNro, setDocNro] = useState("");
  const [contribApellido, setContribApellido] = useState("");
  const [contribNombre, setContribNombre] = useState("");
  const [razonSocial, setRazonSocial] = useState("");
  const [titularModo, setTitularModo] = useState<TitularModoCompletarTrabajo>("persona");
  const [nombreLocal, setNombreLocal] = useState("");
  const [actaInspeccion, setActaInspeccion] = useState("");
  const [caracterPersonaAtendio, setCaracterPersonaAtendio] = useState<CaracterPersonaAtendio | null>(
    null
  );
  const [contratoResiduos, setContratoResiduos] = useState<boolean | null>(null);
  const [checklistEstados, setChecklistEstados] = useState<Record<number, ChecklistUxValue>>({});
  const checklistEstadosRef = useRef<Record<number, ChecklistUxValue>>({});
  const checklistItemsTouchedRef = useRef(false);
  const hydratedChecklistRutaItemIdRef = useRef<number | null>(null);
  const [personasSinCarnet, setPersonasSinCarnet] = useState("0");
  const [personasSinCarnetTouched, setPersonasSinCarnetTouched] = useState(false);
  const [actaNotificacion, setActaNotificacion] = useState("");
  const [notifMotivosSeleccion, setNotifMotivosSeleccion] = useState<string[]>([]);
  const [actaComprobacion, setActaComprobacion] = useState("");
  const [compMotivosSel, setCompMotivosSel] = useState<string[]>([]);
  const [compMotivosAddInput, setCompMotivosAddInput] = useState("");
  const comprobacionMotivo = primerMotivoComprobacionLegado(compMotivosSel) ?? "";
  const [actaClausura, setActaClausura] = useState("");
  const [actaDecomiso, setActaDecomiso] = useState("");
  const [decomisoKilos, setDecomisoKilos] = useState("");
  const [tipoActuacionOficio, setTipoActuacionOficio] = useState("");
  const [resultadoCumplimientoOficio, setResultadoCumplimientoOficio] = useState("");
  const [realizoNuevaInspeccion, setRealizoNuevaInspeccion] = useState("");
  const [observacionesEjecucion, setObservacionesEjecucion] = useState("");
  const [saving, setSaving] = useState(false);
  const [faseCarga, setFaseCarga] = useState<"idle" | "activa">("idle");
  const cargaVisualActivaRef = useRef(false);
  const cargaDescartadaRef = useRef(false);
  /** Claves alineadas al payload / errores 422 del backend (pydantic field names). */
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});

  /** Fila efectiva tras GET detalle (o fallback a `row` si el GET falla). */
  const [resolvedRow, setResolvedRow] = useState<ICompletarTrabajoPendienteRow | null>(null);
  const mediaAnchorRow = resolvedRow ?? row;
  const openedRutaItemId =
    open && mediaAnchorRow != null ? mediaAnchorRow.ruta_item_id ?? null : null;
  const mediaQueues = useCompletarTrabajoMediaQueues(openedRutaItemId);
  const mediaSessionActive = mediaQueues.session.active;
  const mediaProgressItems = mediaSessionActive
    ? mediaQueues.session.items.length > 0
      ? mediaQueues.session.items
      : mediaQueues.allItems
    : mediaQueues.allItems;
  const { visible: mediaProgressVisible, clearHold: clearMediaUploadPanelHold } =
    useMediaUploadPanelHold(mediaSessionActive, mediaProgressItems);
  const autoCloseAfterUploadRef = useRef<string | null>(null);
  const beginCargaVisual = useCallback(() => {
    if (cargaVisualActivaRef.current) return;
    cargaDescartadaRef.current = false;
    cargaVisualActivaRef.current = true;
    setFaseCarga("activa");
    beginCompletarTrabajoCargaBannerHold();
  }, []);
  const endCargaVisual = useCallback(() => {
    if (!cargaVisualActivaRef.current) return;
    cargaVisualActivaRef.current = false;
    setFaseCarga("idle");
    endCompletarTrabajoCargaBannerHold();
    notifyMediaUploadSessionSettled();
  }, []);
  const descartarCargaVisual = useCallback(() => {
    cargaDescartadaRef.current = true;
    endCargaVisual();
  }, [endCargaVisual]);
  const visitaTuvoSeleccionRef = useRef(false);
  const cierreExplicitoGenRef = useRef<number | null>(null);
  const ultimoCierreAutomaticoRef = useRef<CierreAutomaticoEstado>("no_aplica");
  const mediaUploadProgressPanelRef = useRef<HTMLElement | null>(null);
  const scrollToMediaUploadPanel = useCallback(() => {
    scheduleScrollMediaUploadPanelIntoView(
      mediaUploadProgressPanelRef.current,
      scrollContainerRef?.current ?? null
    );
  }, [scrollContainerRef]);
  useScrollMediaUploadPanelOnUploadStart(
    mediaSessionActive,
    mediaProgressVisible,
    mediaUploadProgressPanelRef,
    scrollContainerRef
  );
  const readyArchivos = useRutaItemReadyArchivos(openedRutaItemId, Boolean(open && openedRutaItemId != null));
  const [mediaSelectionError, setMediaSelectionError] = useState<string | null>(null);
  const [emptyQueueHint, setEmptyQueueHint] = useState<string | null>(null);
  const [finalizeConfirmOpen, setFinalizeConfirmOpen] = useState(false);
  const [uploadExitConfirmOpen, setUploadExitConfirmOpen] = useState(false);
  const [cierreExplicitoOpen, setCierreExplicitoOpen] = useState(false);
  const [cierreExplicitoLoading, setCierreExplicitoLoading] = useState(false);
  const [finalizingPorAhora, setFinalizingPorAhora] = useState(false);
  const [detalleLoading, setDetalleLoading] = useState(false);
  const [detalleError, setDetalleError] = useState<string | null>(null);
  const [inspectoresGrupo, setInspectoresGrupo] = useState<ICompletarTrabajoInspectorGrupo[]>([]);
  const [tipoActuacionEsperadoRef, setTipoActuacionEsperadoRef] = useState<string | null>(null);
  const [uiPolicy, setUiPolicy] = useState<ICompletarTrabajoUiPolicy | null>(null);
  const [solicitaCarnetManipulador, setSolicitaCarnetManipulador] = useState<"" | "si" | "no">("");
  const [telefonoSolicitudCarnet, setTelefonoSolicitudCarnet] = useState("");
  const [faltasNotificacionSubsanadas, setFaltasNotificacionSubsanadas] = useState<"" | "si" | "no">(
    ""
  );

  const [inspectoresList, setInspectoresList] = useState<string[]>([]);
  const [inspectoresDirty, setInspectoresDirty] = useState(false);
  /** Búsqueda en Autocompletes de agregar ítem; se limpia tras cada selección. */
  const [inspectoresAddInput, setInspectoresAddInput] = useState("");
  const [notifMotivosAddInput, setNotifMotivosAddInput] = useState("");
  const baselineInspectoresRef = useRef<string[]>([]);
  const cierreIdempotencyKeyRef = useRef<string>("");

  const clearFe = useCallback((apiField: string) => {
    setFieldErrors((prev) => {
      if (!(apiField in prev)) return prev;
      const next = { ...prev };
      delete next[apiField];
      return next;
    });
  }, []);

  const buildOperativoSetters = useCallback((): OperativoFieldSetters => {
    return {
      setCalle,
      setNumero,
      setNumeroTipo,
      setRubroNombre,
      setDocNro,
      setContribApellido,
      setContribNombre,
      setRazonSocial,
      setTitularModo,
      setNombreLocal,
      setActaInspeccion,
      setChecklistEstados: (v) => {
        checklistEstadosRef.current = v;
        setChecklistEstados(v);
      },
      setPersonasSinCarnet,
      setChecklistItemsTouched: (v) => {
        checklistItemsTouchedRef.current = v;
      },
      setPersonasSinCarnetTouched,
      setActaNotificacion,
      setNotifMotivosSeleccion,
      setActaComprobacion,
      setCompMotivosSel,
      setActaClausura,
      setActaDecomiso,
      setDecomisoKilos,
      setCaracterPersonaAtendio,
      setContratoResiduos,
    };
  }, []);

  useEffect(() => {
    if (!open || Object.keys(fieldErrors).length === 0) return;
    scrollActuacionFormToFirstFieldError(scrollContainerRef?.current ?? null, fieldErrors);
  }, [open, fieldErrors, scrollContainerRef]);

  useEffect(() => {
    if (!open || !row) {
      setResolvedRow(null);
      setDetalleLoading(false);
      setDetalleError(null);
      setInspectoresGrupo([]);
      setTipoActuacionEsperadoRef(null);
      setUiPolicy(null);
      setSolicitaCarnetManipulador("");
      setTelefonoSolicitudCarnet("");
      setFaltasNotificacionSubsanadas("");
      return;
    }
    cierreIdempotencyKeyRef.current = newCompletarTrabajoCierreIdempotencyKey();
    let cancelled = false;
    setResolvedRow(null);
    setDetalleLoading(true);
    setDetalleError(null);
    setInspectoresGrupo([]);
    setTipoActuacionEsperadoRef(null);
    setUiPolicy(null);

    getCompletarTrabajoDetalle(row.ruta_item_id)
      .then((d) => {
        if (cancelled) return;
        setResolvedRow(d.row);
        setInspectoresGrupo(d.inspectores_grupo ?? []);
        setTipoActuacionEsperadoRef(d.tipo_actuacion_esperado ?? d.row.tipo_actuacion_esperado ?? null);
        setUiPolicy(d.ui_policy ?? null);
        setDetalleLoading(false);
      })
      .catch((e) => {
        if (cancelled) return;
        setResolvedRow(row);
        setInspectoresGrupo([]);
        setTipoActuacionEsperadoRef(row.tipo_actuacion_esperado ?? null);
        setDetalleError(formatCompletarTrabajoApiError(e));
        setDetalleLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [open, row]);

  useEffect(() => {
    if (!open || !resolvedRow) return;
    const initial = initialInspectoresList(resolvedRow, inspectoresGrupo);
    setInspectoresList(initial);
    setInspectoresDirty(false);
    baselineInspectoresRef.current = initial;

    setFieldErrors({});
    const operativoSetters = buildOperativoSetters();
    if (esFlujoCierreOficio(resolvedRow.tipo_iniciador)) {
      const fijo = tipoActuacionFijoDesdeIniciadorOficio(resolvedRow.tipo_iniciador);
      const fromRow = tipoActuacionInicialReinspeccionOficio(resolvedRow.tipo_actuacion);
      const fromEsperado = tipoActuacionInicialReinspeccionOficio(
        resolvedRow.tipo_actuacion_esperado ?? tipoActuacionEsperadoRef
      );
      const tipoIni = fijo || fromRow || fromEsperado;
      setTipoActuacionOficio(tipoIni);
      setResultadoCumplimientoOficio(resolveCumplimientoUiFromPersisted(resolvedRow));
      setRealizoNuevaInspeccion("");
      setContraproducencia(resolvedRow.contraproducencia ?? "");
      setObservacionesEjecucion(resolvedRow.observaciones_ejecucion ?? "");
      setInspectoresAddInput("");
      setNotifMotivosAddInput("");
      if (esFlujoVerificarInformar(resolvedRow.tipo_iniciador, tipoIni)) {
        hydrateOperativoFieldsFromRow(resolvedRow, operativoSetters, catalogs?.itemsActaInspeccion ?? []);
      } else {
        clearOperativoFields(operativoSetters);
      }
      return;
    }
    if (esVerificarInformarOficio(resolvedRow.tipo_iniciador)) {
      setTipoActuacionOficio(TIPO_ACTUACION_VERIFICAR_INFORMAR);
      setResultadoCumplimientoOficio("");
      setRealizoNuevaInspeccion("");
      setContraproducencia(resolvedRow.contraproducencia ?? "");
      setObservacionesEjecucion(resolvedRow.observaciones_ejecucion ?? "");
      hydrateOperativoFieldsFromRow(resolvedRow, operativoSetters, catalogs?.itemsActaInspeccion ?? []);
      setInspectoresAddInput("");
      setNotifMotivosAddInput("");
      setCompMotivosAddInput("");
      return;
    }
    if (resolvedRow.tipo_iniciador === "REINSPECCION_NOTIFICACION") {
      setResultadoCumplimientoOficio("");
      setContraproducencia(resolvedRow.contraproducencia ?? "");
      setObservacionesEjecucion(resolvedRow.observaciones_ejecucion ?? "");
      const pre = prefillOperativoReinspeccionNotificacion(resolvedRow);
      const dom = domicilioCamposDesdeRow(resolvedRow);
      setCalle(dom.calle);
      setNumero(dom.numero);
      setNumeroTipo(dom.numeroTipo);
      setRubroNombre(pre.rubroNombre);
      setDocNro(pre.docNro);
      setContribApellido(pre.contribApellido);
      setContribNombre(pre.contribNombre);
      setRazonSocial(pre.razonSocial);
      setTitularModo(titularModoInicialDesdeRow(resolvedRow));
      setNombreLocal(pre.nombreLocal);
      setActaInspeccion(pre.actaInspeccion);
      setActaNotificacion(pre.actaNotificacion);
      setNotifMotivosSeleccion(pre.notifMotivosSeleccion);
      setActaComprobacion(pre.actaComprobacion);
      setCompMotivosSel(pre.compMotivosSeleccion);
      setActaClausura(pre.actaClausura);
      setActaDecomiso(pre.actaDecomiso);
      setDecomisoKilos(pre.decomisoKilos);
      setInspectoresAddInput("");
      setNotifMotivosAddInput("");
      setCompMotivosAddInput("");
      return;
    }
    setResultadoCumplimientoOficio("");
    setObservacionesEjecucion(resolvedRow.observaciones_ejecucion ?? "");
    setContraproducencia(resolvedRow.contraproducencia ?? "");
    hydrateOperativoFieldsFromRow(resolvedRow, operativoSetters, catalogs?.itemsActaInspeccion ?? []);
    setInspectoresAddInput("");
    setNotifMotivosAddInput("");
    setCompMotivosAddInput("");
  }, [open, resolvedRow, inspectoresGrupo, tipoActuacionEsperadoRef, buildOperativoSetters]);

  useEffect(() => {
    if (!open || !resolvedRow) {
      if (!open) {
        hydratedChecklistRutaItemIdRef.current = null;
        checklistItemsTouchedRef.current = false;
        checklistEstadosRef.current = {};
      }
      return;
    }
    const catalog = catalogs?.itemsActaInspeccion ?? [];
    const plan = planChecklistHydration({
      open: true,
      actId: resolvedRow.ruta_item_id,
      hydratedActId: hydratedChecklistRutaItemIdRef.current,
      touched: checklistItemsTouchedRef.current,
      catalogLength: catalog.length,
    });
    if (plan === "skip" || plan === "close") return;
    const estados = estadosMapFromRow(resolvedRow, catalog);
    if (plan === "act_change") {
      checklistItemsTouchedRef.current = false;
      hydratedChecklistRutaItemIdRef.current = resolvedRow.ruta_item_id;
      checklistEstadosRef.current = estados;
      setChecklistEstados(estados);
      return;
    }
    if (plan === "catalog_late") {
      checklistEstadosRef.current = estados;
      setChecklistEstados(estados);
    }
  }, [
    open,
    resolvedRow,
    resolvedRow?.ruta_item_id,
    resolvedRow?.items_acta_inspeccion,
    catalogs?.itemsActaInspeccion,
  ]);

  useEffect(() => {
    if (open) return;
    const operativoSetters = buildOperativoSetters();
    setContraproducencia("");
    clearOperativoFields(operativoSetters);
    setTipoActuacionOficio("");
    setResultadoCumplimientoOficio("");
    setRealizoNuevaInspeccion("");
    setObservacionesEjecucion("");
    setFieldErrors({});
    setInspectoresList([]);
    setInspectoresDirty(false);
    setInspectoresAddInput("");
    setNotifMotivosAddInput("");
    baselineInspectoresRef.current = [];
    hydratedChecklistRutaItemIdRef.current = null;
    checklistItemsTouchedRef.current = false;
    checklistEstadosRef.current = {};
  }, [open, buildOperativoSetters]);

  const fe = useCallback((apiField: string) => fieldErrors[apiField], [fieldErrors]);

  const contraHint = useMemo(() => getContraproducenciaUxHint(contraproducencia), [contraproducencia]);
  const visitaRealizada = !contraproducencia.trim();
  const esNoPermiteInspeccion = esNoPermiteInspeccionContraproducencia(contraproducencia);
  const displayRow = resolvedRow ?? row;
  const soloEvidenciasUi = isCompletarTrabajoSoloFotosMode(uiPolicy, resolvedRow);
  const seleccionActualIncompleta = hasIncompleteUploadInQueue(mediaQueues.allItems);
  const presentacionCarga = presentarCargaCompletarTrabajo({
    fase: faseCarga,
    sessionActive: mediaSessionActive,
    queueIncomplete: seleccionActualIncompleta,
    soloEvidencias: soloEvidenciasUi,
  });
  const hayCargaAnteriorInciertaFotos =
    (resolvedRow?.media_resumen?.evidencias_pendientes_total ?? 0) > 0;
  const textoBurbujaFotosPendientes =
    soloEvidenciasUi && !presentacionCarga.ocultarModoPendiente
      ? textoBurbujaFotosPendientesModal({
          mostrarMiniaturas: !readyArchivos.loading && !readyArchivos.error,
          hayCargaAnteriorIncierta: hayCargaAnteriorInciertaFotos,
        })
      : null;

  const notifyMediaQuotaAdd = useCallback(
    (result: MediaQuotaAddResult) => {
      if (result.added > 0 && result.skipped > 0) {
        feedback.info(
          `Se agregaron ${result.added} fotos. El cupo de esta categoría está completo.`
        );
      } else if (result.added === 0 && result.skipped > 0) {
        feedback.warning("El cupo de esta categoría está completo.");
      }
    },
    [feedback]
  );

  const serverReadyForCategoria = useCallback(
    (key: "foto_acta" | "foto_documentacion_local" | "foto_inspeccion") => {
      const fromApi = readyArchivos.data?.[key]?.length;
      if (typeof fromApi === "number") return fromApi;
      return resolvedRow?.media_resumen?.[key]?.ready ?? 0;
    },
    [readyArchivos.data, resolvedRow?.media_resumen]
  );

  const readyItemsForCategoria = useCallback(
    (key: keyof RutaItemArchivosListResponse): MediaArchivoListItem[] =>
      readyArchivos.data?.[key] ?? [],
    [readyArchivos.data]
  );

  const readyGalleryStatus = readyArchivos.loading
    ? "loading"
    : readyArchivos.error
      ? "error"
      : "ready";

  const handleSafeAddMediaFiles = useCallback(
    (
      addFn: (files: FileList | File[], serverCount: number) => MediaQuotaAddResult,
      serverKey: "foto_acta" | "foto_documentacion_local" | "foto_inspeccion",
      files: FileList | File[]
    ) => {
      const fileList = Array.isArray(files) ? files : safeFilesFromFileList(files);
      if (fileList.length === 0) {
        return;
      }
      if (openedRutaItemId == null) {
        setMediaSelectionError(
          "No se pudo asociar la cola de fotos a este trabajo. Cerrá y volvé a abrir el modal."
        );
        return;
      }
      try {
        setMediaSelectionError(null);
        setEmptyQueueHint(null);
        const result = addFn(fileList, serverReadyForCategoria(serverKey));
        if (result.added > 0) visitaTuvoSeleccionRef.current = true;
        notifyMediaQuotaAdd(result);
      } catch (err) {
        console.error("Error al seleccionar fotos:", err);
        setMediaSelectionError(
          "No se pudieron agregar las fotos seleccionadas. Las fotos ya cargadas se mantienen; intentá de nuevo."
        );
      }
    },
    [openedRutaItemId, notifyMediaQuotaAdd, serverReadyForCategoria]
  );

  const applyCierreConfirmado = useCallback((item: ICompletarTrabajoPendienteRow) => {
    if (mediaQueues.hasPendingUpload) beginCargaVisual();
    setResolvedRow(item);
    setUiPolicy((prev) => ({
      ...(prev ?? {
        recurso_logico: "actuacion",
        ancla_operativa: "ruta_item_id",
        orden_trabajo_y_fecha_readonly: true,
        inspectores_readonly: true,
        previas_visible: false,
        post_cierre: "",
      }),
      solo_evidencias_pendientes: true,
      cierre_alfanumerico_readonly: true,
    }));
  }, [beginCargaVisual, mediaQueues.hasPendingUpload]);

  const applyRecoveryDetalle = useCallback(
    (det: import("../../../api/completarTrabajoApi").ICompletarTrabajoDetalleResponse) => {
      setResolvedRow(det.row);
      setUiPolicy(det.ui_policy);
      void readyArchivos.reload();
      setMediaSelectionError(null);
    },
    [readyArchivos]
  );
  const tipoActuacionOficioEfectivo = useMemo(() => {
    const fromState = tipoActuacionOficio.trim();
    const fromRow = tipoActuacionInicialReinspeccionOficio(displayRow?.tipo_actuacion);
    const fromEsperado = tipoActuacionInicialReinspeccionOficio(
      displayRow?.tipo_actuacion_esperado ?? tipoActuacionEsperadoRef
    );
    const fijo = tipoActuacionFijoDesdeIniciadorOficio(displayRow?.tipo_iniciador);
    const merged = fijo || fromState || fromRow || fromEsperado || null;
    return tipoActuacionEfectivoOficio(displayRow?.tipo_iniciador, merged);
  }, [
    displayRow?.tipo_iniciador,
    displayRow?.tipo_actuacion,
    displayRow?.tipo_actuacion_esperado,
    tipoActuacionOficio,
    tipoActuacionEsperadoRef,
  ]);
  const esFlujoVerificarInformarUi = esFlujoVerificarInformar(
    displayRow?.tipo_iniciador,
    tipoActuacionOficioEfectivo
  );
  const esFlujoCumplimientoRatificacionUi = esFlujoCumplimientoRatificacion(
    displayRow?.tipo_iniciador,
    tipoActuacionOficioEfectivo
  );
  const esReinspeccionOficioGenericoUi = esReinspeccionOficioGenerico(displayRow?.tipo_iniciador);
  const esReinspeccionOficioPendienteSubtipoUi = esReinspeccionOficioPendienteSubtipo(
    displayRow?.tipo_iniciador,
    tipoActuacionOficioEfectivo
  );
  const esReinspeccionNotificacion = displayRow?.tipo_iniciador === "REINSPECCION_NOTIFICACION";
  const notificacionOrigenTexto = formatNotificacionOrigenReadonly(displayRow);
  const bloqueSolicitudCarnetVisible =
    visitaRealizada && mostrarBloqueSolicitudCarnet(uiPolicy);
  const bloqueSubsanacionVisible =
    visitaRealizada && mostrarBloqueSubsanacionNotificacion(uiPolicy);
  const verificarMuestraInspeccionNormal =
    esFlujoVerificarInformarUi &&
    usaInspeccionNormalReinspeccionOficio(
      tipoActuacionOficioEfectivo ?? "",
      realizoNuevaInspeccion === "si"
        ? "SI_INSPECCION"
        : realizoNuevaInspeccion === "no"
          ? "NO_INSPECCION"
          : ""
    );
  const verificarSinInspeccionNormal =
    esFlujoVerificarInformarUi && realizoNuevaInspeccion === "no";
  const muestraFlujoInspeccionNormal =
    !esReinspeccionOficioPendienteSubtipoUi &&
    !esFlujoCumplimientoRatificacionUi &&
    (!esFlujoVerificarInformarUi || verificarMuestraInspeccionNormal);
  const identityMode = displayRow?.identity_mode ?? null;
  const showIdentityVerificarInformar = showIdentityVerificarInformarEnCompletarTrabajo(
    displayRow?.tipo_iniciador,
    {
      tipoActuacionOficio: tipoActuacionOficioEfectivo,
      realizoNuevaInspeccion,
      identityMode,
    }
  );
  const identityFieldsEditable = identityFieldsEditableEnCompletarTrabajo(identityMode);
  const showContribDomicilioEditable = showContribuyenteDomicilioEditableEnCompletarTrabajo(
    displayRow?.tipo_iniciador,
    {
      tipoActuacionOficio: tipoActuacionOficioEfectivo,
      realizoNuevaInspeccion,
      identityMode,
    }
  );
  const showDomicilioCalleNumeroEditable =
    showContribDomicilioEditable ||
    (showIdentityVerificarInformar && identityMode === "COMPLETE_EXISTING");
  const omitContribDomEnValidacion =
    esReinspeccionNotificacion ||
    esFlujoCumplimientoRatificacionUi ||
    (esFlujoVerificarInformarUi && realizoNuevaInspeccion !== "si") ||
    (showIdentityVerificarInformar && !identityFieldsEditable);
  const resultadoCumplimientoOficioUi =
    resultadoCumplimientoOficio ||
    (displayRow ? resolveCumplimientoUiFromPersisted(displayRow) : "");
  const oficioEligeContra =
    esFlujoCumplimientoRatificacionUi && resultadoCumplimientoOficioUi === UI_CONTRAPRODUCENCIA;
  const oficioNoCumple = oficioEligeContra;
  const ratificacionCumplimientoDefinido =
    esFlujoCumplimientoRatificacionUi &&
    (esResultadoOficioVisitaRealizada(resultadoCumplimientoOficioUi) ||
      resultadoCumplimientoOficioUi === UI_CONTRAPRODUCENCIA);
  const muestraBloqueFotosCompletar =
    soloEvidenciasUi ||
    muestraFlujoInspeccionNormal ||
    verificarSinInspeccionNormal ||
    ratificacionCumplimientoDefinido;
  const tipoIniciadorLabel = completarTrabajoHeaderTitulo(displayRow?.tipo_iniciador);
  const headerSubtituloBase = completarTrabajoHeaderSubtitulo(displayRow?.fecha_actuacion);
  const headerSubtitulo =
    soloEvidenciasUi && !presentacionCarga.ocultarModoPendiente
      ? "Trabajo guardado · subí las fotos que faltan"
      : headerSubtituloBase;
  const showDomicilioEnDetalle = completarTrabajoShowDomicilioEnDetalle(displayRow?.tipo_iniciador);
  useEffect(() => {
    if (!presentacionCarga.confirmar) return;
    scrollToMediaUploadPanel();
  }, [presentacionCarga.confirmar, scrollToMediaUploadPanel]);
  useEffect(() => {
    if (!open || !resolvedRow) return;
    if (!esReinspeccionOficioGenerico(resolvedRow.tipo_iniciador)) return;
    if (!esFlujoVerificarInformar(resolvedRow.tipo_iniciador, tipoActuacionOficioEfectivo)) return;
    const operativoSetters = buildOperativoSetters();
    if (realizoNuevaInspeccion === "si") {
      hydrateOperativoFieldsFromRow(resolvedRow, operativoSetters, catalogs?.itemsActaInspeccion ?? []);
      return;
    }
    if (realizoNuevaInspeccion === "no") {
      clearOperativoFields(operativoSetters);
    }
  }, [
    open,
    resolvedRow,
    resolvedRow?.ruta_item_id,
    tipoActuacionOficioEfectivo,
    realizoNuevaInspeccion,
    buildOperativoSetters,
    catalogs?.itemsActaInspeccion,
  ]);

  /** Inspectores del catálogo que aún no están en la lista (agregar). */
  const inspectoresDisponiblesParaAgregar = useMemo(() => {
    const catalog = cat.inspectores ?? [];
    const ya = new Set(inspectoresList.map((x) => x.trim()).filter(Boolean));
    return [...catalog].filter((n) => !ya.has(n)).sort((a, b) => a.localeCompare(b, "es", { sensitivity: "base" }));
  }, [cat.inspectores, inspectoresList]);

  /** Rubro actual siempre en opciones aunque el catálogo aún no incluya ese string (merge con DB). */
  const rubroSelectOptions = useMemo(
    () => mergeCatalogOpts(cat.rubros ?? [], rubroNombre),
    [cat.rubros, rubroNombre]
  );

  const handleTitularModoChange = useCallback(
    (_: MouseEvent<HTMLElement>, next: TitularModoCompletarTrabajo | null) => {
      if (next == null || next === titularModo) return;
      if (next === "razon_social") {
        setContribApellido("");
        setContribNombre("");
      } else {
        setRazonSocial("");
      }
      setTitularModo(next);
      ["contrib_apellido", "contrib_nombre", "razon_social"].forEach((k) => clearFe(k));
    },
    [titularModo, clearFe]
  );

  const contraCatalogFiltrado = useMemo(
    () =>
      filtrarContraproducenciasPorTipoIniciador(
        cat.contraproducencias ?? [],
        resolvedRow?.tipo_iniciador,
        resolvedRow?.contraproducencia,
        esFlujoCumplimientoRatificacionUi ? tipoActuacionOficioEfectivo ?? undefined : undefined
      ),
    [
      cat.contraproducencias,
      resolvedRow?.tipo_iniciador,
      resolvedRow?.contraproducencia,
      esFlujoCumplimientoRatificacionUi,
      tipoActuacionOficioEfectivo,
    ]
  );
  const contraOpts = useMemo(
    () => {
      const sinRealizadaLabel = oficioNoCumple
        ? "— Elegí contraproducencia —"
        : "Sin contraproducencia (visita realizada)";
      return [
        { value: "", label: sinRealizadaLabel },
        ...mergeCatalogOpts(contraCatalogFiltrado, resolvedRow?.contraproducencia).filter((o) => o.value !== ""),
      ];
    },
    [contraCatalogFiltrado, resolvedRow?.contraproducencia, oficioNoCumple]
  );
  const motivosNotifCatalogSorted = useMemo(
    () => mergeMotivosNotifCatalogStrings(cat.motivos ?? [], notifMotivosSeleccion),
    [cat.motivos, notifMotivosSeleccion]
  );
  const motivosDisponiblesParaAgregar = useMemo(
    () => motivosNotifCatalogSorted.filter((m) => !notifMotivosSeleccion.includes(m)),
    [motivosNotifCatalogSorted, notifMotivosSeleccion]
  );
  const motivosCompCatalogSorted = useMemo(
    () => mergeMotivosCompCatalogStrings(cat.motivosComprobacion ?? [], compMotivosSel),
    [cat.motivosComprobacion, compMotivosSel]
  );
  const motivoCompBloqueado =
    esNoPermiteInspeccion && !visitaRealizada && Boolean(String(actaComprobacion ?? "").trim());
  const motivosCompDisponiblesParaAgregar = useMemo(() => {
    let opts = motivosCompCatalogSorted.filter((m) => !compMotivosSel.includes(m));
    if (motivoCompBloqueado) {
      opts = opts.filter((m) => esMotivoComprobacionNoPermiteInspeccion(m));
    }
    return opts;
  }, [motivosCompCatalogSorted, compMotivosSel, motivoCompBloqueado]);

  const completarTrabajoMediaSaveDeps = useCallback(() => {
    if (!resolvedRow) return null;
    return {
      rutaItemId: resolvedRow.ruta_item_id,
      uploadAll: mediaQueues.uploadAll,
      getQueueItems: () => mediaQueues.getLatestQueueItems(),
      applyQueueItems: mediaQueues.syncQueueItems,
      clearUploadedFromQueue: mediaQueues.clearUploadedFromQueue,
      reloadServer: async () => {
        await readyArchivos.reload();
      },
    };
  }, [mediaQueues, readyArchivos, resolvedRow]);

  const finishCompletarTrabajoFotosSuccess = useCallback((opts?: { alreadyClosed?: boolean }) => {
    if (!resolvedRow) return;
    if (
      !puedeAnunciarExitoCargaFotos({
        estado: "cerrado",
        descartada: cargaDescartadaRef.current,
      })
    ) {
      return;
    }
    notifyMediaUploadSessionSettled();
    applyCompletarTrabajoRecoveredUploadSuccess(resolvedRow.ruta_item_id, {
      clearTransientErrors: () => {
        setEmptyQueueHint(null);
        setMediaSelectionError(null);
        setFieldErrors({});
        setDetalleError(null);
      },
      clearUploadPanelHold: () => clearMediaUploadPanelHold(),
      clearUploadState: () => mediaQueues.clearForActiveRutaItem(),
      invalidateEvidenciasPendientesLocal: () => {
        setResolvedRow((prev) => (prev ? patchRowSinEvidenciasPendientes(prev) : prev));
        setUiPolicy((prev) =>
          prev ? { ...prev, solo_evidencias_pendientes: false } : prev
        );
      },
      notifyPendientesRefresh: () => notifyCompletarTrabajoPendientesRefresh(),
      showSuccessToast: () =>
        feedback.success(
          opts?.alreadyClosed
            ? COMPLETAR_TRABAJO_CIERRE_YA_CERRADO_MESSAGE
            : COMPLETAR_TRABAJO_FOTOS_SUCCESS_MESSAGE
        ),
      removeFromList: (rutaItemId) => onSuccess(rutaItemId),
      closeModal: () => onClose(),
    });
  }, [
    clearMediaUploadPanelHold,
    feedback,
    mediaQueues,
    onClose,
    onSuccess,
    resolvedRow,
  ]);

  const aplicarCierreAutomatico = useCallback(async (): Promise<CierreAutomaticoEstado> => {
    if (!resolvedRow) return "no_aplica";
    const queue = mediaQueues.getLatestQueueItems();
    const resultado = await confirmarCierreAutomaticoTrasSeleccion({
      rutaItemId: resolvedRow.ruta_item_id,
      huboSeleccionEnEstaVisita: visitaTuvoSeleccionRef.current,
      queue,
      postCerrar: postCerrarEvidenciasConfirmadas,
    });
    ultimoCierreAutomaticoRef.current = resultado.estado;
    const paso = decidirPasoCierreTrasSeleccion({
      seleccionActualConfirmada: puedePedirCierreAutomatico({
        huboSeleccionEnEstaVisita: visitaTuvoSeleccionRef.current,
        queue,
      }),
      estadoServidor: resultado.estado,
    });
    if (paso === "confirmar_carga_anterior") {
      if (typeof resultado.evidenciasCierreGen === "number") {
        cierreExplicitoGenRef.current = resultado.evidenciasCierreGen;
        setCierreExplicitoOpen(true);
      }
    } else if (resultado.estado === "no_confirmado") {
      feedback.warning(
        "No se confirmó el cierre en el servidor. No se anuncia éxito. Reintentá para consultar de nuevo."
      );
    } else if (!visitaTuvoSeleccionRef.current && queue.length === 0) {
      setEmptyQueueHint(
        "Seleccioná las fotos que faltan. Si ya no necesitás subir más, usá Finalizar por ahora."
      );
    } else if (!puedePedirCierreAutomatico({ huboSeleccionEnEstaVisita: true, queue })) {
      feedback.info(
        "Algunas fotos de esta selección no se confirmaron. Si das por suficientes las que ya se guardaron, usá Finalizar por ahora."
      );
    }
    return resultado.estado;
  }, [feedback, mediaQueues, resolvedRow]);

  const handleSeguirRevisandoCierreExplicito = useCallback(() => {
    if (cierreExplicitoLoading) return;
    cierreExplicitoGenRef.current = null;
    setCierreExplicitoOpen(false);
  }, [cierreExplicitoLoading]);

  const handleConfirmCerrarPendienteExplicito = useCallback(async () => {
    if (!resolvedRow) return;
    const genCongelada = cierreExplicitoGenRef.current;
    if (genCongelada == null) {
      setCierreExplicitoOpen(false);
      return;
    }
    setCierreExplicitoLoading(true);
    try {
      const resultado = await confirmarCierreExplicitoPeseACargaIncompleta({
        rutaItemId: resolvedRow.ruta_item_id,
        evidenciasCierreGen: genCongelada,
        postCerrar: postCerrarEvidenciasConfirmadas,
      });
      ultimoCierreAutomaticoRef.current = resultado.estado;
      if (resultado.estado === "stale") {
        cierreExplicitoGenRef.current = null;
        setCierreExplicitoOpen(false);
        feedback.warning(COMPLETAR_TRABAJO_CIERRE_STALE_MESSAGE);
        return;
      }
      if (resultado.estado === "cerrado") {
        cierreExplicitoGenRef.current = null;
        setCierreExplicitoOpen(false);
        finishCompletarTrabajoFotosSuccess({ alreadyClosed: resultado.alreadyClosed });
        return;
      }
      feedback.warning(
        "No se confirmó el cierre en el servidor. No se anuncia éxito. Reintentá para consultar de nuevo."
      );
    } finally {
      setCierreExplicitoLoading(false);
    }
  }, [feedback, finishCompletarTrabajoFotosSuccess, resolvedRow]);

  const uploadMediaAfterCierre = useCallback(async (): Promise<boolean> => {
    if (!resolvedRow || !mediaQueues.hasPendingUpload) return true;
    beginCargaVisual();
    if (mediaQueues.getLatestQueueItems().length > 0) {
      visitaTuvoSeleccionRef.current = true;
    }
    const deps = completarTrabajoMediaSaveDeps();
    if (!deps) {
      endCargaVisual();
      return false;
    }
    scrollToMediaUploadPanel();
    await runCompletarTrabajoSoloEvidenciasFlow(deps);
    const queue = mediaQueues.getLatestQueueItems();
    if (
      !puedePedirCierreAutomatico({
        huboSeleccionEnEstaVisita: visitaTuvoSeleccionRef.current,
        queue,
      })
    ) {
      endCargaVisual();
    }
    const estado = await aplicarCierreAutomatico();
    if (estado !== "cerrado") endCargaVisual();
    return estado === "cerrado";
  }, [
    aplicarCierreAutomatico,
    beginCargaVisual,
    completarTrabajoMediaSaveDeps,
    endCargaVisual,
    mediaQueues,
    resolvedRow,
    scrollToMediaUploadPanel,
  ]);

  useEffect(() => {
    if (!open) {
      autoCloseAfterUploadRef.current = null;
      setUploadExitConfirmOpen(false);
      setCierreExplicitoOpen(false);
      setCierreExplicitoLoading(false);
      cierreExplicitoGenRef.current = null;
      descartarCargaVisual();
    }
    return () => {
      descartarCargaVisual();
    };
  }, [descartarCargaVisual, open]);

  useEffect(() => {
    if (!open || openedRutaItemId == null) {
      visitaTuvoSeleccionRef.current = false;
      ultimoCierreAutomaticoRef.current = "no_aplica";
      cierreExplicitoGenRef.current = null;
      return;
    }
    visitaTuvoSeleccionRef.current =
      getRutaItemMediaUploadSnapshot(openedRutaItemId).items.length > 0;
  }, [open, openedRutaItemId]);

  useEffect(() => {
    if (!open || !soloEvidenciasUi || mediaSessionActive || saving || !resolvedRow) return;
    if (cargaDescartadaRef.current) return;
    if (cierreExplicitoOpen || cierreExplicitoLoading) return;
    if (ultimoCierreAutomaticoRef.current === "no_confirmado") return;
    if (ultimoCierreAutomaticoRef.current === "stale") return;
    if (!visitaTuvoSeleccionRef.current) return;
    const localFinished = isLocalCompletarTrabajoMediaQueueFinished(mediaQueues.allItems);
    if (!localFinished || mediaProgressItems.length === 0) return;
    if ((mediaQueues.uploadableCount ?? 0) > 0) return;

    const rutaItemId = resolvedRow.ruta_item_id;
    const huella = `${rutaItemId}:${huellaColaConfirmada(mediaQueues.allItems)}`;
    if (autoCloseAfterUploadRef.current === huella) return;

    let cancelled = false;
    void (async () => {
      const estado = await aplicarCierreAutomatico();
      if (cancelled) return;
      if (estado === "cerrado") {
        autoCloseAfterUploadRef.current = huella;
        finishCompletarTrabajoFotosSuccess();
      } else if (estado === "rechazado_pending") {
        autoCloseAfterUploadRef.current = huella;
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [
    aplicarCierreAutomatico,
    cierreExplicitoLoading,
    cierreExplicitoOpen,
    finishCompletarTrabajoFotosSuccess,
    mediaProgressItems,
    mediaQueues.allItems,
    mediaQueues.uploadableCount,
    mediaSessionActive,
    open,
    resolvedRow,
    saving,
    soloEvidenciasUi,
  ]);

  const runCierreThenMedia = useCallback(
    async (submitCierre: () => Promise<void>) => {
      return runCompletarTrabajoFinalizeFlow({
        validate: () => ({ canSubmit: true, fieldErrors: {} }),
        submitCierre,
        hasPendingUpload: () => mediaQueues.hasPendingUpload,
        uploadPendingMedia: uploadMediaAfterCierre,
      });
    },
    [mediaQueues.hasPendingUpload, uploadMediaAfterCierre]
  );

  const submitCierreOperativo = useCallback(
    async (values: Record<string, unknown>, opts?: SubmitCompletarTrabajoCierreOptions) => {
      if (!resolvedRow) {
        throw new Error("Sin fila de trabajo para cerrar.");
      }
      if (isCompletarTrabajoSoloFotosMode(uiPolicy, resolvedRow)) {
        return;
      }
      const item = await submitCompletarTrabajoCierreFromRow(resolvedRow, values, {
        ...opts,
        idempotencyKey: cierreIdempotencyKeyRef.current,
        evidenciasPendientesAlCierre: mediaQueues.hasPendingUpload,
      });
      applyCierreConfirmado(item);
    },
    [resolvedRow, uiPolicy, mediaQueues.hasPendingUpload, applyCierreConfirmado]
  );

  const handleCierreFailed = useCallback(
    async (outcome: CompletarTrabajoFinalizeFlowOutcome, rutaItemId: number) => {
      if (isCompletarTrabajoCierreNoEnProcesoError(outcome.cierreError)) {
        const recovered = await tryRecoverCompletarTrabajoTrasErrorRed(rutaItemId, {
          onCompleto: () => finishCompletarTrabajoFotosSuccess(),
          onGuardadoFotosPendientes: (det) => {
            applyRecoveryDetalle(det);
            feedback.info(
              "El trabajo ya estaba guardado. Subí las fotos que faltan cuando tengas conexión."
            );
          },
          onNoGuardado: () => {
            /* 422 genuino EN_PROCESO: mostrar error abajo */
          },
        });
        if (recovered) return;
      }
      if (isLikelyNetworkCierreError(outcome.cierreError)) {
        const recovered = await tryRecoverCompletarTrabajoTrasErrorRed(rutaItemId, {
          onCompleto: () => {
            feedback.success("Trabajo completado correctamente.");
            mediaQueues.clearForActiveRutaItem();
            onSuccess(rutaItemId);
            onClose();
          },
          onGuardadoFotosPendientes: (det) => {
            applyRecoveryDetalle(det);
            feedback.info(
              "El trabajo quedó guardado. Subí las fotos que faltan cuando tengas conexión."
            );
          },
          onNoGuardado: () => {
            feedback.error(CIERRE_NETWORK_MESSAGE);
          },
        });
        if (recovered) return;
        feedback.error(CIERRE_NETWORK_MESSAGE);
        return;
      }
      const e = outcome.cierreError;
      if (e != null) {
        const { fieldErrors: nextFe, generalMessage, severity } =
          applyCompletarTrabajoFieldErrorsFromApi(e);
        setFieldErrors(nextFe);
        if (generalMessage) {
          feedback[severity](generalMessage);
          return;
        }
      }
      feedback.error(CIERRE_NETWORK_MESSAGE);
    },
    [
      applyRecoveryDetalle,
      feedback,
      finishCompletarTrabajoFotosSuccess,
      mediaQueues,
      onClose,
      onSuccess,
    ]
  );

  const handlePostFinalizeResult = useCallback(
    (outcome: CompletarTrabajoFinalizeFlowOutcome, rutaItemId: number) => {
      const flow = outcome.flow;
      if (flow === "cierre_failed") {
        void handleCierreFailed(outcome, rutaItemId);
        return;
      }
      if (resolvedRow?.tipo_iniciador === "REINSPECCION_NOTIFICACION") {
        emitGestionNotificacionReinspeccionRefresh();
      }
      if (flow === "success_evidencias_pendientes") {
        return;
      }
      if (ultimoCierreAutomaticoRef.current === "cerrado") {
        finishCompletarTrabajoFotosSuccess();
        return;
      }
      feedback.success("Trabajo completado correctamente.");
      mediaQueues.clearForActiveRutaItem();
      notifyCompletarTrabajoPendientesRefresh();
      onSuccess(rutaItemId);
      onClose();
    },
    [
      feedback,
      finishCompletarTrabajoFotosSuccess,
      handleCierreFailed,
      mediaQueues,
      onClose,
      onSuccess,
      resolvedRow?.tipo_iniciador,
    ]
  );

  const handleConfirmFinalizarPorAhora = useCallback(async () => {
    if (!resolvedRow || finalizingPorAhora) return;
    setFinalizingPorAhora(true);
    try {
      await postFinalizarFotosPorAhora(resolvedRow.ruta_item_id);
      mediaQueues.clearForActiveRutaItem();
      notifyMediaUploadSessionSettled();
      feedback.success(
        "Este trabajo ya no figura como pendiente de fotos. Las que se guardaron se conservan. Podés agregar otras desde Mis actuaciones → Cargar más fotos."
      );
      onSuccess(resolvedRow.ruta_item_id);
      setFinalizeConfirmOpen(false);
      onClose();
    } catch {
      feedback.error("No se pudo finalizar por ahora. Intentá de nuevo.");
    } finally {
      setFinalizingPorAhora(false);
    }
  }, [resolvedRow, finalizingPorAhora, mediaQueues, feedback, onSuccess, onClose]);

  const requestModalClose = useCallback(() => {
    if (
      shouldBlockCompletarTrabajoModalClose({
        saving,
        mediaSessionActive,
        finalizingPorAhora,
      })
    ) {
      return;
    }
    if (shouldConfirmPauseMediaUploadOnClose(mediaSessionActive)) {
      setUploadExitConfirmOpen(true);
      return;
    }
    onClose();
  }, [finalizingPorAhora, mediaSessionActive, onClose, saving]);

  const handleConfirmSalirYPausarSubida = useCallback(() => {
    setUploadExitConfirmOpen(false);
    mediaQueues.pauseActiveUpload();
    descartarCargaVisual();
    setSaving(false);
    autoCloseAfterUploadRef.current = null;
    onClose();
  }, [descartarCargaVisual, mediaQueues, onClose]);

  const handleClose = requestModalClose;

  const handleDialogClose = useCallback(
    (_event: unknown, _reason: string) => {
      requestModalClose();
    },
    [requestModalClose]
  );

  const handleSubmit = async () => {
    if (!resolvedRow || detalleLoading) return;
    setFieldErrors({});

    if (isCompletarTrabajoSoloFotosMode(uiPolicy, resolvedRow)) {
      beginCargaVisual();
      setSaving(true);
      scrollToMediaUploadPanel();
      try {
        if (mediaQueues.getLatestQueueItems().length > 0) {
          visitaTuvoSeleccionRef.current = true;
        }
        const deps = completarTrabajoMediaSaveDeps();
        if (!deps) return;
        await runCompletarTrabajoSoloEvidenciasFlow(deps);
        const queue = mediaQueues.getLatestQueueItems();
        if (
          !puedePedirCierreAutomatico({
            huboSeleccionEnEstaVisita: visitaTuvoSeleccionRef.current,
            queue,
          })
        ) {
          endCargaVisual();
        }
        const estado = await aplicarCierreAutomatico();
        if (estado === "cerrado") {
          finishCompletarTrabajoFotosSuccess();
        }
      } finally {
        endCargaVisual();
        setSaving(false);
      }
      return;
    }

    if (esFlujoCumplimientoRatificacion(resolvedRow.tipo_iniciador, tipoActuacionOficioEfectivo)) {
      const preSubmitErrors: Record<string, string> = {};
      const tipoCierre =
        tipoActuacionFijoDesdeIniciadorOficio(resolvedRow.tipo_iniciador) || tipoActuacionOficio.trim();
      if (
        !tipoCierre ||
        !(TIPO_ACTUACION_REINSPECCION_OFICIO as readonly string[]).includes(tipoCierre)
      ) {
        preSubmitErrors.tipo_actuacion = "Elegí el tipo de actuación.";
      }
      if (
        !resultadoCumplimientoOficio ||
        !resultadoOficioPermitidoParaTipo(tipoCierre, resultadoCumplimientoOficio)
      ) {
        preSubmitErrors.resultado_cumplimiento_oficio = "Seleccioná el resultado de la visita.";
      }
      const contraTrim = contraproducencia.trim();
      if (resultadoCumplimientoOficio === UI_CONTRAPRODUCENCIA) {
        if (!contraTrim) {
          preSubmitErrors.contraproducencia = "Seleccioná la contraproducencia correspondiente.";
        } else if (
          !filtrarContraproducenciasPorTipoIniciador(
            cat.contraproducencias ?? [],
            resolvedRow.tipo_iniciador,
            contraTrim,
            tipoCierre
          ).some((x) => x.trim() === contraTrim)
        ) {
          preSubmitErrors.contraproducencia = "La contraproducencia no aplica al tipo de actuación elegido.";
        }
      }
      if (Object.keys(preSubmitErrors).length > 0) {
        setFieldErrors(preSubmitErrors);
        feedback.warning(MENSAJE_VALIDACION_LOCAL);
        return;
      }
      setSaving(true);
      try {
        const flow = await runCierreThenMedia(async () => {
          const usaContraReencolado = resultadoCumplimientoOficio === UI_CONTRAPRODUCENCIA && contraTrim;
          const values: Record<string, unknown> = {
            contraproducencia: usaContraReencolado ? contraTrim : "",
            tipo_actuacion: tipoCierre,
            ...(usaContraReencolado
              ? {}
              : { resultado_cumplimiento_oficio: resultadoCumplimientoOficio }),
            observaciones_ejecucion: observacionesEjecucion.trim(),
            ...ACTA_KEYS_EMPTY,
          };
          await submitCierreOperativo(values, {
            includeTipoActuacion: true,
            omitPrecargadoPr2: false,
            inspectoresExplicitos: resolveInspectoresExplicitos(inspectoresList, inspectoresDirty),
          });
        });
        handlePostFinalizeResult(flow, resolvedRow.ruta_item_id);
      } catch (e) {
        const { fieldErrors: nextFe, generalMessage, severity } = applyCompletarTrabajoFieldErrorsFromApi(e);
        setFieldErrors(nextFe);
        if (generalMessage) feedback[severity](generalMessage);
      } finally {
        endCargaVisual();
        setSaving(false);
      }
      return;
    }

    if (esFlujoVerificarInformar(resolvedRow.tipo_iniciador, tipoActuacionOficioEfectivo)) {
      const preSubmitErrors: Record<string, string> = {};
      const tipoCierre =
        tipoActuacionFijoDesdeIniciadorOficio(resolvedRow.tipo_iniciador) ||
        tipoActuacionOficio.trim() ||
        TIPO_ACTUACION_VERIFICAR_INFORMAR;
      if (!realizoNuevaInspeccion || !["si", "no"].includes(realizoNuevaInspeccion)) {
        preSubmitErrors.realizo_nueva_inspeccion = "Indicá si realizó nueva inspección.";
      }
      if (Object.keys(preSubmitErrors).length > 0) {
        setFieldErrors(preSubmitErrors);
        feedback.warning(MENSAJE_VALIDACION_LOCAL);
        return;
      }

      if (realizoNuevaInspeccion === "no") {
        setSaving(true);
        try {
          const flow = await runCierreThenMedia(async () => {
            const values: Record<string, unknown> = {
              tipo_actuacion: tipoCierre,
              realizo_nueva_inspeccion: "no",
              contraproducencia,
              observaciones_ejecucion: observacionesEjecucion.trim(),
              ...ACTA_KEYS_EMPTY,
            };
            await submitCierreOperativo(values, {
              includeTipoActuacion: true,
              omitPrecargadoPr2: false,
              incluirInspeccionNormal: false,
              inspectoresExplicitos: resolveInspectoresExplicitos(inspectoresList, inspectoresDirty),
            });
          });
          handlePostFinalizeResult(flow, resolvedRow.ruta_item_id);
        } catch (e) {
          const { fieldErrors: nextFe, generalMessage, severity } = applyCompletarTrabajoFieldErrorsFromApi(e);
          setFieldErrors(nextFe);
          if (generalMessage) feedback[severity](generalMessage);
        } finally {
          endCargaVisual();
          setSaving(false);
        }
        return;
      }

      // Sí → validación y cierre con inspección normal (continúa abajo).
    }

    if (esReinspeccionOficioPendienteSubtipo(resolvedRow.tipo_iniciador, tipoActuacionOficioEfectivo)) {
      setFieldErrors({ tipo_actuacion: "Elegí el tipo de actuación." });
      feedback.warning(MENSAJE_VALIDACION_LOCAL);
      return;
    }

    const estadosChecklistSubmit = checklistEstadosRef.current;
    const checklistTouchedSubmit = checklistItemsTouchedRef.current;

    const preValidation = mergeCompletarTrabajoSubmitValidation(
      buildCompletarTrabajoValidationForm(resolvedRow, {
        contraproducencia,
        calle,
        numero,
        rubroNombre,
        docNro,
        contribApellido,
        contribNombre,
        razonSocial,
        titularModo,
        nombreLocal,
        actaInspeccion,
        actaNotificacion,
        notifMotivosSeleccion,
        actaComprobacion,
        comprobacionMotivo,
        compMotivosSeleccion: compMotivosSel,
        actaClausura,
        actaDecomiso,
        decomisoKilos,
        inspectoresList,
      }),
      actuacionCompletarTrabajoValidationContext(
        visitaRealizada,
        esReinspeccionNotificacion,
        omitContribDomEnValidacion
      ),
      {
        uiPolicy,
        visitaRealizada,
        actaInspeccion,
        solicitaCarnetManipulador,
        telefonoSolicitudCarnet,
        faltasNotificacionSubsanadas,
      },
      {
        requireTieneHabilitacion:
          visitaRealizada && Boolean(String(actaInspeccion ?? "").trim()),
        checklistEstados: estadosChecklistSubmit,
        checklistCatalog: cat.itemsActaInspeccion ?? [],
      }
    );
    if (!preValidation.canSubmit) {
      setFieldErrors(preValidation.fieldErrors);
      notifyActuacionFormValidationResult(preValidation, feedback);
      return;
    }
    setSaving(true);
    try {
      const titularPayload: Record<string, unknown> =
        titularModo === "persona"
          ? {
              contrib_apellido: contribApellido,
              contrib_nombre: contribNombre,
              razon_social: null,
            }
          : {
              contrib_apellido: null,
              contrib_nombre: null,
              razon_social: razonSocial,
            };

      const values: Record<string, unknown> = {
        contraproducencia,
        observaciones_ejecucion: observacionesEjecucion.trim(),
        ...ACTA_KEYS_EMPTY,
      };
      if (esFlujoVerificarInformarUi) {
        values.tipo_actuacion =
          tipoActuacionFijoDesdeIniciadorOficio(resolvedRow.tipo_iniciador) ||
          tipoActuacionOficioEfectivo ||
          TIPO_ACTUACION_VERIFICAR_INFORMAR;
        values.realizo_nueva_inspeccion = "si";
      }
      if (showDomicilioCalleNumeroEditable) {
        Object.assign(values, {
          calle,
          numero,
          numero_tipo: numeroTipo,
          nombre_local: nombreLocal,
        });
      }
      if (showIdentityVerificarInformar && identityFieldsEditable) {
        Object.assign(values, {
          rubro_nombre: rubroNombre,
          doc_nro: docNro,
          ...titularPayload,
        });
      }
      if (showContribDomicilioEditable && !showIdentityVerificarInformar) {
        Object.assign(values, {
          rubro_nombre: rubroNombre,
          doc_nro: docNro,
          ...titularPayload,
        });
      }

      const notifSlots = slotsToMotivosApi(notifMotivosSeleccion);
      if (visitaRealizada) {
        Object.assign(values, {
          acta_inspeccion_num: actaNumForPayload(actaInspeccion),
          acta_comprobacion_num: actaNumForPayload(actaComprobacion),
          comprobacion_motivo: comprobacionMotivo,
          motivos_comprobacion: orderedMotivosComprobacion(compMotivosSel),
          acta_clausura_num: actaNumForPayload(actaClausura),
          acta_decomiso_num: actaNumForPayload(actaDecomiso),
          decomiso_kilos_total: decomisoKilos,
        });
        if (!esReinspeccionNotificacion) {
          Object.assign(values, {
            acta_notificacion_num: actaNumForPayload(actaNotificacion),
            notificacion_motivo_1: notifSlots.m1,
            notificacion_motivo_2: notifSlots.m2,
            notificacion_motivo_3: notifSlots.m3,
          });
        }
        const checklistCatalogSubmit = catalogs?.itemsActaInspeccion ?? [];
        const checklistPayload = checklistWriteFromEstados(
          estadosChecklistSubmit,
          checklistCatalogSubmit
        );
        if (checklistTouchedSubmit || checklistPayload.length > 0) {
          values.items_acta_inspeccion = checklistPayload;
        }
        if (personasSinCarnetTouched && !esReinspeccionNotificacion) {
          const cantidad = parseInt(personasSinCarnet, 10);
          if (!Number.isNaN(cantidad) && cantidad >= 0) {
            values.cantidad_personas_sin_carnet_sanidad = cantidad;
          }
        }
        if (bloqueSolicitudCarnetVisible && isValidActaInspeccionNum(actaInspeccion)) {
          values.solicita_carnet_manipulador = solicitaCarnetManipulador;
          if (solicitaCarnetManipulador === "si") {
            values.telefono_contacto_solicitud_carnet = telefonoSolicitudCarnet;
          }
        }
        if (bloqueSubsanacionVisible && isValidActaInspeccionNum(actaInspeccion)) {
          values.faltas_notificacion_subsanadas = faltasNotificacionSubsanadas;
        }
        if (isValidActaInspeccionNum(actaInspeccion)) {
          values.caracter_persona_atendio = caracterPersonaAtendio;
          values.posee_contrato_retiro_residuos_solidos_urbanos = contratoResiduos;
        }
      } else if (esNoPermiteInspeccion) {
        Object.assign(values, {
          acta_comprobacion_num: actaNumForPayload(actaComprobacion),
          comprobacion_motivo: comprobacionMotivo,
          motivos_comprobacion: orderedMotivosComprobacion(compMotivosSel),
          acta_clausura_num: actaNumForPayload(actaClausura),
        });
      }

      const flow = await runCierreThenMedia(async () => {
        await submitCierreOperativo(values, {
          omitPrecargadoPr2: !esFlujoVerificarInformarUi,
          includeTipoActuacion: esFlujoVerificarInformarUi,
          inspectoresExplicitos: resolveInspectoresExplicitos(inspectoresList, inspectoresDirty),
        });
      });
      handlePostFinalizeResult(flow, resolvedRow.ruta_item_id);
    } catch (e) {
      const { fieldErrors: nextFe, generalMessage, severity } = applyCompletarTrabajoFieldErrorsFromApi(e);
      setFieldErrors(nextFe);
      if (generalMessage) feedback[severity](generalMessage);
    } finally {
      endCargaVisual();
      setSaving(false);
    }
  };

  const col = { display: "flex", flexDirection: "column" as const, gap: 1.5 };

  return (
    <>
    <CrudGlassDialog
      open={open && row != null}
      onClose={handleDialogClose}
      onCloseButtonClick={handleClose}
      maxWidth="md"
      mobileFullScreen
      disablePortal={disablePortal}
      hideBackdrop={disablePortal}
      title={
        <CrudDialogHeader
          titulo="Completar trabajo"
          subtitulo={`${tipoIniciadorLabel} · ${headerSubtitulo}`}
          reference={formatCrudDialogOtReference((resolvedRow ?? row)?.orden_trabajo_numero)}
          referenceProminent
        />
      }
      actions={
        <CrudDialogActions
          mode="edit"
          onSave={() => {
            if (
              soloEvidenciasUi ||
              mediaQueues.hasPendingUpload ||
              mediaQueues.hasRetryableUpload ||
              seleccionActualIncompleta
            ) {
              scrollToMediaUploadPanel();
            }
            void handleSubmit();
          }}
          loading={saving || finalizingPorAhora}
          saveDisabled={
            soloEvidenciasUi && !seleccionActualIncompleta && !mediaQueues.session.active
          }
          saveLabel={
            presentacionCarga.aviso === "confirmando"
              ? "Confirmando…"
              : presentacionCarga.ocultarModoPendiente &&
                  (mediaSessionActive || presentacionCarga.aviso === "subiendo")
                ? "Subiendo fotos…"
                : soloEvidenciasUi
                  ? seleccionActualIncompleta
                    ? "CONTINUAR SUBIDA"
                    : "SUBIR FOTOS PENDIENTES"
                  : saving && !mediaQueues.session.active
                    ? "Guardando trabajo…"
                    : mediaQueues.hasPendingUpload
                      ? "Guardar trabajo y subir fotos"
                      : "Guardar trabajo"
          }
          extraActions={
            soloEvidenciasUi &&
            !mediaQueues.session.active &&
            !presentacionCarga.ocultarModoPendiente ? (
              <AppButton
                dsVariant="ghost"
                dsSize="sm"
                onClick={() => setFinalizeConfirmOpen(true)}
                disabled={saving || finalizingPorAhora}
              >
                FINALIZAR POR AHORA
              </AppButton>
            ) : null
          }
        />
      }
    >
      <Stack spacing={DOC_MODAL_BLOCK_STACK_SPACING} ref={scrollContainerRef}>
      <MediaUploadProgress
        ref={mediaUploadProgressPanelRef}
        open={
          mediaProgressVisible ||
          presentacionCarga.confirmar ||
          presentacionCarga.aviso === "subiendo"
        }
        sessionActive={mediaSessionActive}
        confirming={presentacionCarga.confirmar}
        globalPct={mediaQueues.session.globalPct}
        items={mediaProgressItems}
        counterSuffix=" de esta selección"
      />
      {row && detalleLoading && !resolvedRow && (
        <Box sx={{ display: "flex", flexDirection: "column", alignItems: "stretch", gap: 2 }}>
          <LinearProgress sx={{ borderRadius: 1 }} />
          <Box sx={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 1.5, py: 2 }}>
            <CircularProgress size={32} sx={{ color: GLASS_COLORS.textSecondary }} />
            <Typography variant="caption" sx={{ color: GLASS_COLORS.textMuted, textAlign: "center" }}>
              Cargando detalle del trabajo…
            </Typography>
          </Box>
        </Box>
      )}

      {detalleError && resolvedRow && (
        <Alert severity="warning" sx={completarAlertSx}>
          <Typography variant="body2" sx={{ mb: 0.5 }}>
            No se pudo cargar el detalle actualizado del servidor.
          </Typography>
          <Typography variant="body2" sx={{ whiteSpace: "pre-line", opacity: 0.95 }}>
            {detalleError}
          </Typography>
          <Typography variant="caption" sx={{ display: "block", mt: 1, opacity: 0.9 }}>
            Se muestran los datos del listado. Podés intentar cerrar y volver a abrir, o continuar si coinciden con lo
            que ves en terreno.
          </Typography>
        </Alert>
      )}

      {displayRow && (
        <CompletarBloque title="Contexto del trabajo">
        <Box
          sx={{
            ...col,
            p: 1.5,
            borderRadius: 2,
            ...modalInsetPanelSx,
            fontFamily: FONT_FAMILY_UI,
          }}
        >
          <Typography variant="subtitle2" sx={{ ...detalleLabelSx, mb: 0.25 }}>
            Detalle
          </Typography>
          <Typography variant="body2" sx={detalleValueSx}>
            <Box component="span" sx={detalleLabelSx}>
              Grupo:{" "}
            </Box>
            {displayRow.grupo_nombre?.trim() || "—"}
          </Typography>
          <Typography variant="body2" sx={detalleValueSx}>
            <Box component="span" sx={detalleLabelSx}>
              Orden de trabajo:{" "}
            </Box>
            {displayRow.orden_trabajo_numero ?? "—"}
          </Typography>
          {showDomicilioEnDetalle ? (
            <Typography variant="body2" sx={detalleValueSx}>
              <Box component="span" sx={detalleLabelSx}>
                Domicilio actual:{" "}
              </Box>
              {domicilioResumen(displayRow)}
            </Typography>
          ) : null}
        </Box>
        </CompletarBloque>
      )}

      {displayRow && !detalleLoading && !soloEvidenciasUi && (
        <CompletarBloque title="Datos generales">
        <Box sx={{ ...col, width: "100%" }}>
          <Typography variant="caption" sx={{ ...labelMutedSx, display: "block" }}>
            Inspectores
          </Typography>
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, alignItems: "center" }}>
            {inspectoresList.length === 0 ? (
              <Typography variant="body2" sx={{ color: GLASS_COLORS.textMuted }}>
                —
              </Typography>
            ) : (
              inspectoresList.map((name, idx) => (
                <Chip
                  key={`${idx}-${name}`}
                  label={name}
                  size="small"
                  onDelete={() => {
                    setInspectoresList((prev) => prev.filter((_, i) => i !== idx));
                    setInspectoresDirty(true);
                    clearFe("inspectores");
                  }}
                  sx={modalChipSx}
                />
              ))
            )}
          </Box>
          <Autocomplete
            size="small"
            options={inspectoresDisponiblesParaAgregar}
            value={null}
            inputValue={inspectoresAddInput}
            onInputChange={(_, newInput, reason) => {
              if (reason === "input") setInspectoresAddInput(newInput);
              else if (reason === "clear" || reason === "reset") setInspectoresAddInput("");
            }}
            onChange={(_, value) => {
              if (value && !inspectoresList.includes(value)) {
                setInspectoresList((prev) => [...prev, value]);
                setInspectoresDirty(true);
                clearFe("inspectores");
                setInspectoresAddInput("");
              }
            }}
            disabled={!catalogsReady || inspectoresDisponiblesParaAgregar.length === 0}
            renderInput={(params) => (
              <TextField
                {...params}
                label="Agregar inspector"
                placeholder={catalogsReady ? "Catálogo" : "…"}
                sx={modalAuxInputSx}
                error={Boolean(fe("inspectores"))}
                helperText={fe("inspectores") || undefined}
              />
            )}
          />
        </Box>
        </CompletarBloque>
      )}

      {displayRow && !soloEvidenciasUi && esReinspeccionOficioGenericoUi && (
        <CompletarBloque title="Cierre por oficio">
        <Box sx={col}>
          <AppSelect
            appearance="glass"
            label="Tipo de actuación"
            value={tipoActuacionOficio}
            onChange={(e) => {
              const next = e.target.value as string;
              setTipoActuacionOficio(next);
              setResultadoCumplimientoOficio("");
              setRealizoNuevaInspeccion("");
              if (contraproducencia.trim() && resolvedRow) {
                const validas = filtrarContraproducenciasPorTipoIniciador(
                  cat.contraproducencias ?? [],
                  resolvedRow.tipo_iniciador,
                  contraproducencia,
                  next
                );
                if (!validas.some((x) => x.trim() === contraproducencia.trim())) {
                  setContraproducencia("");
                }
              }
              clearFe("tipo_actuacion");
              clearFe("resultado_cumplimiento_oficio");
              clearFe("realizo_nueva_inspeccion");
            }}
            fullWidth
            options={TIPO_ACTUACION_REINSPECCION_OFICIO_OPTS}
            error={Boolean(fe("tipo_actuacion"))}
            helperText={fe("tipo_actuacion") || "Obligatorio."}
          />
        </Box>
        </CompletarBloque>
      )}

      {displayRow && !soloEvidenciasUi && esFlujoCumplimientoRatificacionUi && (
        <CompletarBloque title={esRatificacionOficio(displayRow.tipo_iniciador) ? "Cierre de ratificación" : "Cierre por oficio"}>
        <Box sx={col}>
          <AppSelect
            appearance="glass"
            label="¿Dio cumplimiento?"
            value={resultadoCumplimientoOficio}
            onChange={(e) => {
              const next = e.target.value as string;
              setResultadoCumplimientoOficio(next);
              if (next !== UI_CONTRAPRODUCENCIA) {
                setContraproducencia("");
                clearFe("contraproducencia");
              }
              clearFe("resultado_cumplimiento_oficio");
            }}
            fullWidth
            options={oficioResultadoPrincipalOpts(
              tipoActuacionOficioEfectivo,
              displayRow?.resultado_cumplimiento_oficio
            )}
            error={Boolean(fe("resultado_cumplimiento_oficio"))}
            helperText={
              fe("resultado_cumplimiento_oficio") ||
              "El Sí cierra y cuenta como ratificación. Los No principales son visita realizada; «trámites» deja el oficio pendiente. Las demás contraproducencias conservan su regla."
            }
          />
          {oficioEligeContra && (
            <>
              <AppSelect
                appearance="glass"
                label="Contraproducencia"
                value={contraproducencia}
                onChange={(e) => {
                  setContraproducencia(e.target.value as string);
                  clearFe("contraproducencia");
                }}
                fullWidth
                disabled={!catalogsReady}
                options={contraOpts}
                error={Boolean(fe("contraproducencia"))}
                helperText={
                  fe("contraproducencia") ||
                  "Obligatoria. Cada contraproducencia aplica su regla (reingreso, cierre o no existe local)."
                }
              />
              {contraHint === "reingreso_prioridad_alta" && (
                <Alert severity="info" sx={completarAlertSx}>
                  <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
                    Reingreso a pendientes
                  </Typography>
                  <Typography variant="body2">
                    El trabajo vuelve a <strong>pendientes</strong> con prioridad alta para una nueva visita.
                  </Typography>
                </Alert>
              )}
            </>
          )}
          <AppTextField
            appearance="glass"
            label="Observaciones de ejecución (opcional)"
            value={observacionesEjecucion}
            onChange={(e) => {
              setObservacionesEjecucion(e.target.value);
              clearFe("observaciones_ejecucion");
            }}
            fullWidth
            multiline
            minRows={2}
            inputProps={{ maxLength: 4000 }}
            error={Boolean(fe("observaciones_ejecucion"))}
            helperText={fe("observaciones_ejecucion") || undefined}
          />
        </Box>
        </CompletarBloque>
      )}

      {displayRow && !soloEvidenciasUi && esFlujoVerificarInformarUi && (
        <CompletarBloque title="Verificar e informar">
        <Box sx={col}>
          <ReinspeccionOficioResultadoFields
            esRatificacion={false}
            esVerificar
            cumplimientoUi=""
            onCumplimientoUiChange={() => {}}
            contraproducencia={contraproducencia}
            onContraproducenciaChange={() => {}}
            contraOptions={[]}
            realizoNuevaInspeccion={realizoNuevaInspeccion as "" | "si" | "no"}
            onRealizoNuevaInspeccionChange={(next) => {
              if (next !== "si") {
                setActaInspeccion("");
                setActaNotificacion("");
                setNotifMotivosSeleccion([]);
                setActaComprobacion("");
                setCompMotivosSel([]);
                setActaClausura("");
                setActaDecomiso("");
                setDecomisoKilos("");
              }
              setRealizoNuevaInspeccion(next);
              clearFe("realizo_nueva_inspeccion");
            }}
            fieldErrors={fieldErrors}
            verificarContraExterna
          />
        </Box>
        </CompletarBloque>
      )}

      {displayRow && muestraBloqueFotosCompletar && (
        <>
      {!soloEvidenciasUi && !esFlujoCumplimientoRatificacionUi && (
      <>
      <CompletarBloque title="Contraproducencia">
      <Box sx={col}>
        {esReinspeccionNotificacion ? (
          <Alert severity="info" sx={completarAlertSx}>
            <Typography variant="body2" sx={{ color: GLASS_COLORS.textSecondary }}>
              {MSG_DOMICILIO_BLOQUEADO_REINSPECCION}
            </Typography>
          </Alert>
        ) : null}
        <AppSelect
          appearance="glass"
          label="Contraproducencia"
          value={contraproducencia}
          onChange={(e) => {
            setContraproducencia(e.target.value as string);
            clearFe("contraproducencia");
          }}
          fullWidth
          disabled={!catalogsReady}
          options={contraOpts}
          error={Boolean(fe("contraproducencia"))}
          helperText={fe("contraproducencia") || undefined}
        />
        {contraHint === "cierra_sin_reingreso" && (
          <Alert severity="warning" sx={completarAlertSx}>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              Cierre del caso en esta cola
            </Typography>
            <Typography variant="body2" sx={{ mb: 0.5 }}>
              Este motivo <strong>cierra el iniciador</strong>: no vuelve a pendientes ni se reagenda desde Completar
              trabajo.
            </Typography>
            <Typography variant="caption" sx={{ display: "block", opacity: 0.92 }}>
              No se registran actas del día en este cierre.
            </Typography>
          </Alert>
        )}
        {contraHint === "correctiva_rubro_direccion" && (
          <Alert severity="info" sx={completarAlertSx}>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              Corrección de datos y reingreso
            </Typography>
            <Typography variant="body2" sx={{ mb: 0.5 }}>
              El trabajo vuelve a <strong>pendientes</strong> con prioridad alta. Ajustá abajo el rubro y/o la
              dirección según corresponda y guardá: los cambios quedan en la actuación y en el iniciador para la
              próxima visita.
            </Typography>
            <Typography variant="caption" sx={{ display: "block", opacity: 0.9 }}>
              No se cargan actas del día en este cierre. Si cambió mucho la dirección, el mapa puede mostrar el punto
              en revisión hasta que termine la normalización / geocodificación automática.
            </Typography>
          </Alert>
        )}
        {contraHint === "reingreso_prioridad_alta" && (
          <Alert severity="info" sx={completarAlertSx}>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              Reingreso a pendientes
            </Typography>
            <Typography variant="body2" sx={{ mb: 0.5 }}>
              En este cierre <strong>no se cargan actas</strong> del día: solo la contraproducencia y, si los ajustás,
              domicilio y titular.
            </Typography>
            <Typography variant="body2">
              El trabajo vuelve a <strong>pendientes</strong> con prioridad alta para una nueva visita.
            </Typography>
          </Alert>
        )}
        {contraHint === "no_permite_inspeccion" && (
          <Alert severity="warning" sx={completarAlertSx}>
            <Typography variant="body2" sx={{ fontWeight: 600, mb: 0.5 }}>
              Cierre por negativa a la inspección
            </Typography>
            <Typography variant="body2" sx={{ mb: 0.5 }}>
              Podés finalizar sin acta de comprobación o cargar acta con motivo «No Permite la Inspección».
              Acta de clausura: opcional.
            </Typography>
            <Typography variant="caption" sx={{ display: "block", opacity: 0.9 }}>
              {AYUDA_NO_PERMITE_INSPECCION_CIERRE}
            </Typography>
          </Alert>
        )}

        {visitaRealizada &&
          (showDomicilioCalleNumeroEditable || (showIdentityVerificarInformar && identityFieldsEditable)) && (
          <Alert severity="info" sx={completarAlertSx}>
            <Typography variant="body2">
              {showIdentityVerificarInformar && identityFieldsEditable
                ? "Completá documento y rubro para materializar la identidad operativa del comercio."
                : "Con visita realizada, revisá calle, rubro y titular: datos correctos ayudan a vincular la actuación con la "}
              {!showIdentityVerificarInformar || !identityFieldsEditable ? (
                <strong>ficha operativa</strong>
              ) : null}
              {!showIdentityVerificarInformar || !identityFieldsEditable ? " al guardar." : null}
            </Typography>
          </Alert>
        )}

        {muestraFlujoInspeccionNormal && (showDomicilioCalleNumeroEditable || showIdentityVerificarInformar) && (
        <>
        {showDomicilioCalleNumeroEditable && (
        <CompletarBloque title="Domicilio y establecimiento">
        <Box sx={{ ...col, width: "100%" }}>
        <ResponsiveFormGrid sx={completarModalFormGridSx}>
          <AppTextField
            appearance="glass"
            label="Calle"
            value={calle}
            onChange={(e) => {
              setCalle(e.target.value);
              clearFe("calle");
            }}
            fullWidth
            error={Boolean(fe("calle"))}
            helperText={fe("calle") || undefined}
          />
          <NumeroEsquinaFreeEditor
            value={numero || null}
            onChange={(v) => {
              setNumero(v ?? "");
              clearFe("numero");
            }}
            onModeChange={setNumeroTipo}
            compact
            error={Boolean(fe("numero"))}
            helperText={fe("numero") || undefined}
            initialMode={numeroTipo}
          />
        </ResponsiveFormGrid>

        {showContribDomicilioEditable && !showIdentityVerificarInformar && (
        <AppSelect
          appearance="glass"
          label="Rubro"
          value={rubroNombre}
          onChange={(e) => {
            setRubroNombre(e.target.value as string);
            clearFe("rubro_nombre");
          }}
          fullWidth
          disabled={!catalogsReady}
          options={rubroSelectOptions}
          error={Boolean(fe("rubro_nombre"))}
          helperText={fe("rubro_nombre") || undefined}
        />
        )}
        </Box>
        </CompletarBloque>
        )}

        {(showContribDomicilioEditable || showIdentityVerificarInformar) && (
        <CompletarBloque title="Contribuyente / titular">
        <Box sx={{ ...col, width: "100%" }}>
        {showIdentityVerificarInformar && !identityFieldsEditable && (
          <Typography variant="body2" sx={{ color: GLASS_COLORS.textSecondary, mb: 1 }}>
            Identidad del origen (solo lectura).
          </Typography>
        )}
        {showIdentityVerificarInformar && (
        <AppSelect
          appearance="glass"
          label="Rubro"
          value={rubroNombre}
          onChange={(e) => {
            setRubroNombre(e.target.value as string);
            clearFe("rubro_nombre");
          }}
          fullWidth
          disabled={!catalogsReady || !identityFieldsEditable}
          options={rubroSelectOptions}
          error={Boolean(fe("rubro_nombre"))}
          helperText={fe("rubro_nombre") || undefined}
        />
        )}
        <Typography variant="caption" sx={labelMutedSx}>
          Titular
        </Typography>
        <ToggleButtonGroup
          exclusive
          value={titularModo}
          onChange={handleTitularModoChange}
          size="small"
          fullWidth
          disabled={showIdentityVerificarInformar && !identityFieldsEditable}
          sx={modalToggleGroupSx}
        >
          <ToggleButton value="persona">Contribuyente</ToggleButton>
          <ToggleButton value="razon_social">Razón social</ToggleButton>
        </ToggleButtonGroup>

        {titularModo === "persona" ? (
          <ResponsiveFormGrid sx={completarModalFormGridSx}>
            <AppTextField
              appearance="glass"
              label="Apellido"
              value={contribApellido}
              onChange={(e) => {
                setContribApellido(e.target.value);
                clearFe("contrib_apellido");
              }}
              fullWidth
              disabled={showIdentityVerificarInformar && !identityFieldsEditable}
              error={Boolean(fe("contrib_apellido"))}
              helperText={fe("contrib_apellido") || undefined}
            />
            <AppTextField
              appearance="glass"
              label="Nombre"
              value={contribNombre}
              onChange={(e) => {
                setContribNombre(e.target.value);
                clearFe("contrib_nombre");
              }}
              fullWidth
              disabled={showIdentityVerificarInformar && !identityFieldsEditable}
              error={Boolean(fe("contrib_nombre"))}
              helperText={fe("contrib_nombre") || undefined}
            />
          </ResponsiveFormGrid>
        ) : (
          <AppTextField
            appearance="glass"
            label="Razón social"
            value={razonSocial}
            onChange={(e) => {
              setRazonSocial(e.target.value);
              clearFe("razon_social");
            }}
            fullWidth
            disabled={showIdentityVerificarInformar && !identityFieldsEditable}
            error={Boolean(fe("razon_social"))}
            helperText={fe("razon_social") || undefined}
          />
        )}

        <AppTextField
          appearance="glass"
          label="CUIT / DNI"
          value={docNro}
          onChange={(e) => {
            setDocNro(e.target.value);
            clearFe("doc_nro");
          }}
          fullWidth
          disabled={showIdentityVerificarInformar && !identityFieldsEditable}
          error={Boolean(fe("doc_nro"))}
          helperText={fe("doc_nro") || undefined}
        />
        {showDomicilioCalleNumeroEditable && (
        <AppTextField
          appearance="glass"
          label="Nombre del local"
          value={nombreLocal}
          onChange={(e) => {
            setNombreLocal(e.target.value);
            clearFe("nombre_local");
          }}
          fullWidth
          inputProps={{ maxLength: 255 }}
          error={Boolean(fe("nombre_local"))}
          helperText={fe("nombre_local") || undefined}
        />
        )}
        </Box>
        </CompletarBloque>
        )}
        </>
        )}
      </Box>
      </CompletarBloque>

      {muestraFlujoInspeccionNormal && (visitaRealizada || esNoPermiteInspeccion) && (
        <CompletarBloque title="Actas labradas">
        <Box sx={{ ...col, width: "100%" }}>
          {esNoPermiteInspeccion && !visitaRealizada && (
            <Typography variant="subtitle2" sx={{ color: GLASS_COLORS.textSecondary, letterSpacing: 0.2 }}>
              Actas para este cierre
            </Typography>
          )}
          {visitaRealizada && (
            <>
              <ActaNumFieldLazy
                appearance="glass"
                label="N° acta de inspección"
                value={actaInspeccion || null}
                onCommit={(v) => {
                  setActaInspeccion(v ?? "");
                  clearFe("acta_inspeccion_num");
                }}
                error={Boolean(fe("acta_inspeccion_num"))}
                helperText={fe("acta_inspeccion_num") || undefined}
              />
              <InspeccionAtencionEstablecimientoFields
                hideHeading
                caracter={caracterPersonaAtendio}
                contrato={contratoResiduos}
                onCaracterChange={(value) => {
                  setCaracterPersonaAtendio(value);
                  clearFe("caracter_persona_atendio");
                }}
                onContratoChange={(value) => {
                  setContratoResiduos(value);
                  clearFe("posee_contrato_retiro_residuos_solidos_urbanos");
                }}
                showCarnet={bloqueSolicitudCarnetVisible}
                carnet={solicitaCarnetManipulador}
                onCarnetChange={(next) => {
                  setSolicitaCarnetManipulador(next);
                  clearFe("solicita_carnet_manipulador");
                  if (next !== "si") {
                    setTelefonoSolicitudCarnet("");
                    clearFe("telefono_contacto_solicitud_carnet");
                  }
                }}
                telefonoCarnet={telefonoSolicitudCarnet}
                onTelefonoCarnetChange={(value) => {
                  setTelefonoSolicitudCarnet(value);
                  clearFe("telefono_contacto_solicitud_carnet");
                }}
                disabled={!isValidActaInspeccionNum(actaInspeccion)}
                errors={{
                  caracter: fe("caracter_persona_atendio"),
                  contrato: fe("posee_contrato_retiro_residuos_solidos_urbanos"),
                  carnet: fe("solicita_carnet_manipulador"),
                  telefonoCarnet: fe("telefono_contacto_solicitud_carnet"),
                }}
              />
              <InspeccionChecklistFields
                appearance="glass"
                catalog={catalogs?.itemsActaInspeccion ?? []}
                estados={checklistEstados}
                onEstadosChange={(estados) => {
                  checklistEstadosRef.current = estados;
                  checklistItemsTouchedRef.current = true;
                  setChecklistEstados(estados);
                  clearFe("items_acta_inspeccion");
                }}
                disabled={!isValidActaInspeccionNum(actaInspeccion)}
                errors={{
                  items: fe("items_acta_inspeccion"),
                }}
              />
              {bloqueSubsanacionVisible ? (
                <Box sx={{ ...col, width: "100%" }}>
                  <InspeccionActaSegmentedRow
                    label="¿Se subsanaron las faltas por las cuales se labró la notificación?"
                    value={faltasNotificacionSubsanadas}
                    allowDeselect
                    onChange={(next) => {
                      setFaltasNotificacionSubsanadas((next as "" | "si" | "no") || "");
                      clearFe("faltas_notificacion_subsanadas");
                    }}
                    options={[
                      { value: "si", label: "Sí", ariaLabel: "Sí" },
                      { value: "no", label: "No", ariaLabel: "No" },
                    ]}
                    error={fe("faltas_notificacion_subsanadas") || undefined}
                  />
                </Box>
              ) : null}
              <ResponsiveFormGrid sx={completarModalFormGridSx}>
                {esReinspeccionNotificacion ? (
                  <Box
                    sx={{
                      p: 1.5,
                      borderRadius: 2,
                      ...modalInsetPanelSx,
                      fontFamily: FONT_FAMILY_UI,
                    }}
                  >
                    <Typography
                      variant="caption"
                      sx={{ color: GLASS_COLORS.textMuted, textTransform: "uppercase" }}
                    >
                      Notificación origen (solo lectura)
                    </Typography>
                    <Typography variant="body2" sx={{ color: GLASS_COLORS.textSecondary, mt: 0.5 }}>
                      {notificacionOrigenTexto ? `Notif. ${notificacionOrigenTexto}` : "—"}
                    </Typography>
                  </Box>
                ) : (
                  <ActaNumFieldLazy
                    appearance="glass"
                    label="N° acta de notificación"
                    value={actaNotificacion || null}
                    onCommit={(v) => {
                      setActaNotificacion(v ?? "");
                      clearFe("acta_notificacion_num");
                    }}
                    error={Boolean(fe("acta_notificacion_num"))}
                    helperText={fe("acta_notificacion_num") || undefined}
                  />
                )}
              </ResponsiveFormGrid>
              {!esReinspeccionNotificacion ? (
                <>
                  <Typography variant="caption" sx={labelMutedSx}>
                    Motivos de notificación (máx. {MOTIVOS_NOTIFICACION_MAX})
                  </Typography>
                  <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, alignItems: "center" }}>
                    {notifMotivosSeleccion.length === 0 ? (
                      <Typography variant="body2" sx={{ color: GLASS_COLORS.textMuted }}>
                        —
                      </Typography>
                    ) : (
                      notifMotivosSeleccion.map((name, idx) => (
                        <Chip
                          key={`${idx}-${name}`}
                          label={name}
                          size="small"
                          onDelete={() => {
                            setNotifMotivosSeleccion((prev) => prev.filter((_, i) => i !== idx));
                            clearFe("notificacion_motivo_1");
                            clearFe("notificacion_motivo_2");
                            clearFe("notificacion_motivo_3");
                          }}
                          sx={modalChipSx}
                        />
                      ))
                    )}
                  </Box>
                  <Autocomplete
                    size="small"
                    options={motivosDisponiblesParaAgregar}
                    value={null}
                    inputValue={notifMotivosAddInput}
                    onInputChange={(_, newInput, reason) => {
                      if (reason === "input") setNotifMotivosAddInput(newInput);
                      else if (reason === "clear" || reason === "reset") setNotifMotivosAddInput("");
                    }}
                    onChange={(_, value) => {
                      if (
                        value &&
                        !notifMotivosSeleccion.includes(value) &&
                        notifMotivosSeleccion.length < MOTIVOS_NOTIFICACION_MAX
                      ) {
                        setNotifMotivosSeleccion((prev) => [...prev, value]);
                        clearFe("notificacion_motivo_1");
                        clearFe("notificacion_motivo_2");
                        clearFe("notificacion_motivo_3");
                        setNotifMotivosAddInput("");
                      }
                    }}
                    disabled={
                      !catalogsReady ||
                      motivosDisponiblesParaAgregar.length === 0 ||
                      notifMotivosSeleccion.length >= MOTIVOS_NOTIFICACION_MAX
                    }
                    renderInput={(params) => (
                      <TextField
                        {...params}
                        label="Agregar motivo"
                        placeholder={catalogsReady ? "Catálogo" : "…"}
                        sx={modalAuxInputSx}
                        error={Boolean(
                          fe("notificacion_motivo_1") || fe("notificacion_motivo_2") || fe("notificacion_motivo_3")
                        )}
                        helperText={
                          fe("notificacion_motivo_1") ||
                          fe("notificacion_motivo_2") ||
                          fe("notificacion_motivo_3") ||
                          undefined
                        }
                      />
                    )}
                  />
                  <PersonasSinCarnetField
                    appearance="glass"
                    value={personasSinCarnet}
                    onChange={(v) => {
                      setPersonasSinCarnet(v);
                      setPersonasSinCarnetTouched(true);
                      clearFe("cantidad_personas_sin_carnet_sanidad");
                    }}
                    disabled={!isValidActaNotificacionNum(actaNotificacion)}
                    error={fe("cantidad_personas_sin_carnet_sanidad")}
                  />
                </>
              ) : null}
            </>
          )}
          <ResponsiveFormGrid sx={completarModalFormGridSx}>
            <ActaNumFieldLazy
              appearance="glass"
              label="N° acta de comprobación"
              value={actaComprobacion || null}
              onCommit={(v) => {
                const next = v ?? "";
                setActaComprobacion(next);
                clearFe("acta_comprobacion_num");
                if (
                  esNoPermiteInspeccion &&
                  !visitaRealizada &&
                  next.trim() &&
                  compMotivosSel.length === 0
                ) {
                  setCompMotivosSel([MOTIVO_COMPROBACION_NO_PERMITE_INSPECCION]);
                }
              }}
              error={Boolean(fe("acta_comprobacion_num"))}
              helperText={fe("acta_comprobacion_num") || undefined}
            />
          </ResponsiveFormGrid>
          <Typography variant="caption" sx={labelMutedSx}>
            Motivos de comprobación
          </Typography>
          <Box sx={{ display: "flex", flexWrap: "wrap", gap: 0.75, alignItems: "center" }}>
            {compMotivosSel.length === 0 ? (
              <Typography variant="body2" sx={{ color: GLASS_COLORS.textMuted }}>
                —
              </Typography>
            ) : (
              compMotivosSel.map((name, idx) => (
                <Chip
                  key={`${idx}-${name}`}
                  label={name}
                  size="small"
                  onDelete={
                    motivoCompBloqueado
                      ? undefined
                      : () => {
                          setCompMotivosSel((prev) => prev.filter((_, i) => i !== idx));
                          clearFe("comprobacion_motivo");
                          clearFe("motivos_comprobacion");
                        }
                  }
                  sx={modalChipSx}
                />
              ))
            )}
          </Box>
          <Autocomplete
            size="small"
            options={motivosCompDisponiblesParaAgregar}
            value={null}
            inputValue={compMotivosAddInput}
            onInputChange={(_, newInput, reason) => {
              if (reason === "input") setCompMotivosAddInput(newInput);
              else if (reason === "clear" || reason === "reset") setCompMotivosAddInput("");
            }}
            onChange={(_, value) => {
              if (value && !compMotivosSel.includes(value)) {
                setCompMotivosSel((prev) => [...prev, value]);
                clearFe("comprobacion_motivo");
                clearFe("motivos_comprobacion");
                setCompMotivosAddInput("");
              }
            }}
            disabled={
              !catalogsReady ||
              motivoCompBloqueado ||
              motivosCompDisponiblesParaAgregar.length === 0
            }
            renderInput={(params) => (
              <TextField
                {...params}
                label="Agregar motivo"
                placeholder={catalogsReady ? "Catálogo" : "…"}
                sx={modalAuxInputSx}
                error={Boolean(fe("comprobacion_motivo") || fe("motivos_comprobacion"))}
                helperText={fe("motivos_comprobacion") || fe("comprobacion_motivo") || undefined}
              />
            )}
          />
          <ResponsiveFormGrid sx={completarModalFormGridSx}>
            <ActaNumFieldLazy
              appearance="glass"
              label="N° acta de clausura (opcional)"
              value={actaClausura || null}
              onCommit={(v) => {
                setActaClausura(v ?? "");
                clearFe("acta_clausura_num");
              }}
              error={Boolean(fe("acta_clausura_num"))}
              helperText={fe("acta_clausura_num") || undefined}
            />
            {visitaRealizada ? (
              <ActaNumFieldLazy
                appearance="glass"
                label="N° acta de decomiso"
                value={actaDecomiso || null}
                onCommit={(v) => {
                  setActaDecomiso(v ?? "");
                  clearFe("acta_decomiso_num");
                }}
                error={Boolean(fe("acta_decomiso_num"))}
                helperText={fe("acta_decomiso_num") || undefined}
              />
            ) : (
              <Box />
            )}
          </ResponsiveFormGrid>
          {visitaRealizada ? (
            <AppTextField
              appearance="glass"
              label="Kilos decomisados"
              value={decomisoKilos}
              onChange={(e) => {
                setDecomisoKilos(e.target.value);
                clearFe("decomiso_kilos_total");
              }}
              fullWidth
              error={Boolean(fe("decomiso_kilos_total"))}
              helperText={fe("decomiso_kilos_total") || undefined}
            />
          ) : null}
        </Box>
        </CompletarBloque>
      )}
      </>
      )}
      <CompletarBloque
        title={
          soloEvidenciasUi && !presentacionCarga.ocultarModoPendiente
            ? "Fotos pendientes"
            : "Archivos del trabajo"
        }
      >
        <MediaUploadPanelErrorBoundary
          resetKey={openedRutaItemId ?? "none"}
          rutaItemId={openedRutaItemId}
          onClosePanel={handleClose}
        >
        <Stack spacing={2}>
          {readyArchivos.loading ? (
            <Alert severity="info" sx={completarAlertSx}>
              Cargando fotos ya guardadas…
            </Alert>
          ) : null}
          {readyArchivos.error ? (
            <Alert severity="warning" sx={completarAlertSx}>
              {readyArchivos.error} No se puede afirmar que este trabajo no tenga fotos: la consulta no
              terminó bien.
            </Alert>
          ) : null}
          {textoBurbujaFotosPendientes ? (
            <Alert
              severity={hayCargaAnteriorInciertaFotos ? "warning" : "info"}
              sx={completarFotosPendientesBurbujaSx}
            >
              {textoBurbujaFotosPendientes}
            </Alert>
          ) : null}
          {mediaSelectionError ? (
            <Alert severity="error" sx={completarAlertSx} onClose={() => setMediaSelectionError(null)}>
              {mediaSelectionError}
            </Alert>
          ) : null}
          {emptyQueueHint ? (
            <Alert severity="info" sx={completarAlertSx} onClose={() => setEmptyQueueHint(null)}>
              {emptyQueueHint}
            </Alert>
          ) : null}
          <MediaUploadSection
            categoria="FOTO_DOCUMENTACION_LOCAL"
            items={mediaQueues.fotoDoc.items}
            serverCount={serverReadyForCategoria("foto_documentacion_local")}
            readyServerItems={readyItemsForCategoria("foto_documentacion_local")}
            readyGalleryStatus={readyGalleryStatus}
            showSavedPhotosHints
            onAddFiles={(files) =>
              handleSafeAddMediaFiles(
                mediaQueues.fotoDoc.addFiles,
                "foto_documentacion_local",
                files
              )
            }
            onRemove={mediaQueues.fotoDoc.removeItem}
            disabled={saving}
          />
          <MediaUploadSection
            categoria="FOTO_ACTA"
            items={mediaQueues.fotoActa.items}
            serverCount={serverReadyForCategoria("foto_acta")}
            readyServerItems={readyItemsForCategoria("foto_acta")}
            readyGalleryStatus={readyGalleryStatus}
            showSavedPhotosHints
            onAddFiles={(files) =>
              handleSafeAddMediaFiles(mediaQueues.fotoActa.addFiles, "foto_acta", files)
            }
            onRemove={mediaQueues.fotoActa.removeItem}
            disabled={saving}
          />
          <MediaUploadSection
            categoria="FOTO_INSPECCION"
            items={mediaQueues.fotoInspeccion.items}
            serverCount={serverReadyForCategoria("foto_inspeccion")}
            readyServerItems={readyItemsForCategoria("foto_inspeccion")}
            readyGalleryStatus={readyGalleryStatus}
            showSavedPhotosHints
            onAddFiles={(files) =>
              handleSafeAddMediaFiles(
                mediaQueues.fotoInspeccion.addFiles,
                "foto_inspeccion",
                files
              )
            }
            onRemove={mediaQueues.fotoInspeccion.removeItem}
            disabled={saving}
          />
        </Stack>
        </MediaUploadPanelErrorBoundary>
      </CompletarBloque>
        </>
      )}
      {!soloEvidenciasUi && !esFlujoCumplimientoRatificacionUi && (
      <CompletarBloque title="Observaciones">
        <Box sx={{ ...col, width: "100%" }}>
          <AppTextField
            appearance="glass"
            label="Observaciones de ejecución (opcional)"
            value={observacionesEjecucion}
            onChange={(e) => {
              setObservacionesEjecucion(e.target.value);
              clearFe("observaciones_ejecucion");
            }}
            fullWidth
            multiline
            minRows={2}
            inputProps={{ maxLength: 4000 }}
            error={Boolean(fe("observaciones_ejecucion"))}
            helperText={fe("observaciones_ejecucion") || undefined}
          />
        </Box>
      </CompletarBloque>
      )}
      </Stack>
    </CrudGlassDialog>
    <ConfirmDialog
      open={finalizeConfirmOpen}
      onClose={() => {
        if (finalizingPorAhora) return;
        setFinalizeConfirmOpen(false);
      }}
      onConfirm={() => void handleConfirmFinalizarPorAhora()}
      title="Finalizar por ahora"
      confirmLabel="FINALIZAR POR AHORA"
      loading={finalizingPorAhora}
    >
      <Typography variant="body2" component="div" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
        <span>El trabajo alfanumérico ya está guardado. Las fotos que ya se subieron se conservan.</span>
        <span>Este trabajo dejará de aparecer como pendiente de fotos.</span>
        <span>
          Las que no se subieron no se recuperan solas. Podrás volver a seleccionarlas después desde Mis
          actuaciones → Cargar más fotos, si tenés acceso.
        </span>
      </Typography>
    </ConfirmDialog>
    <ConfirmDialog
      open={uploadExitConfirmOpen}
      onClose={() => setUploadExitConfirmOpen(false)}
      onConfirm={handleConfirmSalirYPausarSubida}
      title="¿Salir mientras se suben fotos?"
      cancelLabel="Continuar subiendo"
      confirmLabel="Salir y pausar subida"
      destructive
    >
      <Typography variant="body2" component="div" sx={{ display: "flex", flexDirection: "column", gap: 1 }}>
        <span>
          La subida no continúa en segundo plano. Salir o pausar no declara que terminaste con las fotos.
        </span>
        <span>
          Si recargás o cerrás el navegador, se pueden perder las que solo estaban en este teléfono y aún no
          se guardaron.
        </span>
        <span>Las fotos que ya quedaron guardadas no se borran.</span>
      </Typography>
    </ConfirmDialog>
    <ConfirmDialog
      open={cierreExplicitoOpen}
      onClose={handleSeguirRevisandoCierreExplicito}
      onConfirm={() => void handleConfirmCerrarPendienteExplicito()}
      title="Cerrar pendiente de fotos"
      cancelLabel="Seguir revisando"
      confirmLabel="Cerrar pendiente"
      loading={cierreExplicitoLoading}
      maxWidth="sm"
      actionsSx={{
        flexDirection: { xs: "column-reverse", sm: "row" },
        alignItems: { xs: "stretch", sm: "center" },
        "& > *": { width: { xs: "100%", sm: "auto" } },
      }}
    >
      <Typography
        variant="body2"
        sx={{
          color: "rgba(255,255,255,0.85)",
          fontFamily: FONT_FAMILY_UI,
          fontSize: { xs: "0.8125rem", sm: "0.875rem" },
          lineHeight: 1.45,
        }}
      >
        {textoDialogoCierreExplicitoFotos()}
      </Typography>
    </ConfirmDialog>
    </>
  );
}
