import { describe, expect, it, vi } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MediaUploadProgress } from "./MediaUploadProgress";

vi.mock("../../../theme/DigitalizaThemeProvider", () => ({
  useDigitalizaTheme: () => ({
    mode: "light" as const,
    colors: {
      text: { primary: "#18202C", muted: "#5C6773" },
      border: { default: "#D8DEE6" },
    },
  }),
}));
import type { MediaQueuedFile } from "../mediaTypes";
import { MEDIA_CATEGORIA_FOTO_ACTA } from "../mediaConstants";

function item(phase: MediaQueuedFile["phase"], idx = 1): MediaQueuedFile {
  return {
    localId: `mq-${idx}`,
    file: new File(["x"], `foto-${idx}.jpg`, { type: "image/jpeg" }),
    categoria: MEDIA_CATEGORIA_FOTO_ACTA,
    tipoDocumento: null,
    phase,
    progressPct: phase === "uploading" ? 40 : 0,
    errorMessage: null,
    archivoId: null,
    previewUrl: null,
  };
}

describe("MediaUploadProgress", () => {
  it("muestra contador N/Total y aviso durante carga", () => {
    const html = renderToStaticMarkup(
      <MediaUploadProgress
        open
        sessionActive
        globalPct={30}
        items={[item("ready", 1), item("uploading", 2), item("pending", 3)]}
      />
    );
    expect(html).toContain("Subiendo fotos");
    expect(html).toContain("No cierres esta pantalla");
    expect(html).toMatch(/2\s*\/\s*3/);
    expect(html).toMatch(/translate="no"/);
    expect(html).toContain("notranslate");
  });

  it("muestra estado final de éxito", () => {
    const html = renderToStaticMarkup(
      <MediaUploadProgress
        open
        sessionActive={false}
        globalPct={100}
        items={[item("ready", 1), item("ready", 2)]}
      />
    );
    expect(html).toContain("Fotos cargadas correctamente");
    expect(html).toContain("Carga finalizada");
  });

  it("muestra 0/Total al iniciar carga", () => {
    const html = renderToStaticMarkup(
      <MediaUploadProgress
        open
        sessionActive
        globalPct={0}
        items={[item("pending", 1), item("pending", 2)]}
      />
    );
    expect(html).toContain("0 / 2");
    expect(html).toContain("Preparando carga");
    expect(html).toContain("Iniciando la foto 1");
  });

  it("muestra Confirmando sin anunciar éxito ni el modo de pendientes", () => {
    const html = renderToStaticMarkup(
      <MediaUploadProgress
        open
        confirming
        sessionActive={false}
        globalPct={100}
        items={[item("ready", 1), item("ready", 2)]}
      />
    );
    expect(html).toContain("Confirmando…");
    expect(html).toContain("Todavía no se anuncia el éxito");
    expect(html).toContain("No cierres esta pantalla");
    expect(html).toMatch(/2\s*\/\s*2/);
    expect(html).not.toContain("Fotos cargadas correctamente");
    expect(html).not.toContain("Carga finalizada");
    expect(html).not.toContain("subí las fotos");
    expect(html).not.toContain("CONTINUAR SUBIDA");
    expect(html).not.toContain("FINALIZAR POR AHORA");
  });

  it("muestra Confirmando aunque la cola local ya se haya limpiado", () => {
    const html = renderToStaticMarkup(
      <MediaUploadProgress open confirming sessionActive={false} globalPct={0} items={[]} />
    );
    expect(html).toContain("Confirmando…");
    expect(html).toContain("Esperando la respuesta del servidor");
    expect(html).not.toContain("Fotos cargadas correctamente");
  });

  it("muestra copy de carga interrumpida", () => {
    const html = renderToStaticMarkup(
      <MediaUploadProgress
        open
        sessionActive={false}
        globalPct={50}
        items={[item("ready", 1), item("error", 2)]}
      />
    );
    expect(html).toContain("Carga interrumpida");
    expect(html).toContain("Se guardaron las fotos anteriores");
  });
});
