import { useEffect, useState } from "react";
import { Box, Stack, Typography } from "@mui/material";

import {
  actualizarCierreAdministrativo,
  anularCierreAdministrativo,
  fetchCierreAdministrativo,
  MOTIVOS_CIERRE_ADMINISTRATIVO,
  type ICierreAdministrativo,
  type MotivoCierreAdministrativo,
} from "../../../api/actuacionesPendientesApi";
import type { IActuacionesPendientesItem } from "../../../api/actuacionesPendientesApi";
import { CrudFormSlot } from "../../../components/crudDialog";
import { useAppFeedback } from "../../../components/feedback";
import { AppButton, AppSelect, AppTextField, ConfirmDialog } from "../../../ui";
import {
  DocumentalBloque,
  DocumentalFila,
} from "../../ActasComprobacion/components/comprobacionOperativoBlocks";
import { cierreNotificacionFilas } from "../utils/seguimientoNotificacionLabels";

function detalleError(e: unknown): string {
  if (e && typeof e === "object" && "response" in e) {
    const detail = (e as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    if (typeof detail === "string" && detail.trim()) return detail;
  }
  return "No se pudo completar la operación.";
}

export const CIERRE_ELIMINAR_CONFIRMACION =
  "Eliminar anula el cierre y conserva el antecedente. La notificación vuelve a gestionarse según su plazo y si hay una solicitud de inspección vigente. No se cambian los plazos, las solicitudes ni las rutas.";

export const CIERRE_LIBERAR_EXPEDIENTE_CONFIRMACION =
  "Se borran el número y la fecha de este cierre. El número queda libre para otra notificación y el cierre sigue vigente.";

function motivoInicial(cierre: ICierreAdministrativo): MotivoCierreAdministrativo {
  const conocido = MOTIVOS_CIERRE_ADMINISTRATIVO.some((item) => item.value === cierre.motivo);
  return conocido ? (cierre.motivo as MotivoCierreAdministrativo) : "OTRO";
}

function formaCierre(cierre: ICierreAdministrativo): string {
  return cierre.motivo === "DOCUMENTACION_PRESENTADA"
    ? "Faltas subsanadas (por documentación presentada)"
    : "Cierre administrativo";
}

function expedienteTexto(cierre: ICierreAdministrativo): string | null {
  if (!cierre.numero_expediente) return null;
  return cierre.anio_expediente
    ? `${cierre.numero_expediente}/${cierre.anio_expediente}`
    : cierre.numero_expediente;
}

/**
 * Mismos botones que una prórroga o una solicitud: Editar corrige, Eliminar anula.
 * Liberar el expediente se confirma desde la edición y no reabre el trámite.
 */
export function CierreAdministrativoAcciones({
  puedeEditar,
  puedeEliminar,
  onEditar,
  onEliminar,
}: {
  puedeEditar: boolean;
  puedeEliminar: boolean;
  onEditar: () => void;
  onEliminar: () => void;
}) {
  if (!puedeEditar && !puedeEliminar) return null;
  return (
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
      {puedeEditar ? (
        <AppButton dsVariant="primary" dsSize="sm" onClick={onEditar}>
          Editar
        </AppButton>
      ) : null}
      {puedeEliminar ? (
        <AppButton dsVariant="danger" dsSize="sm" onClick={onEliminar}>
          Eliminar
        </AppButton>
      ) : null}
    </Box>
  );
}

/**
 * Consulta o edición del cierre en la misma sección.
 * En edición reemplaza motivo y expediente; fecha y responsable siguen como registro.
 */
export function CierreAdministrativoCuerpo({
  cierre,
  editando,
  motivo,
  numero,
  fecha,
  saving,
  onMotivoChange,
  onNumeroChange,
  onFechaChange,
  onEditar,
  onEliminar,
  onGuardar,
  onCancelar,
}: {
  cierre: ICierreAdministrativo;
  editando: boolean;
  motivo: MotivoCierreAdministrativo;
  numero: string;
  fecha: string;
  saving: boolean;
  onMotivoChange: (v: MotivoCierreAdministrativo) => void;
  onNumeroChange: (v: string) => void;
  onFechaChange: (v: string) => void;
  onEditar: () => void;
  onEliminar: () => void;
  onGuardar: () => void;
  onCancelar: () => void;
}) {
  const forma = formaCierre(cierre);
  const expediente = expedienteTexto(cierre);
  return (
    <DocumentalBloque overline={forma} layout="stack">
      {editando ? null : <DocumentalFila etiqueta="Forma de cierre" valor={forma} />}
      {editando ? (
        <AppSelect
          appearance="glass"
          label="Motivo del cierre"
          value={motivo}
          onChange={(e) => onMotivoChange(e.target.value as MotivoCierreAdministrativo)}
          fullWidth
          disabled={saving}
          options={MOTIVOS_CIERRE_ADMINISTRATIVO.map((item) => ({
            value: item.value,
            label: item.label,
          }))}
        />
      ) : (
        <DocumentalFila etiqueta="Motivo" valor={cierre.motivo_etiqueta} />
      )}
      <DocumentalFila etiqueta="Fecha" valor={(cierre.created_at ?? "").slice(0, 10) || "—"} />
      <DocumentalFila etiqueta="Responsable" valor={cierre.created_by_username || "—"} />
      {editando ? (
        <Stack spacing={1.25} sx={{ mt: 0.5 }}>
          <CrudFormSlot label="Número de expediente" mode="edit">
            <AppTextField
              appearance="glass"
              label="Número de expediente"
              value={numero}
              onChange={(e) => onNumeroChange(e.target.value)}
              fullWidth
              disabled={saving}
            />
          </CrudFormSlot>
          <CrudFormSlot label="Fecha de expediente" mode="edit">
            <AppTextField
              appearance="glass"
              label="Fecha de expediente"
              type="date"
              value={fecha}
              onChange={(e) => onFechaChange(e.target.value)}
              InputLabelProps={{ shrink: true }}
              fullWidth
              disabled={saving}
            />
          </CrudFormSlot>
          <Typography variant="caption" sx={{ opacity: 0.8 }}>
            Guardar corrige el motivo y el expediente. Si dejás número y fecha vacíos, se
            pide confirmación para liberar el número. La notificación sigue cerrada.
          </Typography>
          <Stack direction="row" spacing={1} justifyContent="flex-end">
            <AppButton dsVariant="ghost" dsSize="sm" disabled={saving} onClick={onCancelar}>
              Cancelar
            </AppButton>
            <AppButton dsVariant="primary" dsSize="sm" disabled={saving} onClick={onGuardar}>
              Guardar
            </AppButton>
          </Stack>
        </Stack>
      ) : (
        <>
          {expediente ? <DocumentalFila etiqueta="Expediente" valor={expediente} /> : null}
          <CierreAdministrativoAcciones
            puedeEditar={cierre.puede_editar}
            puedeEliminar={cierre.puede_anular}
            onEditar={onEditar}
            onEliminar={onEliminar}
          />
        </>
      )}
    </DocumentalBloque>
  );
}

/**
 * Detalle, edición y anulación del cierre en el historial.
 * Eliminar pide confirmación: anula el cierre y conserva el antecedente.
 * Vaciar el expediente pide otra confirmación y deja el cierre vigente.
 */
export function CierreAdministrativoHistorial({
  open,
  actuacionId,
  row,
  onMutacion,
}: {
  open: boolean;
  actuacionId: number;
  row: IActuacionesPendientesItem;
  onMutacion: (mensaje: string) => void | Promise<void>;
}) {
  const [cierre, setCierre] = useState<ICierreAdministrativo | null>(null);
  const [editando, setEditando] = useState(false);
  const [motivo, setMotivo] = useState<MotivoCierreAdministrativo>("DOCUMENTACION_PRESENTADA");
  const [numero, setNumero] = useState("");
  const [fecha, setFecha] = useState("");
  const [saving, setSaving] = useState(false);
  const feedback = useAppFeedback();
  const [confirmarAnular, setConfirmarAnular] = useState(false);
  const [confirmarLiberar, setConfirmarLiberar] = useState(false);

  useEffect(() => {
    if (!open) {
      setCierre(null);
      setEditando(false);
      return;
    }
    let cancelled = false;
    void fetchCierreAdministrativo(actuacionId)
      .then((data) => {
        if (!cancelled) setCierre(data.cierre);
      })
      .catch(() => {
        if (!cancelled) setCierre(null);
      });
    return () => {
      cancelled = true;
    };
  }, [open, actuacionId]);

  const cargarCamposDesdeCierre = (fila: ICierreAdministrativo) => {
    setMotivo(motivoInicial(fila));
    setNumero(fila.numero_expediente ?? "");
    setFecha((fila.fecha_expediente ?? "").slice(0, 10));
  };

  const empezarEdicion = () => {
    if (!cierre) return;
    cargarCamposDesdeCierre(cierre);
    setEditando(true);
  };

  const cancelarEdicion = () => {
    if (cierre) cargarCamposDesdeCierre(cierre);
    setEditando(false);
  };

  const guardar = async (liberarExpediente = false) => {
    if (!cierre) return;
    const hayNumero = numero.trim() !== "";
    const hayFecha = fecha.trim() !== "";
    if (hayNumero !== hayFecha) {
      feedback.error("Si corregís el expediente, completá número y fecha.");
      return;
    }
    if (!hayNumero && !hayFecha && cierre.expediente_id != null && !liberarExpediente) {
      setConfirmarLiberar(true);
      return;
    }
    setSaving(true);
    try {
      await actualizarCierreAdministrativo(actuacionId, {
        motivo,
        numero_expediente: hayNumero ? numero.trim() : null,
        fecha_expediente: hayFecha ? fecha : null,
        quitar_expediente: liberarExpediente,
      });
      setConfirmarLiberar(false);
      setEditando(false);
      await onMutacion(
        liberarExpediente
          ? "Se liberó el número. El cierre sigue vigente."
          : "Cierre administrativo actualizado. La notificación sigue cerrada."
      );
    } catch (e: unknown) {
      feedback.error(detalleError(e));
      setConfirmarLiberar(false);
    } finally {
      setSaving(false);
    }
  };

  if (!cierre) {
    return (
      <DocumentalBloque overline="Reinspección y cierre">
        {cierreNotificacionFilas(row).map((fila) => (
          <DocumentalFila key={fila.etiqueta} etiqueta={fila.etiqueta} valor={fila.valor} />
        ))}
      </DocumentalBloque>
    );
  }

  return (
    <>
      <CierreAdministrativoCuerpo
        cierre={cierre}
        editando={editando}
        motivo={motivo}
        numero={numero}
        fecha={fecha}
        saving={saving}
        onMotivoChange={setMotivo}
        onNumeroChange={setNumero}
        onFechaChange={setFecha}
        onEditar={empezarEdicion}
        onEliminar={() => setConfirmarAnular(true)}
        onGuardar={() => void guardar()}
        onCancelar={cancelarEdicion}
      />
      <ConfirmDialog
        open={confirmarAnular}
        destructive
        loading={saving}
        title="Eliminar cierre"
        confirmLabel="Eliminar"
        onClose={() => {
          if (!saving) setConfirmarAnular(false);
        }}
        onConfirm={async () => {
          setSaving(true);
          try {
            await anularCierreAdministrativo(actuacionId);
            setConfirmarAnular(false);
            await onMutacion(
              "Se anuló el cierre. La notificación vuelve a gestionarse y no queda asignada a una ruta."
            );
          } catch (e: unknown) {
            feedback.error(detalleError(e));
            setConfirmarAnular(false);
          } finally {
            setSaving(false);
          }
        }}
      >
        <Typography variant="body2">{CIERRE_ELIMINAR_CONFIRMACION}</Typography>
      </ConfirmDialog>
      <ConfirmDialog
        open={confirmarLiberar}
        loading={saving}
        title="Liberar expediente"
        confirmLabel="Liberar número"
        onClose={() => {
          if (!saving) setConfirmarLiberar(false);
        }}
        onConfirm={() => guardar(true)}
      >
        <Typography variant="body2">{CIERRE_LIBERAR_EXPEDIENTE_CONFIRMACION}</Typography>
      </ConfirmDialog>
    </>
  );
}
