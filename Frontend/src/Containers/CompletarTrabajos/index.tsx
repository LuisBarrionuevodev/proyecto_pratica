import { useCallback, useEffect, useState } from "react";
import { Box } from "@mui/material";
import { useSearchParams } from "react-router-dom";

import { functionalPageShellSx } from "../../styles/functionalPageShell";
import { CompletarEmptyView } from "./views/CompletarEmptyView";
import { CompletarTrabajosGridView } from "./views/CompletarTrabajosGridView";
import { fetchCompletarTrabajoCatalogsCached } from "./hooks/completarTrabajoCatalogsCache";
import {
  COMPLETAR_TRABAJOS_FECHA_QUERY,
  parseCompletarTrabajosFechaQuery,
} from "./utils/completarTrabajosFechaQuery";

type VistaCompletar = "empty" | "grid";

/**
 * Módulo Completar trabajos: resumen por día (preview) + grilla MRT por fecha + modal de cierre.
 * ``?fecha=YYYY-MM-DD`` abre ese día operativo (aviso de fotos pendientes).
 */
const CompletarTrabajos = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const fechaDesdeUrl = parseCompletarTrabajosFechaQuery(searchParams.get(COMPLETAR_TRABAJOS_FECHA_QUERY));
  const [vista, setVista] = useState<VistaCompletar>(fechaDesdeUrl ? "grid" : "empty");
  const [fechaOperativa, setFechaOperativa] = useState<string | null>(fechaDesdeUrl);

  useEffect(() => {
    void fetchCompletarTrabajoCatalogsCached();
  }, []);

  useEffect(() => {
    if (!fechaDesdeUrl) return;
    setFechaOperativa(fechaDesdeUrl);
    setVista("grid");
  }, [fechaDesdeUrl]);

  const handleVerTrabajos = useCallback(
    (fecha: string) => {
      setFechaOperativa(fecha);
      setVista("grid");
      setSearchParams({ [COMPLETAR_TRABAJOS_FECHA_QUERY]: fecha }, { replace: true });
    },
    [setSearchParams]
  );

  const handleVolver = useCallback(() => {
    setVista("empty");
    setSearchParams({}, { replace: true });
  }, [setSearchParams]);

  return (
    <Box sx={functionalPageShellSx}>
      {vista === "empty" && <CompletarEmptyView onVerTrabajos={handleVerTrabajos} />}
      {vista === "grid" && fechaOperativa != null && (
        <CompletarTrabajosGridView fecha={fechaOperativa} onVolver={handleVolver} />
      )}
    </Box>
  );
};

export default CompletarTrabajos;
