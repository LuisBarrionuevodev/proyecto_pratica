import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const here = dirname(fileURLToPath(import.meta.url));

describe("ConfirmDialog contraste", () => {
  it("el cuerpo usa text.primary del tema, no blanco fijo", () => {
    const src = readFileSync(join(here, "ConfirmDialog.tsx"), "utf8");
    expect(src).toContain("confirmDialogBodyTextSx");
    expect(src).toContain('color: "text.primary"');
    expect(src).not.toContain('color: "rgba(255,255,255,0.85)"');
    expect(src).toContain("overflowY: \"auto\"");
    expect(src).toContain("stackActionsOnXs");
  });
});
