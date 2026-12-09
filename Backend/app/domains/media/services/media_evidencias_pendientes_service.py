"""Pendiente compartido de evidencias en RutaItem (opción S)."""

from __future__ import annotations


def maybe_clear_evidencias_pendientes_abiertas(archivo_id: int) -> None:
    """
    No-op. El pendiente compartido no se apaga al pasar un archivo a READY
    ni porque no queden PENDING en servidor.

    Solo ``Finalizar por ahora`` cierra ``evidencias_pendientes_abiertas``.

    Parámetros:
        archivo_id: ignorado; se conserva la firma por si algún complete legado lo invocara.

    No hace commit.
    """
    return
