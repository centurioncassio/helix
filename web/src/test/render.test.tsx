import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { DocumentOut } from "../api/types";
import { App } from "../App";
import { makeClient, Providers } from "../Providers";

const HOSTILE = `<img src=x onerror="window.pwned=1"><script>window.pwned=1</script>`;

const doc: DocumentOut = {
  id: "doc-1",
  kind: "nfe",
  format: "xml",
  state: "exception",
  content_hash: "h",
  original_name: `nota ${HOSTILE}.xml`,
  size_bytes: 10,
  received_at: "2026-01-01T00:00:00",
  attempts: 0,
  findings: [{ code: "R01", severity: "error", reason: `detalhe ${HOSTILE}`, motive: `motivo ${HOSTILE}` }],
  extracted_fields: { issuer_cnpj: HOSTILE, installments: [] },
};

function stubApi() {
  vi.stubGlobal(
    "fetch",
    vi.fn((input: string) => {
      const json = (body: unknown) => Promise.resolve(new Response(JSON.stringify(body)));
      if (input.endsWith("/file")) return Promise.resolve(new Response(`<NFe>${HOSTILE}</NFe>`));
      if (input.endsWith("/exceptions")) return json([doc]);
      if (input.endsWith("/payables")) return json([]);
      return json({
        documents_total: 1,
        documents_reconciled_direct: 0,
        documents_corrected: 0,
        documents_rejected: 0,
        exceptions_open: 1,
        payables_awaiting_approval: 0,
        payables_awaiting_approval_amount: "0.00",
        payables_scheduled: 0,
        payables_scheduled_amount: "0.00",
      });
    }),
  );
}

describe("text that comes from the document (#103)", () => {
  it("is shown as text and never becomes markup", async () => {
    stubApi();
    window.location.hash = "#/queue";
    render(
      <Providers client={makeClient()}>
        <App />
      </Providers>,
    );

    // The file name, the finding detail and the raw XML all show the hostile string literally.
    await screen.findByRole("heading", { level: 2, name: /nota <img src=x/ });
    await waitFor(() => {
      expect(screen.getByLabelText("Conteúdo do XML")).toHaveTextContent(`<NFe>${HOSTILE}</NFe>`);
    });
    expect(screen.getAllByText(/detalhe .*<img/).length).toBeGreaterThan(0);

    // No element was born from that text, and nothing ran.
    expect(document.querySelector("main img, main script")).toBeNull();
    expect((window as unknown as { pwned?: number }).pwned).toBeUndefined();
    const field = await screen.findByLabelText(/CNPJ do emitente/);
    expect(field).toHaveValue(HOSTILE);
  });

  it("keeps the queue selection when the page changes", async () => {
    stubApi();
    window.location.hash = "#/queue";
    render(
      <Providers client={makeClient()}>
        <App />
      </Providers>,
    );
    await screen.findByRole("heading", { level: 2, name: /nota/ });
    await userEvent.click(screen.getByRole("button", { name: /Visão geral/ }));
    await screen.findByRole("heading", { level: 1, name: "Visão geral" });
    await userEvent.click(screen.getByRole("button", { name: /Fila de exceções/ }));
    expect(await screen.findByRole("heading", { level: 2, name: /nota/ })).toBeInTheDocument();
  });
});
