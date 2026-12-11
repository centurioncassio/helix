import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

/* Browser tests against the real API (e2e/serve_demo.py): the demo batch, 95 exceptions. */

const API = "http://127.0.0.1:8765/api/v1";
const DEMO = resolve(import.meta.dirname, "../../data/demo");

interface Summary {
  exceptions_open: number;
  documents_rejected: number;
  documents_corrected: number;
  payables_awaiting_approval: number;
}

async function summary(page: Page): Promise<Summary> {
  const response = await page.request.get(`${API}/summary`);
  return (await response.json()) as Summary;
}

const items = (page: Page) =>
  page.getByRole("listbox", { name: "Lista de documentos em exceção" }).getByRole("option");

async function openQueue(page: Page) {
  await page.goto("/#/queue");
  await expect(page.getByRole("heading", { level: 1, name: "Fila de exceções" })).toBeVisible();
  await expect(items(page).first()).toBeVisible();
}

async function pick(page: Page, name: string) {
  await page.getByRole("searchbox", { name: "Buscar na fila" }).fill(name);
  await items(page).filter({ hasText: name }).first().click();
  await expect(page.getByRole("heading", { level: 2, name })).toBeVisible();
}

async function switchUser(page: Page, name: string) {
  await page.getByLabel("Usuário (login simulado)").selectOption({ label: name });
}

test.describe.configure({ mode: "serial" });

test("5 telas abrem com dados da API real, sem violação séria de acessibilidade (claro e escuro)", async ({ page }) => {
  await page.goto("/#/overview");
  await expect(page.getByText("Lote demo · 343 docs")).toBeVisible();
  const screens = [
    ["overview", "Visão geral"],
    ["queue", "Fila de exceções"],
    ["approvals", "Aprovações"],
    ["schedule", "Agenda de pagamentos"],
    ["upload", "Enviar documento"],
  ] as const;
  for (const theme of ["dark", "light"]) {
    await page.evaluate((t) => {
      document.documentElement.setAttribute("data-theme", t);
    }, theme);
    for (const [route, title] of screens) {
      await page.goto(`/#/${route}`);
      await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
      if (route === "queue") await expect(items(page).first()).toBeVisible();
      if (route === "approvals") await expect(page.getByRole("article").first()).toBeVisible();
      if (route === "schedule") await expect(page.getByRole("row").nth(1)).toBeVisible();
      await page.waitForTimeout(300);
      const result = await new AxeBuilder({ page })
        .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"])
        // The browser's own PDF viewer is not our markup.
        .exclude("iframe")
        .analyze();
      const serious = result.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
      expect(
        serious.map((v) => `${theme}/${route}: ${v.id} (${String(v.nodes.length)}) ${v.nodes[0]?.html.slice(0, 120) ?? ""}`),
      ).toEqual([]);
      await page.screenshot({ path: `test-results/screens/${theme}-${route}.png` });
    }
  }
  await page.evaluate(() => {
    document.documentElement.setAttribute("data-theme", "dark");
  });
});

test("troca de página com dados carregados não espera o servidor (API com 1,5 s de atraso)", async ({ page }) => {
  const DELAY = 1500;
  await page.route("**/api/v1/**", async (route) => {
    await new Promise((done) => setTimeout(done, DELAY));
    await route.continue();
  });
  const started = Date.now();
  await page.goto("/#/overview");
  await expect(page.getByText("Lote demo · 343 docs")).toBeVisible({ timeout: 10_000 });
  await expect(page.getByRole("button", { name: /Fila de exceções\s*95/ })).toBeVisible({ timeout: 10_000 });
  const firstLoad = Date.now() - started;
  let requests = 0;
  page.on("request", (r) => {
    if (r.url().includes("/api/v1/") && !r.url().endsWith("/file")) requests += 1;
  });

  const waits: number[] = [];
  const hops = [
    ["Fila de exceções", "Fila de exceções"],
    ["Aprovações", "Aprovações"],
    ["Agenda de pagamentos", "Agenda de pagamentos"],
    ["Visão geral", "Visão geral"],
  ] as const;
  for (const [button, title] of hops) {
    const t0 = Date.now();
    await page.getByRole("navigation").getByRole("button", { name: new RegExp(button) }).click();
    await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
    // The lists, the counters and the form are already on screen. The only thing a page may
    // still fetch is the original file of the document just opened (a skeleton inside the viewer).
    await expect(page.locator(".main").getByRole("status", { name: "Carregando" })).toHaveCount(
      title === "Fila de exceções" ? 1 : 0,
    );
    waits.push(Date.now() - t0);
  }
  console.log(`primeira carga (API +${String(DELAY)} ms): ${String(firstLoad)} ms; trocas: ${waits.join(", ")} ms; requisições nas trocas: ${String(requests)}`);
  expect(firstLoad).toBeGreaterThanOrEqual(DELAY);
  // Any hop that waited for the server would take at least DELAY; the bound is tied to it, not to
  // the speed of the runner (the CI runner took 410 ms to render the queue with no request).
  for (const wait of waits) expect(wait).toBeLessThan(DELAY / 2);
  expect(requests).toBe(0);
});

test("usuário: 2 analistas e 1 gestor", async ({ page }) => {
  await page.goto("/#/overview");
  const select = page.getByLabel("Usuário (login simulado)");
  await expect(select.locator("option")).toHaveText(["Ana Analista", "Bruno Analista", "Gil Gestor"]);
  await switchUser(page, "Gil Gestor");
  await expect(page.locator(".user-meta")).toHaveText("Gestor");
  await switchUser(page, "Bruno Analista");
  await expect(page.locator(".user-meta")).toHaveText("Analista");
  await switchUser(page, "Ana Analista");
});

test("corrigir: XML com data incoerente (R07) sai da fila", async ({ page }) => {
  await openQueue(page);
  await page.getByRole("button", { name: "NF-e XML" }).click();
  await page.getByLabel("Filtrar por regra").selectOption("R07");
  await expect(page.getByText(/5 de 95 pendentes/i)).toBeVisible();
  await expect(page.locator("pre")).toContainText("<NFe"); // the original XML, as text
  const field = page.getByLabel(/Emissão/);
  await expect(field).toBeFocused(); // zero friction: the flagged field is already focused
  await field.fill("2018-05-01T10:00:00-03:00");
  const sent = page.waitForRequest((r) => r.url().endsWith("/correct") && r.method() === "POST");
  await page.getByRole("button", { name: "Salvar correção" }).click();
  expect(JSON.parse((await sent).postData() ?? "{}")).toEqual({ fields: { issued_at: "2018-05-01T10:00:00-03:00" } });
  await expect(page.getByText(/revalidado e enviado/)).toBeVisible();
  await expect(page.getByText(/4 de 94 pendentes/i)).toBeVisible();
  expect((await summary(page)).documents_corrected).toBe(1);
});

test("confirmar DANFE com duplicatas: abre direto nelas e envia as duplicatas", async ({ page }) => {
  await openQueue(page);
  await pick(page, "danfe_escaneado_0006.pdf");
  await expect(page.getByText("Duplicatas da nota (conferir no documento)")).toBeVisible();
  await expect(page.getByLabel("Valor (R$) da duplicata 1")).toHaveValue("62.33");
  await page.getByRole("button", { name: "+ Duplicata" }).click();
  await page.getByLabel("Vencimento (AAAA-MM-DD) da duplicata 2").fill("2018-10-16");
  await page.getByLabel("Valor (R$) da duplicata 2").fill("0.00");
  const sent = page.waitForRequest((r) => r.url().endsWith("/correct") && r.method() === "POST");
  await page.getByRole("button", { name: "Confirmar e revalidar" }).click();
  const body = JSON.parse((await sent).postData() ?? "{}") as { fields: { installments: unknown[] } };
  expect(body.fields.installments).toHaveLength(2);
  await expect(page.getByText(/revalidado e enviado/)).toBeVisible();
  await expect.poll(async () => (await summary(page)).exceptions_open).toBe(93);
});

test("preencher à mão: boleto escaneado sem leitura; a API recusa em branco e aceita completo", async ({ page }) => {
  const truth = (JSON.parse(readFileSync(`${DEMO}/gabarito/boleto_0005.json`, "utf-8")) as {
    expected_fields: Record<string, string>;
  }).expected_fields;
  await openQueue(page);
  await pick(page, "escaneado_boleto_0005.pdf");
  await expect(page.getByText("Nenhum campo foi aproveitado da leitura")).toBeVisible();
  await expect(page.getByRole("button", { name: "Enviar preenchimento" })).toBeEnabled();

  // Only some fields: the API refuses and the screen names what is still blank.
  await page.getByLabel(/Linha digitável/).fill(truth.digitable_line ?? "");
  await page.getByRole("button", { name: "Enviar preenchimento" }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Campos em branco" })).toContainText("Vencimento");

  const labels: [RegExp, string][] = [
    [/CNPJ do beneficiário/, "beneficiary_cnpj"],
    [/Pedido/, "order_id"],
    [/Parcela/, "installment_number"],
    [/Vencimento/, "due_date"],
    [/Valor/, "amount"],
  ];
  for (const [label, key] of labels) await page.getByLabel(label).fill(truth[key] ?? "");
  await page.getByLabel(/Parcela/).fill("005");
  await page.getByRole("button", { name: "Enviar preenchimento" }).click();
  await expect(page.getByText(/revalidado e enviado/)).toBeVisible();
  await expect.poll(async () => (await summary(page)).exceptions_open).toBe(92);
});

test("rejeitar: atalho R, motivo obrigatório (I10), documento sai da fila", async ({ page }) => {
  await openQueue(page);
  await page.getByRole("button", { name: "Boleto" }).click();
  await page.getByLabel("Filtrar por regra").selectOption("C02");
  await items(page).first().click();
  await page.keyboard.press("r");
  const dialog = page.getByRole("dialog");
  await expect(dialog).toBeVisible();
  const confirm = dialog.getByRole("button", { name: "Confirmar rejeição" });
  await expect(confirm).toBeDisabled();
  await dialog.getByRole("button", { name: "Documento duplicado já pago" }).click();
  await expect(confirm).toBeEnabled();
  await confirm.click();
  await expect(page.getByText(/rejeitado com motivo registrado/)).toBeVisible();
  await expect.poll(async () => (await summary(page)).documents_rejected).toBe(1);
  await expect.poll(async () => (await summary(page)).exceptions_open).toBe(91);
});

test("aprovar: analista acima da alçada é barrado pela API; troca para o gestor e aprova", async ({ page }) => {
  await page.goto("/#/approvals");
  const before = await summary(page);
  await expect(page.getByRole("article")).toHaveCount(before.payables_awaiting_approval);
  await page.getByRole("button", { name: "Aprovar" }).first().click();
  const note = page.getByRole("alert").filter({ hasText: "I8" });
  await expect(note).toContainText("Acima da alçada de analista");
  await note.getByRole("button", { name: "Trocar para Gil Gestor" }).click();
  await expect(page.locator(".user-meta")).toHaveText("Gestor");
  await page.getByRole("button", { name: "Aprovar" }).first().click();
  await expect(page.getByText(/aprovado e agendado/)).toBeVisible();
  await expect.poll(async () => (await summary(page)).payables_awaiting_approval).toBe(before.payables_awaiting_approval - 1);
});

test("recusar: motivo obrigatório e título sai das aprovações", async ({ page }) => {
  await page.goto("/#/approvals");
  await switchUser(page, "Gil Gestor");
  const before = await summary(page);
  await page.getByRole("button", { name: "Recusar" }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog.getByRole("button", { name: "Confirmar recusa" })).toBeDisabled();
  await dialog.getByRole("textbox").fill("Pedido cancelado");
  await dialog.getByRole("button", { name: "Confirmar recusa" }).click();
  await expect(page.getByText(/recusado\./)).toBeVisible();
  await expect.poll(async () => (await summary(page)).payables_awaiting_approval).toBe(before.payables_awaiting_approval - 1);
});

test("enviar ao ERP: os aprovados passam a exportados; CSV baixa", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/#/schedule");
  const button = page.getByRole("button", { name: /Enviar ao ERP \(\d+\)/ });
  await expect(button).toBeEnabled();
  const count = Number(/\((\d+)\)/.exec((await button.textContent()) ?? "")?.[1]);
  expect(count).toBeGreaterThan(0);
  await button.click();
  await expect(page.getByText(new RegExp(`${String(count)} títulos? enviados? ao ERP simulado`))).toBeVisible({ timeout: 60_000 });
  await expect(page.getByRole("button", { name: "Enviar ao ERP (0)" })).toBeDisabled();
  const exported = (await (await page.request.get(`${API}/erp-sim/payables`)).json()) as unknown[];
  expect(exported.length).toBeGreaterThanOrEqual(count);
  const download = page.waitForEvent("download");
  await page.getByRole("link", { name: "Exportar CSV" }).click();
  expect((await download).suggestedFilename()).toBe("payables.csv");
});

test("PDF embutido: o visualizador do navegador abre com a CSP da API (T16)", async ({ page }) => {
  await openQueue(page);
  const file = page.waitForResponse((r) => r.url().endsWith("/file"));
  await page.getByRole("button", { name: "DANFE" }).click();
  const response = await file;
  expect(response.headers()["content-type"]).toBe("application/pdf");
  const headers = await response.allHeaders();
  console.log("CSP da rota do arquivo:", headers["content-security-policy"]);
  expect(headers["content-security-policy"]).toContain("default-src 'none'");
  const frame = page.locator("iframe");
  await expect(frame).toBeVisible();
  await page.waitForTimeout(2500);
  // A blank frame screenshots to a few hundred bytes; a rendered page is far larger.
  const shot = await frame.screenshot({ path: "test-results/screens/pdf-embedded.png" });
  console.log(`PDF embutido: PNG do visualizador com ${String(shot.length)} bytes`);
  expect(shot.length).toBeGreaterThan(20_000);
});

test("envio: novo, reenvio deduplicado e limite do servidor (429)", async ({ page }) => {
  await page.goto("/#/upload");
  const original = readFileSync(`${DEMO}/nfe/nfe_0000.xml`);
  const input = page.getByLabel("Arquivo XML ou PDF");
  const send = async (name: string, buffer: Buffer) => {
    // The page takes a new file only once the previous upload has settled.
    await expect(input).toBeEnabled();
    await input.setInputFiles({ name, mimeType: "text/xml", buffer });
  };

  await send("novo.xml", Buffer.concat([original, Buffer.from("\n<!-- e2e novo -->")]));
  await expect(page.getByText(/novo\.xml recebido/)).toBeVisible();
  await send("repetido.xml", original);
  await expect(page.getByText(/já tinha sido recebido/)).toBeVisible();
  await expect(page.getByText("Reenvio deduplicado")).toBeVisible();
  await send("outro.xml", Buffer.concat([original, Buffer.from("\n<!-- e2e outro -->")]));
  await expect(page.getByText(/outro\.xml recebido/)).toBeVisible();
  await send("excedente.xml", Buffer.concat([original, Buffer.from("\n<!-- e2e excedente -->")]));
  await expect(page.getByRole("alert").filter({ hasText: "Máximo de 3 envios" })).toBeVisible();
  await expect(page.getByLabel("Arquivo XML ou PDF")).toHaveCount(0);
});
