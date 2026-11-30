/** @jsxImportSource react */
import { useCallback, useRef, useState } from "react";
import { Box, CircularProgress, Typography } from "@mui/material";
import type { IActuacionListItem } from "../../../api/actuacionesListApi";
import { useAppFeedback } from "../../../components/feedback";
import {
  ActuacionMediaGallery,
  type ActuacionMediaGalleryHandle,
} from "../../../features/media/components/ActuacionMediaGallery";
import { MediaUploadPanelErrorBoundary } from "../../../features/media/components/MediaUploadPanelErrorBoundary";
import {
  manualMediaSavePrimaryLabel,
  shouldCloseInspectorFotosModalAfterSave,
} from "../../../features/media/utils/actuacionManualMediaSave";
import { AppButton, ConfirmDialog } from "../../../ui";
import {
  CrudDialogActions,
  CrudDialogHeader,
  CrudGlassDialog,
} from "../../../components/crudDialog";
import { formatCrudDialogOtReference } from "../../../components/crudDialog/crudDialogReference";
import { MENSAJE_FOTOS_SIN_RUTA_ITEM } from "../utils/actuacionInspectorPhotoAccess";

export type InspectorCargarFotosDialogProps = {
  open: boolean;
  draft: IActuacionListItem;
  detailLoading?: boolean;
  onClose: () => void;
  disablePortal?: boolean;
};

function fotosHeaderReference(draft: IActuacionListItem): string {
  const ot = formatCrudDialogOtReference(draft.orden_trabajo_numero) ?? `Actuación #${draft.id}`;
  const year = String(draft.fecha_actuacion ?? "").match(/^(\d{4})/)?.[1];
  return year && ot.startsWith("OT ") ? `${ot} · ${year}` : ot;
}

/**
 * Modal exclusivo de fotos para Inspector (Mis trabajos). Subida manual con GUARDAR FOTOS.
 */
export function InspectorCargarFotosDialog({
  open,
  draft,
  detailLoading = false,
  onClose,
  disablePortal,
}: InspectorCargarFotosDialogProps) {
  const feedback = useAppFeedback();
  const galleryRef = useRef<ActuacionMediaGalleryHandle | null>(null);
  const [saving, setSaving] = useState(false);
  const [discardConfirmOpen, setDiscardConfirmOpen] = useState(false);
  const [queueStats, setQueueStats] = useState({ uploadable: 0, hasRetryable: false });

  const rutaItemId = draft.ruta_item_id ?? null;

  const tryClose = useCallback(() => {
    const gallery = galleryRef.current;
    if (gallery?.isUploadInProgress()) return;
    const pending = gallery?.pendingSaveCount() ?? 0;
    if (pending > 0) {
      setDiscardConfirmOpen(true);
      return;
    }
    onClose();
  }, [onClose]);

  const handleGuardarFotos = useCallback(async () => {
    const gallery = galleryRef.current;
    if (!gallery || gallery.isUploadInProgress()) return;
    const pending = gallery.pendingSaveCount();
    if (pending === 0) {
      feedback.info("Seleccioná fotos para guardar.");
      return;
    }
    gallery.scrollUploadPanelIntoView();
    setSaving(true);
    try {
      const outcome = await gallery.saveQueuedPhotos();
      if (shouldCloseInspectorFotosModalAfterSave(outcome)) {
        feedback.success("Fotos guardadas correctamente.");
        onClose();
      }
    } finally {
      setSaving(false);
    }
  }, [feedback, onClose]);

  const uploadBusy = saving || (galleryRef.current?.isUploadInProgress() ?? false);

  return (
    <>
      <CrudGlassDialog
        open={open}
        disablePortal={disablePortal}
        hideBackdrop={disablePortal}
        onClose={(_e, _reason) => tryClose()}
        onCloseButtonClick={tryClose}
        maxWidth="md"
        mobileFullScreen
        title={
          <CrudDialogHeader
            titulo="Cargar más fotos"
            subtitulo="Seleccioná fotos y guardalas cuando estés listo"
            reference={fotosHeaderReference(draft)}
            referenceProminent
          />
        }
        actions={
          <CrudDialogActions
            mode="edit"
            loading={detailLoading || uploadBusy}
            saveLabel={manualMediaSavePrimaryLabel(queueStats.uploadable, queueStats.hasRetryable)}
            onSave={() => void handleGuardarFotos()}
            saveDisabled={detailLoading || uploadBusy || rutaItemId == null}
            extraActions={
              <AppButton dsVariant="ghost" dsSize="sm" onClick={tryClose} disabled={uploadBusy}>
                Volver
              </AppButton>
            }
          />
        }
      >
        <Box sx={{ position: "relative" }}>
          {detailLoading ? (
            <Box sx={{ display: "flex", justifyContent: "center", py: 4 }}>
              <CircularProgress size={28} />
            </Box>
          ) : rutaItemId == null ? (
            <Typography variant="body2" sx={{ py: 2 }}>
              {MENSAJE_FOTOS_SIN_RUTA_ITEM}
            </Typography>
          ) : (
            <MediaUploadPanelErrorBoundary
              resetKey={rutaItemId}
              rutaItemId={rutaItemId}
              onClosePanel={tryClose}
            >
              <ActuacionMediaGallery
                ref={galleryRef}
                rutaItemId={rutaItemId}
                readOnly={false}
                hideTitle
                manualSave
                onQueueStatsChange={setQueueStats}
              />
            </MediaUploadPanelErrorBoundary>
          )}
        </Box>
      </CrudGlassDialog>

      <ConfirmDialog
        open={discardConfirmOpen}
        onClose={() => setDiscardConfirmOpen(false)}
        onConfirm={() => {
          galleryRef.current?.discardLocalQueue();
          setDiscardConfirmOpen(false);
          onClose();
        }}
        title="¿Salir sin guardar las fotos seleccionadas?"
        confirmLabel="Salir sin guardar"
        cancelLabel="Seguir cargando"
      >
        Las fotos elegidas todavía no se subieron.
      </ConfirmDialog>
    </>
  );
}
