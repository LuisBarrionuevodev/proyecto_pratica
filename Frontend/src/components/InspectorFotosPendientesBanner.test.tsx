/** @jsxImportSource react */
import { createTheme, ThemeProvider } from "@mui/material/styles";
import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";

import { InspectorFotosPendientesBanner } from "./InspectorFotosPendientesBanner";

vi.mock("../hooks/useInspectorFotosPendientesCount", () => ({
  useInspectorFotosPendientesCount: vi.fn(),
}));

import { useInspectorFotosPendientesCount } from "../hooks/useInspectorFotosPendientesCount";

const theme = createTheme();

function renderBanner() {
  return renderToStaticMarkup(
    <MemoryRouter>
      <ThemeProvider theme={theme}>
        <InspectorFotosPendientesBanner />
      </ThemeProvider>
    </MemoryRouter>
  );
}

describe("InspectorFotosPendientesBanner", () => {
  it("oculta el aviso sin pendientes", () => {
    vi.mocked(useInspectorFotosPendientesCount).mockReturnValue({
      count: 0,
      fechas: [],
      enabled: true,
      reload: vi.fn(),
    });
    expect(renderBanner()).toBe("");
  });

  it("sin fechas (API vieja) conserva el enlace habitual", () => {
    vi.mocked(useInspectorFotosPendientesCount).mockReturnValue({
      count: 1,
      fechas: [],
      enabled: true,
      reload: vi.fn(),
    });
    const html = renderBanner();
    expect(html).toContain("Hay un trabajo con fotos pendientes.");
    expect(html).toContain("Ir a Completar trabajos");
    expect(html).toContain("/completarTrabajos");
    expect(html).not.toContain("Ir al día");
  });

  it("muestra días tocables una sola vez y el count de trabajos", () => {
    vi.mocked(useInspectorFotosPendientesCount).mockReturnValue({
      count: 3,
      fechas: ["2026-12-03", "2026-12-09"],
      enabled: true,
      reload: vi.fn(),
    });
    const html = renderBanner();
    expect(html).toContain("Hay 3 trabajos con fotos pendientes.");
    expect(html).toContain("Ir al día");
    expect(html).toContain("03/12/2026");
    expect(html).toContain("09/12/2026");
    expect(html).toContain("/completarTrabajos?fecha=2026-12-03");
    expect(html).toContain("/completarTrabajos?fecha=2026-12-09");
  });

  it("no se muestra para admin/usuario (enabled false)", () => {
    vi.mocked(useInspectorFotosPendientesCount).mockReturnValue({
      count: 2,
      fechas: ["2026-12-09"],
      enabled: false,
      reload: vi.fn(),
    });
    expect(renderBanner()).toBe("");
  });
});
