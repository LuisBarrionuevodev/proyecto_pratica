/** @jsxImportSource react */
import { useState } from "react";
import { Alert, Box, Link as MuiLink } from "@mui/material";
import useMediaQuery from "@mui/material/useMediaQuery";
import { useTheme } from "@mui/material/styles";
import { Link } from "react-router-dom";
import { COMPLETAR_TRABAJOS_PATH } from "../auth/roles";
import { completarTrabajosPathConFecha } from "../Containers/CompletarTrabajos/utils/completarTrabajosFechaQuery";
import { useInspectorFotosPendientesCount } from "../hooks/useInspectorFotosPendientesCount";
import {
  etiquetaFechaFotosPendientes,
  fechasFotosPendientesParaMostrar,
} from "./inspectorFotosPendientesBannerDisplay";

/**
 * Aviso persistente Inspector cuando hay trabajos con fotos pendientes (MEDIA.2D).
 */
export function InspectorFotosPendientesBanner() {
  const { count, fechas, enabled } = useInspectorFotosPendientesCount();
  const theme = useTheme();
  const esMovil = useMediaQuery(theme.breakpoints.down("sm"));
  const [fechasExpandido, setFechasExpandido] = useState(false);

  if (!enabled || count <= 0) {
    return null;
  }
  const message =
    count === 1
      ? "Hay un trabajo con fotos pendientes."
      : `Hay ${count} trabajos con fotos pendientes.`;
  const { visibles, ocultas } = fechasFotosPendientesParaMostrar({
    fechas,
    expandido: fechasExpandido,
    esMovil,
  });

  return (
    <Box sx={{ px: { xs: 1, md: 2 }, pt: 1, flexShrink: 0 }}>
      <Alert severity="warning" sx={{ borderRadius: 2, "& .MuiAlert-message": { width: "100%" } }}>
        <Box component="div" sx={{ display: "flex", flexDirection: "column", gap: 0.5 }}>
          <span>{message}</span>
          {visibles.length > 0 ? (
            <Box
              component="span"
              sx={{
                display: "flex",
                flexWrap: "wrap",
                alignItems: "baseline",
                columnGap: 0.75,
                rowGap: 0.5,
                fontSize: { xs: "0.8125rem", sm: "0.875rem" },
              }}
            >
              <span>Ir al día:</span>
              {visibles.map((fecha, idx) => (
                <span key={fecha}>
                  {idx > 0 ? " · " : null}
                  <MuiLink
                    component={Link}
                    to={completarTrabajosPathConFecha(fecha)}
                    underline="always"
                    fontWeight={600}
                  >
                    {etiquetaFechaFotosPendientes(fecha)}
                  </MuiLink>
                </span>
              ))}
              {ocultas > 0 ? (
                <MuiLink
                  component="button"
                  type="button"
                  underline="always"
                  fontWeight={600}
                  onClick={() => setFechasExpandido(true)}
                  sx={{ ml: 0.5, verticalAlign: "baseline" }}
                >
                  Ver todas
                </MuiLink>
              ) : null}
            </Box>
          ) : (
            <MuiLink component={Link} to={COMPLETAR_TRABAJOS_PATH} underline="always" fontWeight={600}>
              Ir a Completar trabajos
            </MuiLink>
          )}
        </Box>
      </Alert>
    </Box>
  );
}
