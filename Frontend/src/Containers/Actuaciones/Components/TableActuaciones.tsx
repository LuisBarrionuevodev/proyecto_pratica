import type { ReactNode } from "react";
import { Alert, Box, Typography, IconButton, Tooltip, useMediaQuery, useTheme } from "@mui/material";
import DeleteIcon from "@mui/icons-material/Delete";
import EditIcon from "@mui/icons-material/Edit";
import PhotoCameraIcon from "@mui/icons-material/PhotoCamera";
import VisibilityIcon from "@mui/icons-material/Visibility";
import {
  MaterialReactTable,
  useMaterialReactTable,
  type MRT_ColumnDef,
  type MRT_Row,
} from "material-react-table";
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  getActuacionGestionDetalle,
  type IActuacionListItem,
} from "../../../api/actuacionesListApi";
import { deleteActuacion } from "../../../api/actuacionesApi";
import {
  fetchInspectores,
  fetchMotivos,
  fetchTiposActuacion,
  fetchContraproducencias,
  fetchMotivosComprobacion,
} from "../../../api/gridApi";
import { fetchItemsActaInspeccionCatalog } from "../../../api/itemActaInspeccionCatalogApi";
import {
  fetchRubrosCatalogoCached,
  rubroItemsToNombres,
} from "../../../utils/rubrosCatalogCache";
import { TablaExportButtons } from "./TableButtons";
import { GridLegend } from "./GridLegend";
import { AnimatedTable, useTableRefresh } from "../../../animations";
import { mergeMrtBodyCellPropsWithActuacionesPreset } from "../../../styles/mrtGlassDataTablePreset";
import { domicilioRowParaEdicionCalle } from "../../../utils/domicilioCalleUi";
import { ActuacionDetalleDialog, type ActuacionSaveOptions } from "./ActuacionDetalleDialog";
import { ActuacionesGestionMobileCardList } from "./ActuacionesGestionMobileCardList";
import { InspectorCargarFotosDialog } from "./InspectorCargarFotosDialog";

import {
  loadingStyles,
  DARK_TABLE_CONFIG,
  COLORS,
} from "../styles/actuacionesTableStyles";

import { ConfirmDialog } from "../../../ui";
import { useAppFeedback } from "../../../components/feedback";
import { submitActuacionRow } from "../utils/submitActuacionRow";
import {
  prepareActuacionGestionModalRow,
  stripActuacionRowForListStorage,
} from "../utils/actuacionGestionSeguimientoPut";
import {
  MENSAJE_EDICION_OK,
  notifyActuacionSaveResult,
} from "../utils/actuacionSaveFeedback";
import { MENSAJE_EDIT_DATOS_INCERTOS } from "../utils/actuacionEditSaveSession";
import {
  inspectorRowOffersPhotoUpload,
  MENSAJE_FOTOS_SIN_RUTA_ITEM,
} from "../utils/actuacionInspectorPhotoAccess";
import { scheduleActuacionListRefreshAfterSave } from "../utils/actuacionEditListRefresh";
import {
  ACTUACIONES_COMPOSITE_COLUMN_IDS,
  buildActuacionesCompositeColumns,
} from "./actuacionesCompositeColumns";

/** Referencia estable: `= []` en props default crea un array nuevo cada render y rompe el memo de columnas / MRT. */
const EMPTY_EXTRA_COLUMNS: MRT_ColumnDef<IActuacionListItem>[] = [];
const EMPTY_READ_ONLY_COLUMNS: string[] = [];
/** Evita `{}` nuevo en cada render cuando no hay errores de validación (estabiliza props del modal). */
const EMPTY_ACTUACION_FIELD_ERRORS: Record<string, string> = {};

interface TablaActuacionesProps {
    data?: IActuacionListItem[];
    loading?: boolean;
    onRefresh?: () => void;
    /**
     * Paginación en servidor: la API devuelve una página; el pie de tabla pide las siguientes.
     * Si no se pasa, MRT pagina solo sobre las filas recibidas (p. ej. bandejas con pocos ítems).
     */
    listadoServidor?: {
        totalRowCount: number;
        page: number;
        pageSize: number;
        onPageChange: (page: number, pageSize: number) => void;
    };
  /**
   * Actualiza la fila en el listado padre sin refetch con loading (evita desmontar la grilla / cerrar el modal).
   */
  onActuacionListPatch?: (row: IActuacionListItem) => void;
  initialColumnVisibility?: Record<string, boolean>;
  enableEditing?: boolean;
  hideRowActions?: boolean;
  hideDeleteAction?: boolean;
  inspectorSelfService?: boolean;
  skipValidation?: boolean;
  skipUpdate?: boolean;
  numeroHeader?: string;
  numeroEditorLabel?: string;
  extraColumns?: MRT_ColumnDef<IActuacionListItem>[];
  onBeforeSave?: (fullRow: IActuacionListItem) => Promise<void>;
  onAfterSave?: (fullRow: IActuacionListItem) => Promise<void>;
  readOnlyColumns?: string[];
  /** Si se define, reemplaza `TablaExportButtons` en la toolbar MRT. */
  exportToolbar?: ReactNode;
}

const TablaActuaciones = ({
    data: externalData,
    loading: externalLoading,
    onRefresh,
    listadoServidor,
    initialColumnVisibility,
  enableEditing = true,
  hideRowActions = false,
  hideDeleteAction = false,
  inspectorSelfService = false,
  skipValidation = false,
  skipUpdate = false,
  numeroHeader = "Número",
  numeroEditorLabel = "Número",
  extraColumns = EMPTY_EXTRA_COLUMNS,
  onBeforeSave,
  onAfterSave,
  readOnlyColumns = EMPTY_READ_ONLY_COLUMNS,
    exportToolbar,
    onActuacionListPatch,
}: TablaActuacionesProps) => {
  const theme = useTheme();
  const isDesktopTable = useMediaQuery(theme.breakpoints.up("sm"));
  const [data, setData] = useState<IActuacionListItem[]>(externalData || []);
  const loading = externalLoading || false;

  const { isRefreshing, triggerRefresh } = useTableRefresh();

  /** Un solo setState tras cargar catálogos evita 6 re-renders en serie al montar. */
  const [catalogsLoading, setCatalogsLoading] = useState(true);
  const [catalogsError, setCatalogsError] = useState<string | null>(null);
  const [catalogBundle, setCatalogBundle] = useState<{
    inspectores: string[];
    motivos: string[];
    rubros: string[];
    tipos: string[];
    contras: string[];
    motivosComprobacion: string[];
    itemsActaInspeccion: import("../../../api/itemActaInspeccionCatalogApi").IItemActaInspeccionCatalogItem[];
  } | null>(null);
  // ✅ errores por celda por idActuacion
  const feedback = useAppFeedback();
  const [rowErrors, setRowErrors] = useState<Record<number, Record<string, string>>>({});
  /** Actuación pendiente de confirmar borrado en `ConfirmDialog` (solo si no `hideDeleteAction`). */
  const [deleteConfirmActuacionId, setDeleteConfirmActuacionId] = useState<number | null>(null);
  const [deleteInProgress, setDeleteInProgress] = useState(false);
  /** Fila abierta en modal de detalle/edición; la tabla es solo lectura. */
  const [editDraft, setEditDraft] = useState<IActuacionListItem | null>(null);
  const [editOriginalRow, setEditOriginalRow] = useState<IActuacionListItem | null>(null);
  const [editSaving, setEditSaving] = useState(false);
  const [editDetalleLoading, setEditDetalleLoading] = useState(false);
  const [detalleInitialEditing, setDetalleInitialEditing] = useState(false);
  const [inspectorVerTrabajoMode, setInspectorVerTrabajoMode] = useState(false);
  const [fotosDraft, setFotosDraft] = useState<IActuacionListItem | null>(null);
  const [fotosDetalleLoading, setFotosDetalleLoading] = useState(false);

  useEffect(() => {
    if (externalData) setData(externalData);
  }, [externalData]);

  useEffect(() => {
    let cancelled = false;
    const loadCatalogs = async () => {
      setCatalogsLoading(true);
      setCatalogsError(null);
      const results = await Promise.allSettled([
        fetchInspectores(),
        fetchMotivos(),
        fetchRubrosCatalogoCached(),
        fetchTiposActuacion(),
        fetchContraproducencias(),
        fetchMotivosComprobacion(),
        fetchItemsActaInspeccionCatalog(),
      ]);
      if (cancelled) return;
      const labels = [
        "inspectores",
        "motivos",
        "rubros",
        "tipos de actuación",
        "contraproducencias",
        "motivos de comprobación",
        "ítems de acta de inspección",
      ];
      const failed = results
        .map((r, i) => (r.status === "rejected" ? labels[i] : null))
        .filter(Boolean) as string[];
      if (failed.length > 0) {
        console.error("Error cargando catálogos:", failed, results);
        setCatalogsError(
          `No se pudieron cargar: ${failed.join(", ")}. Reintentá en unos segundos o recargá la página.`
        );
      }
      const inspectores = results[0].status === "fulfilled" ? results[0].value : null;
      const motivos = results[1].status === "fulfilled" ? results[1].value : null;
      const rubrosItems = results[2].status === "fulfilled" ? results[2].value : null;
      const tipos = results[3].status === "fulfilled" ? results[3].value : null;
      const contras = results[4].status === "fulfilled" ? results[4].value : null;
      const motivosComp = results[5].status === "fulfilled" ? results[5].value : null;
      const itemsActaInspeccion = results[6].status === "fulfilled" ? results[6].value : [];
      if (
        inspectores &&
        motivos &&
        rubrosItems &&
        tipos &&
        contras &&
        motivosComp
      ) {
        setCatalogBundle({
          inspectores: [...new Set(inspectores.items.map((i: { nombre: string }) => i.nombre))],
          motivos: [...new Set(motivos.items.map((m: { nombre: string }) => m.nombre))],
          rubros: rubroItemsToNombres(rubrosItems),
          tipos: [...new Set(tipos.items.map((t: { nombre: string }) => t.nombre))],
          contras: [...new Set(contras.items.map((c: { nombre: string }) => c.nombre))],
          motivosComprobacion: [...new Set(motivosComp.items.map((m: { nombre: string }) => m.nombre))],
          itemsActaInspeccion,
        });
      } else {
        setCatalogBundle(null);
      }
      setCatalogsLoading(false);
    };
    void loadCatalogs();
    return () => {
      cancelled = true;
    };
  }, []);

  // Catálogos combinados (reusa helper del grid)
  const hasBloqueoExpediente = useMemo(
    () => data.some((r) => r.actuacion_bloqueada_por_expediente === true),
    [data]
  );

  const catalogs = useMemo(
    () => ({
      inspectores: catalogBundle?.inspectores ?? [],
      motivos: catalogBundle?.motivos ?? [],
      rubros: catalogBundle?.rubros ?? [],
      tipos: catalogBundle?.tipos ?? [],
      contraproducencias: catalogBundle?.contras ?? [],
      motivosComprobacion: catalogBundle?.motivosComprobacion ?? [],
      itemsActaInspeccion: catalogBundle?.itemsActaInspeccion ?? [],
    }),
    [catalogBundle]
  );

  const performDeleteRow = useCallback(
    async (id: number) => {
      const prev = [...data];
      setDeleteInProgress(true);
      setData((prevData) => prevData.filter((item) => item.id !== id));

      try {
        await deleteActuacion(id);
        onRefresh?.();
      } catch (error) {
        console.error("Error al eliminar:", error);
        feedback.error("No se pudo eliminar el registro. Se restaurará la lista.");
        setData(prev);
      } finally {
        setDeleteInProgress(false);
      }
    },
    [data, onRefresh, feedback]
  );

  const handleEditDraftChange = useCallback((patch: Partial<IActuacionListItem>) => {
    setEditDraft((prev) => (prev ? { ...prev, ...patch } : null));
  }, []);

  const handleCloseEditDialog = useCallback(() => {
    setEditDraft(null);
    setEditOriginalRow(null);
    setDetalleInitialEditing(false);
    setInspectorVerTrabajoMode(false);
    setEditSaving(false);
  }, []);

  /** Cierra edición tras PUT (+ fotos manuales); un solo toast de éxito. */
  const handleEditSaveSessionEnd = useCallback(
    (outcome: "success" | "aborted") => {
      if (outcome !== "success") {
        setEditSaving(false);
        return;
      }
      scheduleActuacionListRefreshAfterSave(false, triggerRefresh, onRefresh);
      feedback.success(MENSAJE_EDICION_OK);
      setEditSaving(false);
      handleCloseEditDialog();
    },
    [feedback, handleCloseEditDialog, onRefresh, triggerRefresh]
  );

  const handleCloseFotosDialog = useCallback(() => {
    setFotosDraft(null);
    setFotosDetalleLoading(false);
  }, []);

  const loadActuacionDetalle = useCallback(
    async (
      original: IActuacionListItem,
      target: "view" | "edit" | "fotos"
    ) => {
      const id = Number(original.id);
      const listRow = domicilioRowParaEdicionCalle({ ...original });
      if (target === "fotos") {
        setFotosDraft(listRow);
        setFotosDetalleLoading(true);
        setInspectorVerTrabajoMode(false);
      } else {
        setEditDraft(listRow);
        setEditOriginalRow(listRow);
        setEditDetalleLoading(true);
        setDetalleInitialEditing(target === "edit");
        setInspectorVerTrabajoMode(target === "view" && inspectorSelfService);
      }

      try {
        const detail = await getActuacionGestionDetalle(id);
        const modalRow = domicilioRowParaEdicionCalle(prepareActuacionGestionModalRow(detail));
        if (target === "fotos") {
          if (!inspectorRowOffersPhotoUpload(modalRow)) {
            feedback.info(MENSAJE_FOTOS_SIN_RUTA_ITEM);
            setFotosDraft(null);
            return;
          }
          setFotosDraft(modalRow);
        } else {
          setEditDraft(modalRow);
          setEditOriginalRow(modalRow);
        }
      } catch (err: unknown) {
        console.error("Error cargando detalle de actuación:", err);
        feedback.error("No se pudo cargar el detalle de la actuación.");
        if (target === "fotos") {
          setFotosDraft(null);
        } else {
          setEditDraft(null);
          setEditOriginalRow(null);
        }
      } finally {
        if (target === "fotos") {
          setFotosDetalleLoading(false);
        } else {
          setEditDetalleLoading(false);
        }
      }
    },
    [feedback, inspectorSelfService]
  );

  const handleDialogSave = useCallback(
    async (
      rowOverride?: IActuacionListItem,
      options?: ActuacionSaveOptions
    ): Promise<boolean> => {
      const row = rowOverride ?? editDraft;
      if (!row) return false;
      const id = Number(row.id);
      setEditSaving(true);
      let deferCloseSession = false;
      try {
        const result = await submitActuacionRow({
          id,
          fullRow: row,
          originalRow: editOriginalRow,
          oficioCorrectionApplied: options?.oficioCorrectionApplied ?? false,
          actasClearedByOficioCorrection: options?.actasClearedByOficioCorrection ?? [],
          oficioValidationContext: options?.oficioValidationContext,
          inspeccionChecklistTouched: options?.inspeccionChecklistTouched,
          inspeccionAtencionTouched: options?.inspeccionAtencionTouched,
          contribuyenteIdentityTouched: options?.contribuyenteIdentityTouched,
          inspeccionChecklistCatalog: options?.inspeccionChecklistCatalog,
          skipValidation,
          skipGridRowValidation: inspectorSelfService,
          inspectorSelfService,
          skipUpdate,
          onBeforeSave,
          onAfterSave,
          onValidationPassed: () => {
            setRowErrors((prev) => ({ ...prev, [id]: {} }));
          },
        });

        if (!result.ok) {
          if (result.kind === "generic" && result.errorKind === "network") {
            feedback.warning(MENSAJE_EDIT_DATOS_INCERTOS);
            return false;
          }
          if (result.kind === "validation" || result.kind === "backend_fields") {
            setRowErrors((prev) => ({ ...prev, [id]: result.fieldErrors }));
            notifyActuacionSaveResult(result, feedback);
            return false;
          }
          notifyActuacionSaveResult(result, feedback);
          return false;
        }

        if (result.updatedRow) {
          const modalRow = domicilioRowParaEdicionCalle(
            prepareActuacionGestionModalRow(result.updatedRow)
          );
          setEditOriginalRow(modalRow);
          setEditDraft((prev) => (prev ? { ...prev, ...modalRow } : modalRow));
          onActuacionListPatch?.(stripActuacionRowForListStorage(modalRow));
        }
        scheduleActuacionListRefreshAfterSave(
          options?.deferDialogClose === true,
          triggerRefresh,
          onRefresh
        );
        if (options?.deferDialogClose) {
          deferCloseSession = true;
          return true;
        }
        notifyActuacionSaveResult(result, feedback);
        handleCloseEditDialog();
        return true;
      } catch (err) {
        console.error("Error al guardar actuación:", err);
        feedback.warning(MENSAJE_EDIT_DATOS_INCERTOS);
        return false;
      } finally {
        if (!deferCloseSession) {
          setEditSaving(false);
        }
      }
    },
    [
    editDraft,
    editOriginalRow,
    onRefresh,
    triggerRefresh,
    onBeforeSave,
    onAfterSave,
    onActuacionListPatch,
    inspectorSelfService,
    skipValidation,
    skipUpdate,
    feedback,
    handleCloseEditDialog,
  ]);

  const columns = useMemo<MRT_ColumnDef<IActuacionListItem>[]>(() => {
    const composite = buildActuacionesCompositeColumns();
    const detailColumns: MRT_ColumnDef<IActuacionListItem>[] = [
      { accessorKey: "id", header: "ID", enableHiding: true, size: 80 },

      { accessorKey: "orden_trabajo_numero", header: "OT", size: 100, enableHiding: true },
      { accessorKey: "fecha_actuacion", header: "Fecha", size: 120, enableHiding: true },
      { accessorKey: "tipo_actuacion", header: "Tipo", size: 180, enableHiding: true },
      { accessorKey: "contraproducencia", header: "Contraproducencia", size: 180, enableHiding: true },
      { accessorKey: "rubro_nombre", header: "Rubro", size: 200, enableHiding: true },
      { accessorKey: "nombre_local", header: "Nombre local", size: 180 },
      {
        accessorKey: "inspectores_texto",
        header: "Inspectores",
        size: 260,
        enableHiding: true,
        Cell: ({ row }) =>
          row.original.inspectores_texto?.trim() ||
          row.original.inspectores?.filter(Boolean).join(", ") ||
          [row.original.inspector1, row.original.inspector2, row.original.inspector3].filter(Boolean).join(", ") ||
          "",
      },

      { accessorKey: "inspector1", header: "Inspector 1", size: 150, enableHiding: true },
      { accessorKey: "inspector2", header: "Inspector 2", size: 150, enableHiding: true },
      { accessorKey: "inspector3", header: "Inspector 3", size: 150, enableHiding: true },

      {
        accessorKey: "calle",
        header: "Calle",
        size: 200,
        enableHiding: true,
        Cell: ({ row }) => {
          if (row.original.calle_estado === "OK" && row.original.calle_normalizada) {
            return row.original.calle_normalizada;
          }
          return row.original.calle ?? "";
        },
      },
      {
        accessorKey: "numero",
        header: numeroHeader,
        size: 400,
        enableHiding: true,
        Cell: ({ row }) => {
          if (
            row.original.numero_tipo === "ESQUINA" &&
            (row.original.numero_esquina || row.original.esquina_normalizada)
          ) {
            return row.original.numero_esquina || row.original.esquina_normalizada || "";
          }
          return row.original.numero ?? "";
        },
      },

      { accessorKey: "doc_nro", header: "Doc. Nro", size: 120 },
      { accessorKey: "contrib_apellido", header: "Contribuyente Apellido", size: 180 },
      { accessorKey: "contrib_nombre", header: "Contribuyente Nombre", size: 180 },
      { accessorKey: "razon_social", header: "Razón social", size: 200 },
      { accessorKey: "ec5_uuid", header: "EpiCollect ID", size: 260 },

      { accessorKey: "acta_inspeccion_num", header: "Acta Inspección", size: 150, enableHiding: true },
      { accessorKey: "acta_notificacion_num", header: "Acta Notificación", size: 150, enableHiding: true },
      { accessorKey: "notificacion_motivo_1", header: "Motivo Notif. 1", size: 180, enableHiding: true },
      { accessorKey: "notificacion_motivo_2", header: "Motivo Notif. 2", size: 180, enableHiding: true },
      { accessorKey: "notificacion_motivo_3", header: "Motivo Notif. 3", size: 180, enableHiding: true },

      { accessorKey: "acta_comprobacion_num", header: "Acta Comprobación", size: 150, enableHiding: true },
      { accessorKey: "comprobacion_motivo", header: "Motivo Comprob.", size: 180, enableHiding: true },

      { accessorKey: "acta_clausura_num", header: "Acta Clausura", size: 150, enableHiding: true },
      { accessorKey: "acta_decomiso_num", header: "Acta Decomiso", size: 150, enableHiding: true },
      { accessorKey: "decomiso_kilos_total", header: "Kilos Decomisados", size: 150, enableHiding: true },

      { accessorKey: "expediente_numero", header: "Expediente Nro", size: 150, enableHiding: true },
      { accessorKey: "expediente_anio", header: "Expediente Año", size: 120, enableHiding: true },

      { accessorKey: "oficio_numero", header: "Oficio Nro", size: 120, enableHiding: true },
      { accessorKey: "oficio_anio", header: "Oficio Año", size: 120, enableHiding: true },
      { accessorKey: "oficio_causa", header: "Oficio Causa", size: 180, enableHiding: true },
    ];
    return [...composite, ...detailColumns, ...extraColumns];
  }, [extraColumns, numeroHeader]);

  const columnOrder = useMemo(
    () => [
      "mrt-row-select",
      ...(hideRowActions ? [] : ["mrt-row-actions"]),
      ...columns
        .map((col) => {
          const def = col as MRT_ColumnDef<IActuacionListItem> & { id?: string };
          if (def.accessorKey != null) return String(def.accessorKey);
          if (def.id != null) return String(def.id);
          return "";
        })
        .filter(Boolean),
    ],
    [columns, hideRowActions]
  );

  /** Objeto estable: un `initialState` nuevo cada render puede hacer que MRT re-sincronice estado interno sin fin. */
  const tableInitialState = useMemo(
    () => ({
      columnOrder,
      columnVisibility: {
        id: false,
        nombre_local: false,
        orden_trabajo_numero: false,
        fecha_actuacion: false,
        tipo_actuacion: false,
        contraproducencia: false,
        rubro_nombre: false,
        inspectores_texto: false,
        inspector1: false,
        inspector2: false,
        inspector3: false,
        calle: false,
        numero: false,
        doc_nro: false,
        contrib_apellido: false,
        contrib_nombre: false,
        razon_social: false,
        ec5_uuid: false,
        acta_inspeccion_num: false,
        acta_notificacion_num: false,
        acta_comprobacion_num: false,
        notificacion_motivo_1: false,
        notificacion_motivo_2: false,
        notificacion_motivo_3: false,
        comprobacion_motivo: false,
        acta_clausura_num: false,
        acta_decomiso_num: false,
        decomiso_kilos_total: false,
        expediente_numero: false,
        expediente_anio: false,
        oficio_numero: false,
        oficio_anio: false,
        oficio_causa: false,
        ...Object.fromEntries(ACTUACIONES_COMPOSITE_COLUMN_IDS.map((k) => [k, true])),
        ...initialColumnVisibility,
      },
      density: "compact" as const,
    }),
    [columnOrder, initialColumnVisibility]
  );

  const muiTableBodyCellPropsMerged = useMemo(
    () =>
      mergeMrtBodyCellPropsWithActuacionesPreset(DARK_TABLE_CONFIG.muiTableBodyCellProps, ({ row, column }) => {
        const rid = Number((row.original as IActuacionListItem).id);
        const err = rowErrors[rid]?.[String(column.id)];
        if (!err) return;
        return { sx: { backgroundColor: "rgba(255, 68, 68, 0.15)" } };
      }),
    [rowErrors]
  );

  const handleOpenRowDetalle = useCallback(
    (original: IActuacionListItem) => {
      void loadActuacionDetalle(original, "view");
    },
    [loadActuacionDetalle]
  );

  const handleOpenInspectorEdit = useCallback(
    (original: IActuacionListItem) => {
      void loadActuacionDetalle(original, "edit");
    },
    [loadActuacionDetalle]
  );

  const handleOpenInspectorFotos = useCallback(
    (original: IActuacionListItem) => {
      void loadActuacionDetalle(original, "fotos");
    },
    [loadActuacionDetalle]
  );

  const handleOpenInspectorVerTrabajo = useCallback(
    (original: IActuacionListItem) => {
      void loadActuacionDetalle(original, "view");
    },
    [loadActuacionDetalle]
  );

  const handleRequestPhotosOnlyFromDetalle = useCallback(() => {
    if (!editDraft) return;
    const row = editDraft;
    handleCloseEditDialog();
    void loadActuacionDetalle(row, "fotos");
  }, [editDraft, handleCloseEditDialog, loadActuacionDetalle]);

  const renderRowActionsCb = useCallback(
    ({ row }: { row: MRT_Row<IActuacionListItem> }) => (
      <Box sx={{ display: "flex", gap: "0.5rem" }}>
        {inspectorSelfService ? (
          <>
            <Tooltip title="Editar datos">
              <IconButton
                sx={{
                  color: COLORS.white,
                  "&:hover": { color: COLORS.primary, backgroundColor: "rgba(1, 102, 255, 0.15)" },
                }}
                onClick={() => handleOpenInspectorEdit(row.original)}
              >
                <EditIcon />
              </IconButton>
            </Tooltip>
            {inspectorRowOffersPhotoUpload(row.original) ? (
              <Tooltip title="Cargar más fotos">
                <IconButton
                  sx={{
                    color: COLORS.white,
                    "&:hover": { color: COLORS.primary, backgroundColor: "rgba(1, 102, 255, 0.15)" },
                  }}
                  onClick={() => handleOpenInspectorFotos(row.original)}
                >
                  <PhotoCameraIcon />
                </IconButton>
              </Tooltip>
            ) : null}
            <Tooltip title="Ver trabajo">
              <IconButton
                sx={{
                  color: COLORS.white,
                  "&:hover": { color: COLORS.primary, backgroundColor: "rgba(1, 102, 255, 0.15)" },
                }}
                onClick={() => handleOpenInspectorVerTrabajo(row.original)}
              >
                <VisibilityIcon />
              </IconButton>
            </Tooltip>
          </>
        ) : (
          <>
            <Tooltip title="Ver detalle">
              <IconButton
                sx={{
                  color: COLORS.white,
                  transition: "color 0.2s ease, background-color 0.2s ease",
                  "&:hover": { color: COLORS.primary, backgroundColor: "rgba(1, 102, 255, 0.15)" },
                }}
                onClick={() => handleOpenRowDetalle(row.original)}
              >
                <VisibilityIcon />
              </IconButton>
            </Tooltip>

            {!hideDeleteAction && (
              <Tooltip title="Eliminar">
                <IconButton
                  sx={{
                    color: COLORS.white,
                    transition: "color 0.2s ease, background-color 0.2s ease",
                    "&:hover": { color: "#ff4444", backgroundColor: "rgba(255, 68, 68, 0.15)" },
                  }}
                  onClick={() => setDeleteConfirmActuacionId(Number(row.original.id))}
                >
                  <DeleteIcon />
                </IconButton>
              </Tooltip>
            )}
          </>
        )}
      </Box>
    ),
    [
      handleOpenInspectorEdit,
      handleOpenInspectorFotos,
      handleOpenInspectorVerTrabajo,
      handleOpenRowDetalle,
      hideDeleteAction,
      inspectorSelfService,
    ]
  );

  const renderTopToolbarCustomActionsCb = useCallback(
    ({ table }: { table: Parameters<typeof TablaExportButtons>[0]["table"] }) => {
      if (exportToolbar !== undefined) {
        return exportToolbar;
      }
      // Con paginación server, `data` es solo la página actual: no export MRT engañoso.
      if (listadoServidor) {
        return null;
      }
      return (
        <TablaExportButtons table={table} filePrefix="actuaciones" includeSelectionExport={false} />
      );
    },
    [exportToolbar, listadoServidor]
  );

  const table = useMaterialReactTable({
    ...DARK_TABLE_CONFIG,
    columns,
    data,
    /** La grilla es solo lectura; `enableEditing` (prop) solo habilita el botón y el diálogo. */
    enableEditing: false,
    /** G1c: export por modal/rango — la selección de filas ya no aplica en Actuaciones. */
    enableRowSelection: false,
    enableSelectAll: false,
    enableSorting: true,
    enableColumnFilters: true,
    enableGlobalFilter: false,
    enableRowActions: !hideRowActions,
    /** Acciones a la izquierda (primera columna de datos cuando no hay selección). */
    positionActionsColumn: "first",
    enableHiding: true,
    /** Reparte ancho y reduce scroll horizontal en vista principal (F2.4). */
    layoutMode: "grid",
    ...(listadoServidor
      ? {
          manualPagination: true,
          rowCount: listadoServidor.totalRowCount,
          onPaginationChange: (updater) => {
            const prev = {
              pageIndex: listadoServidor.page - 1,
              pageSize: listadoServidor.pageSize,
            };
            const next = typeof updater === "function" ? updater(prev) : updater;
            listadoServidor.onPageChange(next.pageIndex + 1, next.pageSize);
          },
          state: {
            pagination: {
              pageIndex: listadoServidor.page - 1,
              pageSize: listadoServidor.pageSize,
            },
          },
        }
      : {}),
    displayColumnDefOptions: {
      ...(!hideRowActions
        ? {
            "mrt-row-actions": {
              size: 80,
              grow: false,
            },
          }
        : {}),
    },

    muiTableBodyCellProps: muiTableBodyCellPropsMerged,

    initialState: tableInitialState,

    renderRowActions: hideRowActions ? undefined : renderRowActionsCb,

    renderTopToolbarCustomActions: renderTopToolbarCustomActionsCb,
  });

  if (loading) {
    return (
      <Box sx={{ padding: "40px", textAlign: "center" }}>
        <Typography sx={loadingStyles}>Cargando actuaciones...</Typography>
      </Box>
    );
  }

  return (
    <Box>
      {hasBloqueoExpediente && (
        <Alert severity="info" sx={{ mb: 1.5 }} variant="outlined">
          Hay actuaciones con notificación o comprobación bloqueadas: ya tienen expediente asociado.
          Esos campos no se pueden editar desde esta vista (el servidor también rechaza el cambio).
        </Alert>
      )}
      {exportToolbar && !isDesktopTable ? (
        <Box sx={{ mb: 1.5, minWidth: 0 }}>{exportToolbar}</Box>
      ) : null}

      {isDesktopTable ? (
        <AnimatedTable isRefreshing={isRefreshing}>
          <MaterialReactTable table={table} />
        </AnimatedTable>
      ) : (
        <ActuacionesGestionMobileCardList
          rows={data}
          loading={loading}
          hideRowActions={hideRowActions}
          listadoServidor={listadoServidor}
          inspectorSelfService={inspectorSelfService}
          onOpenDetalle={handleOpenRowDetalle}
          onOpenInspectorEdit={handleOpenInspectorEdit}
          onOpenInspectorFotos={handleOpenInspectorFotos}
          onOpenInspectorVerTrabajo={handleOpenInspectorVerTrabajo}
        />
      )}
      {isDesktopTable ? <GridLegend /> : null}

      {editDraft && (
        <ActuacionDetalleDialog
          open
          draft={editDraft}
          fieldErrors={rowErrors[editDraft.id] ?? EMPTY_ACTUACION_FIELD_ERRORS}
          saving={editSaving}
          detailLoading={editDetalleLoading}
          catalogs={catalogs}
          catalogsLoading={catalogsLoading}
          catalogsError={catalogsError}
          readOnlyColumns={readOnlyColumns}
          numeroEditorLabel={numeroEditorLabel}
          canEdit={enableEditing}
          inspectorSelfService={inspectorSelfService}
          initialEditing={detalleInitialEditing}
          inspectorVerTrabajoMode={inspectorVerTrabajoMode}
          onRequestPhotosOnly={
            inspectorSelfService ? handleRequestPhotosOnlyFromDetalle : undefined
          }
          onClose={handleCloseEditDialog}
          onDraftChange={handleEditDraftChange}
          onSave={handleDialogSave}
          onEditSaveSessionEnd={handleEditSaveSessionEnd}
        />
      )}

      {fotosDraft ? (
        <InspectorCargarFotosDialog
          open
          draft={fotosDraft}
          detailLoading={fotosDetalleLoading}
          onClose={handleCloseFotosDialog}
        />
      ) : null}

      <ConfirmDialog
        open={deleteConfirmActuacionId !== null}
        onClose={() => setDeleteConfirmActuacionId(null)}
        onConfirm={async () => {
          if (deleteConfirmActuacionId == null) return;
          const id = deleteConfirmActuacionId;
          try {
            await performDeleteRow(id);
          } finally {
            setDeleteConfirmActuacionId(null);
          }
        }}
        title="Eliminar actuación"
        destructive
        loading={deleteInProgress}
        confirmLabel="Eliminar"
      >
        ¿Estás seguro de eliminar este registro? Esta acción no se puede deshacer desde esta vista.
      </ConfirmDialog>
    </Box>
  );
};

export default TablaActuaciones;
