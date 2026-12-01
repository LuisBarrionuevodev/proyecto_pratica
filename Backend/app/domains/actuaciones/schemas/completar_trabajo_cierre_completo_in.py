from __future__ import annotations

from typing import Any, List, Literal, Optional

from pydantic import ConfigDict, Field, ValidationError, field_validator, model_validator

from app.domains.actuaciones.schemas.comprobacion_motivos_in import (
    motivos_comprobacion_efectivos,
    parse_lista_motivos_comprobacion,
)
from app.domains.actuaciones.schemas.completar_trabajo_cierre_in import CompletarTrabajoCierreIn
from app.domains.actuaciones.schemas.item_acta_inspeccion_estado_in import (
    ItemActaInspeccionEstadoIn,
)
from app.domains.actuaciones.utils.inspeccion_atencion import (
    normalize_bool_nullable,
    normalize_caracter_persona_atendio,
)
from app.domains.actuaciones.services.completar_trabajo_contraproducencia import (
    es_contraproducencia_correctiva_direccion,
    es_contraproducencia_correctiva_rubro,
    es_no_permite_inspeccion_contraproducencia,
    motivo_comprobacion_es_no_permite_inspeccion,
)


def _clean_str(v: object) -> Optional[str]:
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _tiene_oficio_en_body(data: dict[str, Any]) -> bool:
    raw = data.get("oficio")
    if isinstance(raw, dict) and any(v not in (None, "") for v in raw.values()):
        return True
    if raw not in (None, "", {}):
        return True
    if data.get("oficio_numero") not in (None, ""):
        return True
    if data.get("oficio_anio") is not None:
        return True
    if data.get("oficio_causa") not in (None, ""):
        return True
    return False


def _tiene_expediente_en_body(data: dict[str, Any]) -> bool:
    raw = data.get("expediente")
    if isinstance(raw, dict) and any(v not in (None, "") for v in raw.values()):
        return True
    if raw not in (None, "", {}):
        return True
    if data.get("expediente_numero") not in (None, ""):
        return True
    if data.get("expediente_anio") is not None:
        return True
    return False


class CompletarTrabajoCierreCompletoIn(CompletarTrabajoCierreIn):
    """
    Body del POST **Completar trabajo** / cerrar ítem (canal operativo de actas).

    - PR2 (tipo, contraproducencia, domicilio/contrib opcional) + actas del día si la visita está
      **realizada** (sin contraproducencia).
    - OT/fecha no se envían (ancla operativa: `ruta_item_id`).
    - Sin previas en payload (origen en iniciador).
    - **Prohibido:** oficio, expediente de comprobación o expediente de oficio; esos documentos solo
      por **Esperando oficio** / **Esperando expediente**.
    """

    model_config = ConfigDict(extra="forbid")

    doc_nro: Optional[str] = None
    contrib_apellido: Optional[str] = None
    contrib_nombre: Optional[str] = None
    razon_social: Optional[str] = None
    nombre_local: Optional[str] = None
    numero_tipo: Optional[str] = None
    inspectores: Optional[List[str]] = None

    acta_inspeccion_num: Optional[str] = None
    items_acta_inspeccion: Optional[List[ItemActaInspeccionEstadoIn]] = None
    caracter_persona_atendio: Optional[str] = None
    posee_contrato_retiro_residuos_solidos_urbanos: Optional[bool] = None
    acta_notificacion_num: Optional[str] = None
    cantidad_personas_sin_carnet_sanidad: Optional[int] = None
    notificacion_motivo_1: Optional[str] = None
    notificacion_motivo_2: Optional[str] = None
    notificacion_motivo_3: Optional[str] = None
    acta_comprobacion_num: Optional[str] = None
    comprobacion_motivo: Optional[str] = None
    motivos_comprobacion: Optional[List[str]] = None
    acta_clausura_num: Optional[str] = None
    acta_decomiso_num: Optional[str] = None
    decomiso_kilos_total: Optional[float] = None

    resultado_cumplimiento_oficio: Optional[
        Literal[
            "CUMPLE",
            "NO_CUMPLE",
            "NO_LEVANTAMIENTO_CLAUSURA",
            "NO_MERCADERIA_AUSENTE",
            "NO_TRAMITES_RETIRO",
        ]
    ] = None
    realizo_nueva_inspeccion: Optional[bool] = None

    solicita_carnet_manipulador: Optional[bool] = None
    telefono_contacto_solicitud_carnet: Optional[str] = None
    faltas_notificacion_subsanadas: Optional[bool] = None

    idempotency_key: Optional[str] = Field(default=None, max_length=64)
    evidencias_pendientes_al_cierre: Optional[bool] = None

    @model_validator(mode="before")
    @classmethod
    def rechazar_ids_seguimiento_desde_cliente(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        for key in (
            "contribuyente_id",
            "notificacion_id",
            "inspeccion_id",
        ):
            if key in data:
                raise ValueError(
                    f"No envíe {key} en Completar trabajo; el origen se resuelve en el servidor."
                )
        return data

    @model_validator(mode="before")
    @classmethod
    def rechazar_oficio_y_expediente_canal_completar_trabajo(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if _tiene_oficio_en_body(data):
            raise ValueError(
                "El canal Completar trabajo no admite oficio. "
                "Use el flujo específico de oficio (Esperando oficio)."
            )
        if _tiene_expediente_en_body(data):
            raise ValueError(
                "El canal Completar trabajo no admite expediente. "
                "Use el flujo específico de expediente (Esperando expediente)."
            )
        return data

    @field_validator(
        "doc_nro",
        "contrib_apellido",
        "contrib_nombre",
        "razon_social",
        "nombre_local",
        "acta_inspeccion_num",
        "acta_notificacion_num",
        "notificacion_motivo_1",
        "notificacion_motivo_2",
        "notificacion_motivo_3",
        "acta_comprobacion_num",
        "comprobacion_motivo",
        "acta_clausura_num",
        "acta_decomiso_num",
        mode="before",
    )
    @classmethod
    def strip_str_opt(cls, v: object) -> object:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            return s or None
        return v

    @field_validator("telefono_contacto_solicitud_carnet", mode="before")
    @classmethod
    def strip_telefono_solicitud_carnet(cls, v: object) -> object:
        if v is None:
            return None
        if isinstance(v, str):
            s = v.strip()
            return s or None
        return v

    @field_validator("caracter_persona_atendio", mode="before")
    @classmethod
    def parse_caracter_persona_atendio(cls, v: object) -> object:
        return normalize_caracter_persona_atendio(v)

    @field_validator("posee_contrato_retiro_residuos_solidos_urbanos", mode="before")
    @classmethod
    def parse_contrato_residuos(cls, v: object) -> object:
        return normalize_bool_nullable(v)

    @field_validator("solicita_carnet_manipulador", "faltas_notificacion_subsanadas", mode="before")
    @classmethod
    def normalize_bool_seguimiento(cls, v: object) -> object:
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            s = v.strip().lower()
            if s in ("si", "sí", "true", "1"):
                return True
            if s in ("no", "false", "0"):
                return False
        return v

    @field_validator("realizo_nueva_inspeccion", mode="before")
    @classmethod
    def normalize_realizo_nueva_inspeccion(cls, v: object) -> object:
        if v is None or v == "":
            return None
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            s = v.strip().lower()
            if s in ("si", "sí", "true", "1"):
                return True
            if s in ("no", "false", "0"):
                return False
        return v

    @field_validator("resultado_cumplimiento_oficio", mode="before")
    @classmethod
    def normalize_resultado_cumplimiento_oficio(cls, v: object) -> object:
        if v is None or v == "":
            return None
        if not isinstance(v, str):
            return v
        u = v.strip().upper()
        from app.domains.actuaciones.services.resultado_cumplimiento_oficio import (
            RESULTADOS_CUMPLIMIENTO_OFICIO,
        )

        if u in RESULTADOS_CUMPLIMIENTO_OFICIO:
            return u
        raise ValueError(
            "resultado_cumplimiento_oficio debe ser CUMPLE, NO_CUMPLE u otro resultado de ratificación vigente."
        )

    @model_validator(mode="before")
    @classmethod
    def rechazar_contrato_checklist_v1(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        if "items_acta_inspeccion_ids" in data:
            raise ValueError(
                "items_acta_inspeccion_ids ya no es válido. Use items_acta_inspeccion con estado BIEN u OBSERVADO."
            )
        if "cantidad_carnets_sanidad" in data:
            raise ValueError(
                "cantidad_carnets_sanidad ya no es válido. Use cantidad_personas_sin_carnet_sanidad."
            )
        return data

    @field_validator("cantidad_personas_sin_carnet_sanidad", mode="before")
    @classmethod
    def normalize_cantidad_personas_sin_carnet(cls, v: object) -> object:
        if v is None or v == "":
            return None
        if isinstance(v, float) and not float(v).is_integer():
            raise ValueError("cantidad_personas_sin_carnet_sanidad debe ser un entero >= 0.")
        try:
            n = int(v)
        except (TypeError, ValueError):
            raise ValueError("cantidad_personas_sin_carnet_sanidad debe ser un entero >= 0.") from None
        if n < 0:
            raise ValueError("cantidad_personas_sin_carnet_sanidad debe ser >= 0.")
        return n

    @field_validator("inspectores", mode="before")
    @classmethod
    def normalize_inspectores(cls, v: object) -> object:
        if v is None:
            return None
        if not isinstance(v, list):
            return v
        # Lista vacía válida: limpia inspectores en actuación (front envía [] explícito).
        return [str(x).strip() for x in v if str(x).strip()]

    @field_validator("numero_tipo", mode="before")
    @classmethod
    def normalize_numero_tipo(cls, v: object) -> object:
        s = _clean_str(v)
        if not s:
            return None
        u = s.strip().upper()
        if u in ("NUMERO", "ESQUINA", "OTRO"):
            return u
        raise ValueError("numero_tipo inválido.")

    @field_validator("motivos_comprobacion", mode="before")
    @classmethod
    def parse_motivos_comprobacion(cls, v: object) -> object:
        return parse_lista_motivos_comprobacion(v)

    @model_validator(mode="after")
    def comprobacion_exige_motivo_si_hay_acta(self) -> "CompletarTrabajoCierreCompletoIn":
        motivos = motivos_comprobacion_efectivos(
            motivos_comprobacion=self.motivos_comprobacion,
            comprobacion_motivo=self.comprobacion_motivo,
            fields_set=self.model_fields_set,
        )
        if self.acta_comprobacion_num and not motivos:
            msg = (
                "Si cargás acta de comprobación, el motivo de comprobación es obligatorio "
                "(catálogo motivos comprobación)."
            )
            raise ValidationError.from_exception_data(
                self.__class__.__name__,
                [
                    {
                        "type": "value_error",
                        "loc": ("motivos_comprobacion",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                    {
                        "type": "value_error",
                        "loc": ("comprobacion_motivo",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                ],
            )
        return self

    @model_validator(mode="after")
    def notificacion_exige_motivo_si_hay_acta(self) -> "CompletarTrabajoCierreCompletoIn":
        if self.acta_notificacion_num and str(self.acta_notificacion_num).strip():
            if not any(
                [
                    self.notificacion_motivo_1 and str(self.notificacion_motivo_1).strip(),
                    self.notificacion_motivo_2 and str(self.notificacion_motivo_2).strip(),
                    self.notificacion_motivo_3 and str(self.notificacion_motivo_3).strip(),
                ]
            ):
                raise ValidationError.from_exception_data(
                    self.__class__.__name__,
                    [
                        {
                            "type": "value_error",
                            "loc": ("notificacion_motivo_1",),
                            "msg": "Value error",
                            "input": None,
                            "ctx": {"error": "La notificación requiere al menos un motivo."},
                        }
                    ],
                )
        return self

    @model_validator(mode="after")
    def no_actas_si_visita_no_realizada(self) -> "CompletarTrabajoCierreCompletoIn":
        if not self.contraproducencia:
            return self
        if es_no_permite_inspeccion_contraproducencia(self.contraproducencia):
            bloque: list[tuple[str, bool]] = [
                ("acta_inspeccion_num", bool(self.acta_inspeccion_num)),
                ("items_acta_inspeccion", self.items_acta_inspeccion is not None),
                ("caracter_persona_atendio", self.caracter_persona_atendio is not None),
                (
                    "posee_contrato_retiro_residuos_solidos_urbanos",
                    self.posee_contrato_retiro_residuos_solidos_urbanos is not None,
                ),
                ("cantidad_personas_sin_carnet_sanidad", self.cantidad_personas_sin_carnet_sanidad is not None),
                ("acta_notificacion_num", bool(self.acta_notificacion_num)),
                ("acta_decomiso_num", bool(self.acta_decomiso_num)),
                (
                    "notificacion_motivos",
                    any(
                        [
                            self.notificacion_motivo_1,
                            self.notificacion_motivo_2,
                            self.notificacion_motivo_3,
                        ]
                    ),
                ),
                ("decomiso_kilos_total", self.decomiso_kilos_total is not None),
                ("resultado_cumplimiento_oficio", self.resultado_cumplimiento_oficio is not None),
                ("solicita_carnet_manipulador", self.solicita_carnet_manipulador is not None),
                (
                    "telefono_contacto_solicitud_carnet",
                    self.telefono_contacto_solicitud_carnet is not None,
                ),
                ("faltas_notificacion_subsanadas", self.faltas_notificacion_subsanadas is not None),
            ]
        else:
            bloque = [
                ("acta_inspeccion_num", bool(self.acta_inspeccion_num)),
                ("items_acta_inspeccion", self.items_acta_inspeccion is not None),
                ("caracter_persona_atendio", self.caracter_persona_atendio is not None),
                (
                    "posee_contrato_retiro_residuos_solidos_urbanos",
                    self.posee_contrato_retiro_residuos_solidos_urbanos is not None,
                ),
                ("cantidad_personas_sin_carnet_sanidad", self.cantidad_personas_sin_carnet_sanidad is not None),
                ("acta_notificacion_num", bool(self.acta_notificacion_num)),
                ("acta_comprobacion_num", bool(self.acta_comprobacion_num)),
                ("acta_clausura_num", bool(self.acta_clausura_num)),
                ("acta_decomiso_num", bool(self.acta_decomiso_num)),
                (
                    "notificacion_motivos",
                    any(
                        [
                            self.notificacion_motivo_1,
                            self.notificacion_motivo_2,
                            self.notificacion_motivo_3,
                        ]
                    ),
                ),
                ("comprobacion_motivo", bool(self.comprobacion_motivo)),
                ("motivos_comprobacion", bool(self.motivos_comprobacion)),
                ("decomiso_kilos_total", self.decomiso_kilos_total is not None),
                ("resultado_cumplimiento_oficio", self.resultado_cumplimiento_oficio is not None),
                ("solicita_carnet_manipulador", self.solicita_carnet_manipulador is not None),
                (
                    "telefono_contacto_solicitud_carnet",
                    self.telefono_contacto_solicitud_carnet is not None,
                ),
                ("faltas_notificacion_subsanadas", self.faltas_notificacion_subsanadas is not None),
            ]
        malos = [k for k, ok in bloque if ok]
        if malos:
            raise ValueError(
                "Si hay contraproducencia (visita no realizada), no se deben cargar actas del día ni "
                f"campos extendidos. Campos a vaciar: {', '.join(malos)}."
            )
        return self

    @model_validator(mode="after")
    def no_permite_inspeccion_comprobacion_opcional_o_completa(self) -> "CompletarTrabajoCierreCompletoIn":
        if not self.contraproducencia or not es_no_permite_inspeccion_contraproducencia(
            self.contraproducencia
        ):
            return self
        acta = (self.acta_comprobacion_num or "").strip()
        motivos = motivos_comprobacion_efectivos(
            motivos_comprobacion=self.motivos_comprobacion,
            comprobacion_motivo=self.comprobacion_motivo,
            fields_set=self.model_fields_set,
        )
        tiene_acta = bool(acta)
        tiene_motivo = bool(motivos)
        if not tiene_acta and not tiene_motivo:
            return self
        if tiene_acta != tiene_motivo:
            msg = "Indicá número y motivo de comprobación, o dejá ambos vacíos."
            raise ValidationError.from_exception_data(
                self.__class__.__name__,
                [
                    {
                        "type": "value_error",
                        "loc": ("acta_comprobacion_num",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                    {
                        "type": "value_error",
                        "loc": ("motivos_comprobacion",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                    {
                        "type": "value_error",
                        "loc": ("comprobacion_motivo",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                ],
            )
        if not any(motivo_comprobacion_es_no_permite_inspeccion(m) for m in motivos):
            msg = (
                'Si usás la contraproducencia «No permite inspección» con acta de comprobación, '
                "el motivo debe ser «No Permite la Inspección»."
            )
            raise ValidationError.from_exception_data(
                self.__class__.__name__,
                [
                    {
                        "type": "value_error",
                        "loc": ("motivos_comprobacion",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                    {
                        "type": "value_error",
                        "loc": ("comprobacion_motivo",),
                        "msg": "Value error",
                        "input": None,
                        "ctx": {"error": msg},
                    },
                ],
            )
        return self

    @model_validator(mode="after")
    def correctivas_exigen_datos_corregidos(self) -> "CompletarTrabajoCierreCompletoIn":
        """
        Contraproducencias operativas «correctivas»: además del cierre, el body debe traer el dato corregido
        (rubro y/o domicilio) para persistir en actuación e iniciador.
        """
        if not self.contraproducencia:
            return self
        if es_contraproducencia_correctiva_rubro(self.contraproducencia):
            if not (self.rubro_nombre and str(self.rubro_nombre).strip()):
                raise ValueError(
                    "Con contraproducencia NO ES EL RUBRO es obligatorio enviar rubro_nombre con el rubro corregido."
                )
        if es_contraproducencia_correctiva_direccion(self.contraproducencia):
            if not (self.calle and str(self.calle).strip()) or not (self.numero and str(self.numero).strip()):
                raise ValueError(
                    "Con contraproducencia DIRECCION INCORRECTA es obligatorio enviar calle y número corregidos."
                )
        return self
