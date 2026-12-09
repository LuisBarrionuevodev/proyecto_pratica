import { useMemo } from "react";
import { Box, Tooltip, Typography } from "@mui/material";
import {
  MaterialReactTable,
  useMaterialReactTable,
  type MRT_ColumnDef,
} from "material-react-table";

import type { ICompletarTrabajoPendienteRow } from "../../../api/completarTrabajoApi";
import {
  BandejaDomicilioYRubroCell,
  BandejaEllipsisCell,
  BandejaFechaYChipOtCell,
  BandejaSegmentChipsCell,
  BANDEJA_MRT_READ_ONLY_TABLE_PROPS,
} from "../../Actuaciones/Components/bandejaTableCells";
import { DARK_TABLE_CONFIG } from "../../Actuaciones/styles/actuacionesTableStyles";
import { AppButton } from "../../../ui";
import { completarTrabajoEstadoLabel } from "../utils/completarTrabajosListDisplay";
import {
  completarTrabajoDomicilioLinea,
  completarTrabajoInspectoresNombres,
  completarTrabajoOrigenTipoSegments,
} from "../utils/completarTrabajosListDisplay";
import {
  completarTrabajoAccionListaLabel,
  rowTieneEvidenciasPendientes,
} from "../utils/completarTrabajoMediaPendingDisplay";
import { DataTableMrtShell } from "../../../components/dataTable/DataTableMrtShell";
import { GLASS_COLORS } from "../../../styles/GlassStyles";
import { FONT_FAMILY_UI } from "../../../theme/typography";

function origenTipoAccessor(row: ICompletarTrabajoPendienteRow): string {
  return completarTrabajoOrigenTipoSegments(row).join(" · ") || "—";
}

function equipoSegments(row: ICompletarTrabajoPendienteRow): string[] {
  const segs: string[] = [];
  const grupo = (row.grupo_nombre ?? "").trim();
  if (grupo) segs.push(`Grupo: ${grupo}`);
  segs.push(...completarTrabajoInspectoresNombres(row));
  return segs;
}

function domicilioAccessor(row: ICompletarTrabajoPendienteRow): string {
  const parts = [
    completarTrabajoDomicilioLinea(row),
    (row.rubro_nombre ?? "").trim(),
    (row.nombre_local ?? "").trim(),
  ].filter(Boolean);
  return parts.join(" · ") || "—";
}

export type CompletarTrabajosMRTProps = {
  rows: ICompletarTrabajoPendienteRow[];
  loading: boolean;
  total: number;
  page: number;
  perPage: number;
  onPageChange: (nextPage: number) => void;
  onPerPageChange: (nextPerPage: number) => void;
  /** Abre el modal de completar con la fila seleccionada. */
  onOpenCompletarModal: (row: ICompletarTrabajoPendienteRow) => void;
};

/**
 * Listado resumen (solo lectura). El cierre se hace en `CompletarTrabajoModal`.
 * Columnas compuestas F3.11a (referencia Actuaciones / Comprobación).
 */
export function CompletarTrabajosMRT({
  rows,
  loading,
  total,
  page,
  perPage,
  onPageChange,
  onPerPageChange,
  onOpenCompletarModal,
}: CompletarTrabajosMRTProps) {
  const pagination = useMemo(() => ({ pageIndex: page - 1, pageSize: perPage }), [page, perPage]);

  const columns = useMemo<MRT_ColumnDef<ICompletarTrabajoPendienteRow>[]>(
    () => [
      {
        id: "col_fecha_ot",
        header: "Fecha · OT",
        accessorFn: (row) =>
          [row.fecha_actuacion ?? "", row.orden_trabajo_numero ?? ""].filter(Boolean).join(" "),
        size: 118,
        grow: false,
        Cell: ({ row }) => {
          const r = row.original;
          const fecha = (r.fecha_actuacion ?? "").trim() || "—";
          const ot = (r.orden_trabajo_numero ?? "").trim();
          return <BandejaFechaYChipOtCell fecha={fecha} ot={ot} />;
        },
      },
      {
        id: "col_origen_tipo",
        header: "Origen · tipo",
        accessorFn: origenTipoAccessor,
        size: 168,
        grow: true,
        Cell: ({ row }) => {
          const segs = completarTrabajoOrigenTipoSegments(row.original);
          if (segs.length === 0) {
            return <BandejaEllipsisCell value="—" />;
          }
          return <BandejaSegmentChipsCell segments={segs} />;
        },
      },
      {
        id: "col_domicilio",
        header: "Domicilio",
        accessorFn: domicilioAccessor,
        size: 200,
        grow: true,
        Cell: ({ row }) => {
          const r = row.original;
          const line = completarTrabajoDomicilioLinea(r);
          const nombreLocal = (r.nombre_local ?? "").trim();
          const rubro = r.rubro_nombre;
          if (!nombreLocal) {
            return <BandejaDomicilioYRubroCell domicilioLinea={line} rubro={rubro} />;
          }
          return (
            <Tooltip
              title={`${line}${nombreLocal ? ` · ${nombreLocal}` : ""}`}
              placement="top-start"
              enterDelay={400}
            >
              <Box sx={{ maxWidth: "100%" }}>
                <BandejaDomicilioYRubroCell domicilioLinea={line} rubro={rubro} />
              </Box>
            </Tooltip>
          );
        },
      },
      {
        id: "col_equipo",
        header: "Equipo",
        accessorFn: (row) => equipoSegments(row).join(", "),
        size: 156,
        grow: true,
        Cell: ({ row }) => <BandejaSegmentChipsCell segments={equipoSegments(row.original)} />,
      },
      {
        id: "col_estado",
        header: "Estado",
        accessorFn: (row) => completarTrabajoEstadoLabel(row),
        size: 108,
        grow: false,
        Cell: ({ row }) => (
          <Box>
            <Typography sx={{ fontFamily: FONT_FAMILY_UI, fontSize: "0.8125rem", color: GLASS_COLORS.textPrimary }}>
              {completarTrabajoEstadoLabel(row.original)}
            </Typography>
            {rowTieneEvidenciasPendientes(row.original) ? (
              <Typography
                sx={{
                  fontFamily: FONT_FAMILY_UI,
                  fontSize: "0.6875rem",
                  fontWeight: 700,
                  letterSpacing: "0.04em",
                  textTransform: "uppercase",
                  color: GLASS_COLORS.primary,
                  mt: 0.25,
                }}
              >
                Fotos pendientes
              </Typography>
            ) : null}
          </Box>
        ),
      },
      {
        id: "col_completar",
        header: "",
        size: 120,
        grow: false,
        enableSorting: false,
        Cell: ({ row }) => (
          <AppButton
            dsVariant="primary"
            dsSize="sm"
            disabled={loading}
            onClick={() => onOpenCompletarModal(row.original)}
          >
            {completarTrabajoAccionListaLabel(row.original)}
          </AppButton>
        ),
      },
    ],
    [loading, onOpenCompletarModal]
  );

  const table = useMaterialReactTable({
    ...DARK_TABLE_CONFIG,
    ...BANDEJA_MRT_READ_ONLY_TABLE_PROPS,
    enableEditing: false,
    enableRowSelection: false,
    enableSelectAll: false,
    enableColumnFilters: false,
    enableGlobalFilter: false,
    enablePagination: true,
    enableSorting: true,
    layoutMode: "grid",
    muiTableContainerProps: {
      sx: {
        ...((DARK_TABLE_CONFIG.muiTableContainerProps as { sx?: object })?.sx ?? {}),
        maxHeight: "calc(100vh - 280px)",
      },
    },
    columns,
    data: rows,
    getRowId: (r) => String(r.ruta_item_id),
    enableRowActions: false,
    manualPagination: true,
    rowCount: total,
    state: {
      pagination,
      isLoading: loading,
      showProgressBars: loading,
    },
    onPaginationChange: (updaterOrValue) => {
      const next =
        typeof updaterOrValue === "function" ? updaterOrValue(pagination) : updaterOrValue;
      if (next.pageIndex !== pagination.pageIndex) onPageChange(next.pageIndex + 1);
      if (next.pageSize !== pagination.pageSize) onPerPageChange(next.pageSize);
    },
    initialState: {
      density: "compact",
    },
  });

  return (
    <DataTableMrtShell
      loading={loading}
      loadingMode="progress"
      footer={
        <Typography
          variant="caption"
          sx={{
            fontFamily: FONT_FAMILY_UI,
            color: GLASS_COLORS.textMuted,
            display: "block",
          }}
        >
          Completar abre el formulario. Subir fotos es para un trabajo ya guardado con carga incompleta.
          OT y domicilio identifican el trabajo. Sin contraproducencia = visita realizada.
        </Typography>
      }
    >
      <MaterialReactTable table={table} />
    </DataTableMrtShell>
  );
}
