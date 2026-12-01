# Digitaliza — próximas prioridades (anotadas en repo)

**Fecha:** 2026-11-30.
**Para qué está este archivo:** que las prioridades **no dependan de la memoria de un chat**. Actualizarlo cuando un ticket cierre o cambie de orden.

Nada de este documento incluye secretos, tokens ni valores reales de producción.

---

## Orden acordado

| # | Ticket | Estado | Entregable |
|---|--------|--------|------------|
| 1 | `V1.1-AUTH-SESION.0` — duración de sesión y envío de relevamientos | **Diagnóstico hecho.** Implementación **no** empezada. | `Frontend/docs/v1_1_auth_sesion_0_relevamiento.md` |
| 2 | `V1.1-TRASPASO-TECNICO.0` — relevamiento integral para instalar, probar, mantener y desplegar | **Ticket preparado. Relevamiento aún no escrito.** Hacerlo **después** de (1). | Ticket: `Frontend/docs/v1_1_traspaso_tecnico_0_ticket.md`. Informe futuro: `Frontend/docs/v1_1_traspaso_tecnico_0_relevamiento.md` |

El parche de sesión (aviso, preservar filas, no wipe en `401`) es un ticket de implementación **posterior** a AUTH-SESION.0, con las recomendaciones de ese informe. No alargar el JWT de producción como único arreglo.

---

## En pausa o pendiente (no son las dos próximas)

| Tema | Estado |
|------|--------|
| Resultados de ratificación / oficios | Pendiente de implementación. Reglas en `Frontend/docs/v1_1_oficios_resultados_0_relevamiento.md`. |
| Fotos pendientes (MEDIA-PENDIENTES) | En pausa. Contrato previo: `Frontend/docs/v1_1_media_pendientes_1_pre_contrato.md`. |

---

## Regla de transferencia

El traspaso **no** lleva contraseñas ni secretos al repositorio, a capturas ni al chat. Solo nombres de variables, para qué sirven, quién otorga el acceso y plantillas con valores **ficticios**. El acceso real se entrega por canal seguro y con autorización.
