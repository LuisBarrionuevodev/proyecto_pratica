"""Códigos de ``actuaciones.resultado_cumplimiento_oficio`` (ratificación / oficio).

``CUMPLE`` y ``NO_CUMPLE`` son históricos. Los tres ``NO_*`` nuevos son resultados
principales de visita realizada; no son contraproducencias.
"""

from __future__ import annotations

RESULTADO_CUMPLE = "CUMPLE"
RESULTADO_NO_CUMPLE = "NO_CUMPLE"
RESULTADO_NO_LEVANTAMIENTO_CLAUSURA = "NO_LEVANTAMIENTO_CLAUSURA"
RESULTADO_NO_MERCADERIA_AUSENTE = "NO_MERCADERIA_AUSENTE"
RESULTADO_NO_TRAMITES_RETIRO = "NO_TRAMITES_RETIRO"

RESULTADOS_CUMPLIMIENTO_OFICIO = frozenset(
    {
        RESULTADO_CUMPLE,
        RESULTADO_NO_CUMPLE,
        RESULTADO_NO_LEVANTAMIENTO_CLAUSURA,
        RESULTADO_NO_MERCADERIA_AUSENTE,
        RESULTADO_NO_TRAMITES_RETIRO,
    }
)

RESULTADOS_VISITA_REALIZADA = RESULTADOS_CUMPLIMIENTO_OFICIO

RESULTADOS_CIERRA_OFICIO = frozenset(
    {
        RESULTADO_CUMPLE,
        RESULTADO_NO_CUMPLE,
        RESULTADO_NO_LEVANTAMIENTO_CLAUSURA,
        RESULTADO_NO_MERCADERIA_AUSENTE,
    }
)

RESULTADOS_REENCOLA_VISITA_REALIZADA = frozenset({RESULTADO_NO_TRAMITES_RETIRO})

RESULTADOS_CUENTA_RATIFICACION = frozenset({RESULTADO_CUMPLE})

_LABELS = {
    RESULTADO_CUMPLE: "Sí, se dio cumplimiento",
    RESULTADO_NO_CUMPLE: "No cumple",
    RESULTADO_NO_LEVANTAMIENTO_CLAUSURA: "No, se presentó levantamiento de clausura",
    RESULTADO_NO_MERCADERIA_AUSENTE: "No, la mercadería no se encontraba en el local",
    RESULTADO_NO_TRAMITES_RETIRO: (
        "No, no se realizaron los trámites correspondientes para el retiro de la mercadería"
    ),
}

_TIPO_CLAUSURA = "RATIFICACION DE CLAUSURA"
_TIPO_DECOMISO = "RATIFICACION DE DECOMISO"


def _norm_tipo(tipo_actuacion: str | None) -> str:
    return " ".join((tipo_actuacion or "").strip().upper().replace("_", " ").split())


def label_resultado_cumplimiento_oficio(codigo: str | None) -> str:
    """
    Etiqueta de lectura para Gestión / recorrido.

    Parámetros:
        codigo: valor persistido o None.

    Retorno:
        Texto humano; vacío si no hay código.
    """
    if not codigo:
        return ""
    key = str(codigo).strip().upper()
    return _LABELS.get(key, key.replace("_", " ").title())


def es_resultado_cumplimiento_valido(codigo: str | None) -> bool:
    """True si el código pertenece al enum vigente (incluye históricos)."""
    if not codigo:
        return False
    return str(codigo).strip().upper() in RESULTADOS_CUMPLIMIENTO_OFICIO


def es_resultado_reencola_visita_realizada(codigo: str | None) -> bool:
    """True si el resultado deja visita REALIZADO y el oficio vuelve a pendientes."""
    if not codigo:
        return False
    return str(codigo).strip().upper() in RESULTADOS_REENCOLA_VISITA_REALIZADA


def cuenta_como_ratificacion_efectiva(codigo: str | None) -> bool:
    """True solo para Sí / CUMPLE (KPI ratificación y kilos ratificados)."""
    if not codigo:
        return False
    return str(codigo).strip().upper() in RESULTADOS_CUENTA_RATIFICACION


def assert_resultado_compatible_con_tipo_actuacion(
    resultado: str,
    tipo_actuacion: str | None,
) -> None:
    """
    Exige que el resultado principal coincida con clausura o decomiso.

    Errores:
        ValueError: combinación inválida.
    """
    r = str(resultado).strip().upper()
    tipo = _norm_tipo(tipo_actuacion)
    if r == RESULTADO_NO_LEVANTAMIENTO_CLAUSURA and tipo != _TIPO_CLAUSURA:
        raise ValueError(
            "El levantamiento de clausura solo aplica a ratificación de clausura."
        )
    if r in (RESULTADO_NO_TRAMITES_RETIRO, RESULTADO_NO_MERCADERIA_AUSENTE) and tipo != _TIPO_DECOMISO:
        raise ValueError(
            "Ese resultado de decomiso solo aplica a ratificación de decomiso."
        )
