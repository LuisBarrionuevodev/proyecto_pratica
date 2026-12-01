# V1.1-OFICIOS-RESULTADOS.1 — Plan técnico (ratificación) e impacto de históricos

**Tipo:** plan de implementación.
**Fecha:** 2026-12-01 (opción A confirmada).
**Base:** `Frontend/docs/v1_1_oficios_resultados_0_relevamiento.md` contrastado con el código actual.
**Restricción:** no tocar producción ni datos históricos. Despliegue a producción **solo con confirmación**.

**Opción A confirmada:** el criterio «solo `CUMPLE` cuenta como ratificación y suma kilos ratificados» se aplica también al historial **en la consulta del tablero**. No hay `UPDATE` masivo de filas.

---

## 1. Qué quedó confirmado vs el relevamiento

**Estado:** opción A confirmada e implementada en base de prueba (sin despliegue a producción).

Sigue valiendo del relevamiento:

- Oficio = `iniciador_ruta.estado_iniciador`, no la tabla `oficio`.
- Contras vigentes: mismas reglas de bucket (unas reencolan, otras cierran). No unificadas.
- `NO_CUMPLE` simple (histórico) cierra (`REALIZADO` + `CUMPLIDO`).
- Helper viejo *«Si no elegís ninguna, el caso vuelve a pendientes»* era falso; el texto de Completar/Editar se alineó.

Lo que **cambia** con este ticket:

- Tres resultados principales nuevos de visita **realizada**. «Trámites» reencola el oficio (`PENDIENTE`) sin pasar a `NO_REALIZADO`.
- KPI `ratificaciones_*` y `kilos_ratificados` filtran `resultado_cumplimiento_oficio == CUMPLE` **también en el historial** (consulta en vivo, sin `UPDATE` masivo).
- `actuaciones_realizadas` / universo oficio siguen contando todo `REALIZADO`.

Lo que este pedido **fija** y ya no hay que re-relevar:

| Tema | Decisión |
|------|----------|
| Contras generales (local cerrado, clima, no existe, no permite, …) | **Se conservan tal cual.** Unas reencolan, otras cierran. No unificar. |
| Resultados principales «No» (levantamiento, trámites, mercadería ausente) | Visita **realizada**. No son contras. |
| «No hizo los trámites» | Realizada **y** oficio pendiente. Código nuevo. |
| Ratificación / kilos | **Solo Sí.** No se toca `decomiso.cantidad` del ancla. |
| «NO SE RATIFICÓ» / «NO PAGÓ TODAVÍA EL DECOMISO» | Fuera del select de **cargas nuevas**. Catálogo y filas viejas se dejan. |
| Conversión masiva | **No.** Luis corrige casos puntuales. |
| Helper contradictorio | Hay que alinearlo. |

---

## 2. Persistencia recomendada (sí hay migración de enum)

Hoy el enum MySQL `resultado_cumplimiento_oficio_enum` solo tiene `CUMPLE` | `NO_CUMPLE` (`Backend/app/models/actuaciones.py` 28–31; migración `05a3b9d35a32`).

**No** reutilizar las dos contras como etiqueta: «trámites» mapeado a `NO PAGÓ…` seguiría siendo no realizada; mapeado a `NO_CUMPLE` **cerraría** el oficio.

Códigos nuevos (nombres internos; la UI lleva el texto largo):

| Código | Uso | Visita | Oficio | Ratificación / kg |
|--------|-----|--------|--------|-------------------|
| `CUMPLE` | Sí (igual que hoy) | `REALIZADO` | `CUMPLIDO` | Sí |
| `NO_LEVANTAMIENTO_CLAUSURA` | Clausura: se presentó levantamiento | `REALIZADO` | `CUMPLIDO` | No |
| `NO_MERCADERIA_AUSENTE` | Decomiso: no estaba en el local | `REALIZADO` | `CUMPLIDO` | No |
| `NO_TRAMITES_RETIRO` | Decomiso: no hizo los trámites | `REALIZADO` | **Reencola `PENDIENTE`** | No |
| `NO_CUMPLE` | **Solo históricos** y lectura | Como esté grabado | Como esté el iniciador | Según decisión de stats §5 |

Contraproducencia sigue en `actuaciones.contraproducencia`, **sin** `resultado_cumplimiento_oficio` (el schema ya lo prohíbe). El bucket operativo actual no se reescribe.

**No** backfill: ninguna fila `NO_CUMPLE` / `NO SE RATIFICÓ` / `NO PAGÓ…` se convierte.

Alembic: `ALTER` del enum MySQL **agregando** valores (no borrar `NO_CUMPLE`). Sin `UPDATE` de filas.

---

## 3. Cómo se cierra o reingresa (el hueco real)

Hoy, `bucket == NONE` siempre pone `REALIZADO` + `CUMPLIDO` (`completar_trabajo_cierre_service.py` ~652–660). `reencolar_iniciador_si_oficio_no_cumple` solo reencola si hay `NO_CUMPLE` **y** contra reencolable.

Hay que ramificar **después** de persistir el resultado, con token válido, **sin** pasar por contra:

1. `CUMPLE` / `NO_LEVANTAMIENTO_CLAUSURA` / `NO_MERCADERIA_AUSENTE` → igual que `NONE` actual (`CUMPLIDO`).
2. `NO_TRAMITES_RETIRO` → `estado_ejecucion=REALIZADO`, `estado_ruta_item=FINALIZADO`, `motivo_no_realizado=NULL`, y `aplicar_reencolado_iniciador` (prioridad/fecha como el resto de reingresos de oficio).
3. Cualquier contra → **misma** función `normalize_contraproducencia` y los tres buckets actuales. «NO SE RATIFICÓ» / «NO PAGÓ…» siguen clasificando si llegan en un histórico o corrección; el select nuevo no las ofrece.

Editar (`corregir_cierre_oficio_service.py`) debe hablar el **mismo** contrato. Si no, Completar y Editar se contradicen.

---

## 4. Puntos afectados (implementación posterior)

### Backend

| Área | Archivos |
|------|----------|
| Enum + modelo | Alembic nueva; `app/models/actuaciones.py` |
| Contrato POST cerrar | `completar_trabajo_cierre_completo_in.py` (Literal + validador ~100, 219–229) |
| Contrato corrección | `corregir_cierre_oficio_in.py` |
| Cierre / reencolado | `completar_trabajo_cierre_service.py`, `actuacion_reencolado_service.py`, `corregir_cierre_oficio_service.py` |
| Contras (no borrar; sí dejar de exigirlas en UI) | `completar_trabajo_contraproducencia.py` — `STORED_REINGRESO_ALTA` se queda para históricos |
| Lectura gestión / recorrido | `comprobacion_oficio_recorrido_service.py`, presenters, `recorridoOficioExpLabels.ts` (hoy solo Cumple / No cumple) |
| KPI | `indicadores_operativos_queries.py` (`visitas_realizadas_por_tipo_iniciador`, `_query_cierres_ratificacion_decomiso_con_ancla` / `sum_kilos_ratificados`); `indicadores_ejecutivo_service.py` |
| Dashboard no realizadas | `contraproducencia_indicador_buckets.py` — columna «No se ratificó» **sigue** para históricos `NO SE RATIFICÓ` |

`actuaciones_realizadas` (cierres `REALIZADO`) **sube** con los tres No principales. Las contras que hoy son no realizadas **no** pasan a realizadas.

### Frontend

| Área | Archivos |
|------|----------|
| Completar | `CompletarTrabajoModal.tsx` (~1992–2028), `completarTrabajoReinspeccionOficioUi.ts`, `buildCompletarTrabajoCierreBody.ts`, `reinspeccionOficioValidation.ts` |
| Editar | `ReinspeccionOficioResultadoFields.tsx`, `ActuacionDetalleDialog.tsx` |
| Contras nuevas | `filtrarContraproducenciaOficioPorTipoActuacion` + `filtrarContraproducenciasPorTipoIniciador`: **ocultar** las dos de oficio; **conservar valor guardado** (el merge legacy ya existe) |
| Hints | `contraproducenciaUxHint.ts` + helper de No sin contra |
| Cargar actuación | Dropdown de catálogo crudo: **mismo ocultamiento** en altas nuevas; no hay circuito de oficio ahí |
| Export / PDF recorrido | Labels de los códigos nuevos; históricos `NO_CUMPLE` se muestran como «No cumple» (no como levantamiento) |

Verificar e informar **no** usa esta pregunta; no mezclar.

---

## 5. Históricos y estadísticas (decisión pendiente con Luis)

**No hay tabla de snapshot.** El tablero es consulta en vivo. El día que el KPI filtre `resultado_cumplimiento_oficio == 'CUMPLE'`, los números de **todo el histórico visible en el rango** cambian **sin** `UPDATE`. Eso no es conversión de filas, pero **sí** es recálculo de pantalla.

### Qué no cambia aunque filtremos Sí

| Valor guardado | Visita | Oficio | Ratificación hoy | Ratificación con filtro CUMPLE |
|----------------|--------|--------|------------------|--------------------------------|
| Contra `NO SE RATIFICÓ` | `NO_REALIZADO` | Pendiente | 0 | 0 |
| Contra `NO PAGÓ TODAVÍA EL DECOMISO` | `NO_REALIZADO` | Pendiente | 0 | 0 |
| Contras local cerrado / clima / … | `NO_REALIZADO` | Según contra | 0 | 0 |

Esos casos **no** se “arreglan” solos para parecer «trámites realizados» o «levantamiento». Hace falta edición manual (Luis).

### Qué sí se mueve si el filtro es retroactivo

Filas **`NO_CUMPLE` + `REALIZADO`** (el No simple de hoy: cierra, cuenta visita, **hoy cuenta ratificación y kilos**).

- Pedido a futuro (levantamiento / mercadería ausente): **no** deberían contar ratificación ni kilos.
- Si el filtro `CUMPLE` se aplica a todo el pasado, esas visitas **bajan** de `ratificaciones_*` y, si eran la **primera** `REALIZADO` de un decomiso, **dejan de aportar** `kilos_ratificados` en el mes de esa visita. Los kilos del acta original **no** se modifican.
- Efecto colateral de kilos: si la primera visita fue `NO_CUMPLE` y más tarde hay un `CUMPLE`, **hoy** los kg se imputan a la primera; con filtro Sí pasarían al **primer CUMPLE**. Puede **mover kilos de un mes a otro** sin tocar `decomiso`.

Conteo solo lectura en `digitaliza_test` (2026-12-01, sin datos personales). Incluye filas de pytest que hacen commit; los códigos nuevos (`NO_LEVANTAMIENTO_*`, `NO_TRAMITES_*`, `NO_MERCADERIA_*`) son de esta corrida, no de producción.

| Año | Tipo iniciador | Resultado | Ejecución | n |
|-----|----------------|-----------|-----------|---|
| 2026 | RATIFICACION_CLAUSURA_OFICIO | CUMPLE | REALIZADO | 9 |
| 2026 | RATIFICACION_CLAUSURA_OFICIO | NO_CUMPLE | REALIZADO | 8 |
| 2026 | RATIFICACION_CLAUSURA_OFICIO | NO_LEVANTAMIENTO_CLAUSURA | REALIZADO | 2 |
| 2026 | RATIFICACION_CLAUSURA_OFICIO | (vacío) | NO_REALIZADO | 1 |
| 2026 | RATIFICACION_DECOMISO_OFICIO | CUMPLE | REALIZADO | 3 |
| 2026 | RATIFICACION_DECOMISO_OFICIO | NO_MERCADERIA_AUSENTE | REALIZADO | 2 |
| 2026 | RATIFICACION_DECOMISO_OFICIO | NO_TRAMITES_RETIRO | REALIZADO | 8 |

Con opción A: **20** visitas REALIZADO sin `CUMPLE` dejan de contar ratificación. Decomisos cuya primera visita REALIZADO no es `CUMPLE`: **0** (no hay corrimiento de kilos entre meses en esta base). Script: `Backend/scripts/oficios_resultados_1_impacto_kpis.py`. Producción: no se consultó.

Cantidad en producción: **no está en el repo**. Antes de desplegar hace falta el mismo conteo **solo lectura** autorizado, sin pegar datos personales:

```sql
-- Conteo, no listado nominativo
SELECT a.tipo, a.resultado_cumplimiento_oficio, ri.estado_ejecucion, COUNT(*)
FROM actuaciones a
JOIN ruta_item ri ON ri.actuacion_id = a.id AND ri.deleted_at IS NULL
JOIN iniciador_ruta i ON i.id = ri.iniciador_ruta_id AND i.deleted_at IS NULL
WHERE i.tipo_iniciador IN ('RATIFICACION_CLAUSURA_OFICIO', 'RATIFICACION_DECOMISO_OFICIO')
  AND ri.estado_ejecucion = 'REALIZADO'
GROUP BY a.tipo, a.resultado_cumplimiento_oficio, ri.estado_ejecucion;
```

Más un conteo de decomisos cuya **primera** visita REALIZADO no es `CUMPLE`.

### Opciones para Luis (elegir una antes de mergear KPI)

| Opción | Efecto | Recomendación |
|--------|--------|----------------|
| **A.** Filtro `CUMPLE` en la consulta, todo el tablero | Números viejos de ratificación/kilos bajan; kilos pueden cambiar de mes | Solo si el informe de conteo se acuerda con Luis |
| **B.** Filtro `CUMPLE` solo para cierres desde fecha de release (o `id` / `ejecutado_at`) | Histórico del tablero **igual** a hoy; nuevas cargas cumplen la regla | Más seguro si hay `NO_CUMPLE` que no eran levantamiento |
| **C.** No tocar KPI en el primer release de reglas | «Trámites» `REALIZADO` **empezaría a contar ratificación y kilos** (mentira) | **No.** El relevamiento ya dijo: reglas y stats juntos, o el No realizado infla el Sí |

**Propuesta de implementación:** **B+C prohibido.** Primer release = reglas nuevas **más** filtro Sí. Default de producto sugerido: **B** (corte por fecha de deploy) hasta ver el conteo; si el conteo de `NO_CUMPLE` REALIZADO es bajo y Luis acepta, se puede pasar a **A**.

Lectura de históricos en UI: valor crudo + etiqueta de **entonces** (`NO SE RATIFICÓ` no se relabeliza como levantamiento). Alias visual largo **solo** si Luis lo pide después, y con nota.

---

## 6. Despliegue sin reglas contradictorias

1. **Migración Alembic** (enum +) en el mismo release que el backend que **acepta** los códigos nuevos. El front viejo solo manda `CUMPLE`/`NO_CUMPLE` → sigue válido.
2. **Backend** (cierre, corrección, KPI según §5) **antes o junto** con frontend. Front nuevo + API vieja = **422**.
3. **Frontend** en el mismo corte de Vercel que el API ya desplegado: selects por subtipo, ocultar las dos contras, hints correctos, labels de lectura.
4. No hay feature flag de datos. Formularios Completar abiertos durante el deploy: recargar.
5. Rollback: quitar valores nuevos del select; el enum **no** se achica (MySQL). Filas ya grabadas con código nuevo siguen leyéndose si el presenter mapea desconocidos a texto crudo.

Orden de PRs sugerido (un release):

1. Migración + modelo + schema (aceptan códigos; reglas de cierre aún no, o sí en el mismo PR de servicio).
2. Servicio de cierre/reencolado + corrección + tests de matriz.
3. Indicadores (con la opción A/B acordada) + tests de kilos/`CUMPLE`.
4. Frontend Completar/Editar/hints/filtros de contra + labels de gestión.

2+3+4 no se mergean a `main` productivos por separado: un No trámites `REALIZADO` sin filtro Sí ** infla ratificación**.

---

## 7. Pruebas mínimas (base de prueba, no prod)

Por cada celda de las tablas de clausura y decomiso, más **cada contra vigente** (local cerrado, clima, zona roja, otros, no es el rubro, dirección incorrecta, no existe, no permite ± acta):

1. Completar y Editar: valor HTTP/DB, `estado_ejecucion`, `estado_iniciador`, bandeja de pendientes.
2. KPI actuaciones realizadas: +1 solo si `REALIZADO`.
3. `ratificaciones_clausura_*` / `ratificaciones_decomiso_*`: +1 **solo** con Sí.
4. `Decomiso.cantidad` del ancla intacto; `kilos_ratificados` solo Sí decomiso y primera visita que cumpla la regla de KPI.
5. Históricos: abrir detalle con `NO SE RATIFICÓ` / `NO PAGÓ…` / `NO_CUMPLE`; no se reescriben; select de edición **puede** mostrar el valor guardado.
6. Cargar actuación: las dos contras no aparecen en alta nueva.
7. 403 de no autorizado; corrección de cierre no duplica iniciador.
8. Verificar e informar y contras de inspección común: regresión.

Tests a extender (no ejecutar acá contra prod): `test_resultado_cumplimiento_oficio_completar_trabajo.py`, `test_completar_trabajo_stab4.py`, `test_corregir_cierre_oficio.py`, `test_indicadores_kilos_ratificados.py`, `test_indicadores_realizadas_base.py`.

---

## 8. Qué no hacer en el primer PR

- Convertir `NO SE RATIFICÓ` → levantamiento.
- Convertir `NO PAGÓ…` → trámites.
- Hacer que **todas** las contras cierren o **todas** reencolen.
- Contar las contras de no realizada como actuación realizada.
- Cambiar kilos del decomiso original.
- Desplegar UI nueva sin backend, o KPI nuevo sin la rama `NO_TRAMITES_RETIRO`.
- Recalcular tablero histórico **sin** el conteo de §5 y el ok de Luis.

---

## Criterio para arrancar código

Listo para implementar cuando Luis (o quien cierre el ticket) elija **A o B** en estadísticas. El resto de la regla de negocio ya está cerrado. Sin esa elección, se puede codear cierre/UI contra base de prueba, pero **no** mergear indicadores a producción.
