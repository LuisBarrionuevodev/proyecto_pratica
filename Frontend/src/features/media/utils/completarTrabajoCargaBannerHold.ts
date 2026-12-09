type Listener = () => void;

let cargaActiva = 0;
const listeners = new Set<Listener>();

/**
 * El aviso del Inspector solo recibe un conteo. No se puede saber si el trabajo
 * de esta carga está dentro de ese número, así que durante la carga se congela
 * el último conteo en vez de restar uno.
 */
export function isCompletarTrabajoCargaBannerHold(): boolean {
  return cargaActiva > 0;
}

export function beginCompletarTrabajoCargaBannerHold(): void {
  cargaActiva += 1;
  if (cargaActiva === 1) emit();
}

export function endCompletarTrabajoCargaBannerHold(): void {
  if (cargaActiva === 0) return;
  cargaActiva -= 1;
  if (cargaActiva === 0) emit();
}

export function subscribeCompletarTrabajoCargaBannerHold(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function inspectorFotosPendientesReloadAction(
  enabled: boolean,
  hold: boolean
): "reset" | "skip" | "fetch" {
  if (!enabled) return "reset";
  if (hold) return "skip";
  return "fetch";
}

function emit(): void {
  for (const listener of listeners) {
    try {
      listener();
    } catch {
      /* ignore */
    }
  }
}

/** Solo tests. */
export function __resetCompletarTrabajoCargaBannerHoldForTests(): void {
  cargaActiva = 0;
  listeners.clear();
}
