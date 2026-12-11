import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const src = readFileSync(resolve(process.cwd(), "src/Containers/CompletarTrabajos/index.tsx"), "utf8");

describe("CompletarTrabajos fecha desde aviso", () => {
  it("abre la grilla del día del query sin completar un trabajo", () => {
    expect(src).toContain("parseCompletarTrabajosFechaQuery");
    expect(src).toContain("COMPLETAR_TRABAJOS_FECHA_QUERY");
    expect(src).toContain("setVista(\"grid\")");
    expect(src).not.toContain("setModalRow");
    expect(src).not.toContain("onOpenCompletarModal");
  });
});
