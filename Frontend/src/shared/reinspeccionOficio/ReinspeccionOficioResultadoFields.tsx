import { Box, Stack } from "@mui/material";

import { AppSelect } from "../../ui";
import {
  OFICIO_CUMPLE_OPTS,
  UI_CONTRAPRODUCENCIA,
  oficioResultadoPrincipalOpts,
} from "../../Containers/CompletarTrabajos/utils/completarTrabajoReinspeccionOficioUi";
import {
  REALIZO_NUEVA_INSPECCION_OPTS,
} from "../../Containers/CompletarTrabajos/utils/completarTrabajoTipoIniciadorUi";
import type { ReinspeccionOficioCumplimientoUi } from "./resolveReinspeccionOficioFormContext";
import {
  VERIFICAR_ESTADO_OPTS,
  type VerificarEstadoOperativo,
} from "./verificarEstadoOperativo";

export type ReinspeccionOficioResultadoFieldsProps = {
  esRatificacion: boolean;
  esVerificar: boolean;
  /** Subtipo de actuación (clausura / decomiso) para armar el select. */
  tipoActuacionOficio?: string | null;
  resultadoPersistido?: string | null;
  subtipoReadonly?: boolean;
  subtipoLabel?: string;
  cumplimientoUi: ReinspeccionOficioCumplimientoUi;
  onCumplimientoUiChange: (v: ReinspeccionOficioCumplimientoUi) => void;
  contraproducencia: string;
  onContraproducenciaChange: (v: string) => void;
  contraOptions: { value: string; label: string }[];
  realizoNuevaInspeccion: "" | "si" | "no";
  onRealizoNuevaInspeccionChange: (v: "" | "si" | "no") => void;
  /** Estado operativo unificado Verificar (Editar Actuación). */
  verificarEstadoOperativo?: VerificarEstadoOperativo;
  onVerificarEstadoOperativoChange?: (v: VerificarEstadoOperativo) => void;
  fieldErrors?: Record<string, string>;
  disabled?: boolean;
  /** Completar Trabajo muestra contraproducencia en bloque aparte cuando Verificar = No. */
  verificarContraExterna?: boolean;
};

/**
 * Campos compartidos de resultado operativo para reinspección por oficio.
 * Sin submit: el padre maneja lifecycle y endpoints.
 */
export function ReinspeccionOficioResultadoFields({
  esRatificacion,
  esVerificar,
  tipoActuacionOficio,
  resultadoPersistido,
  cumplimientoUi,
  onCumplimientoUiChange,
  contraproducencia,
  onContraproducenciaChange,
  contraOptions,
  realizoNuevaInspeccion,
  onRealizoNuevaInspeccionChange,
  verificarEstadoOperativo = "",
  onVerificarEstadoOperativoChange,
  fieldErrors = {},
  disabled = false,
  verificarContraExterna = false,
}: ReinspeccionOficioResultadoFieldsProps) {
  const fe = (k: string) => fieldErrors[k] ?? "";
  const usaEstadoOperativoVerificar = esVerificar && !verificarContraExterna && onVerificarEstadoOperativoChange;

  return (
    <Stack spacing={2} component="div">
      {esRatificacion ? (
        <>
          <AppSelect
            appearance="glass"
            label="¿Dio cumplimiento?"
            value={cumplimientoUi}
            onChange={(e) =>
              onCumplimientoUiChange((e.target.value as ReinspeccionOficioCumplimientoUi) || "")
            }
            fullWidth
            options={oficioResultadoPrincipalOpts(tipoActuacionOficio, resultadoPersistido)}
            disabled={disabled}
            error={Boolean(fe("resultado_cumplimiento_oficio"))}
            helperText={
              fe("resultado_cumplimiento_oficio") ||
              "El Sí cierra y cuenta como ratificación. Los No principales cuentan como visita realizada; solo «trámites» deja el oficio pendiente."
            }
          />
          {cumplimientoUi === UI_CONTRAPRODUCENCIA ? (
            <AppSelect
              appearance="glass"
              label="Contraproducencia"
              value={contraproducencia}
              onChange={(e) => onContraproducenciaChange(e.target.value as string)}
              fullWidth
              options={[{ value: "", label: "—" }, ...contraOptions]}
              disabled={disabled}
              error={Boolean(fe("contraproducencia"))}
              helperText={fe("contraproducencia") || undefined}
            />
          ) : null}
        </>
      ) : null}

      {esVerificar && usaEstadoOperativoVerificar ? (
        <Box>
          <AppSelect
            appearance="glass"
            label="Resultado de la verificación"
            value={verificarEstadoOperativo}
            onChange={(e) =>
              onVerificarEstadoOperativoChange((e.target.value as VerificarEstadoOperativo) || "")
            }
            fullWidth
            options={VERIFICAR_ESTADO_OPTS}
            disabled={disabled}
            error={Boolean(fe("verificar_estado_operativo"))}
            helperText={
              fe("verificar_estado_operativo") ||
              "Indicá si hubo contraproducencia, si no realizó nueva inspección o si sí la realizó."
            }
          />
          {verificarEstadoOperativo === "CONTRAPRODUCENCIA" ? (
            <AppSelect
              appearance="glass"
              label="Contraproducencia"
              value={contraproducencia}
              onChange={(e) => onContraproducenciaChange(e.target.value as string)}
              fullWidth
              sx={{ mt: 2 }}
              options={[{ value: "", label: "—" }, ...contraOptions]}
              disabled={disabled}
              error={Boolean(fe("contraproducencia"))}
              helperText={fe("contraproducencia") || undefined}
            />
          ) : null}
        </Box>
      ) : null}

      {esVerificar && !usaEstadoOperativoVerificar ? (
        <Box>
          <AppSelect
            appearance="glass"
            label="¿Realizó nueva inspección?"
            value={realizoNuevaInspeccion}
            onChange={(e) =>
              onRealizoNuevaInspeccionChange((e.target.value as "" | "si" | "no") || "")
            }
            fullWidth
            options={REALIZO_NUEVA_INSPECCION_OPTS}
            disabled={disabled}
            error={Boolean(fe("realizo_nueva_inspeccion"))}
            helperText={
              fe("realizo_nueva_inspeccion") ||
              "Si realizó inspección, elegí Sí para cargar actas. Si no, elegí No para cerrar sin actas normales."
            }
          />
          {realizoNuevaInspeccion === "no" && !verificarContraExterna ? (
            <AppSelect
              appearance="glass"
              label="Contraproducencia"
              value={contraproducencia}
              onChange={(e) => onContraproducenciaChange(e.target.value as string)}
              fullWidth
              sx={{ mt: 2 }}
              options={[{ value: "", label: "Sin contraproducencia (visita realizada)" }, ...contraOptions]}
              disabled={disabled}
              error={Boolean(fe("contraproducencia"))}
              helperText={fe("contraproducencia") || undefined}
            />
          ) : null}
        </Box>
      ) : null}
    </Stack>
  );
}

/** Re-export para ratificación que usa solo CUMPLE/NO_CUMPLE en Completar (legacy opts). */
export { OFICIO_CUMPLE_OPTS };
