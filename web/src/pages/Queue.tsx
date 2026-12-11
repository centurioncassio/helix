import { useMutation } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useApi, useExceptions, useRefreshAll } from "../api/queries";
import type { DocumentOut } from "../api/types";
import { CorrectionForm } from "../components/CorrectionForm";
import { DocViewer } from "../components/DocViewer";
import { ReasonModal } from "../components/ReasonModal";
import { Loaded } from "../components/Status";
import { formMode, textOf } from "../lib/fields";
import { REJECT_REASONS } from "../lib/labels";
import { formatBRL } from "../lib/money";
import { useQueueUi, useToast, type Page, type QueueUi, type TypeFilter } from "../state";

const TYPE_CHIPS: [TypeFilter, string][] = [
  ["all", "Todos"],
  ["xml", "NF-e XML"],
  ["danfe", "DANFE"],
  ["boleto", "Boleto"],
];

function tagOf(doc: DocumentOut): string {
  if (doc.format === "xml") return "XML";
  return doc.kind === "nfe" ? "DANFE" : "BOLETO";
}

function party(doc: DocumentOut): string {
  return textOf(doc.extracted_fields?.issuer_cnpj ?? doc.extracted_fields?.beneficiary_cnpj);
}

function amountOf(doc: DocumentOut): string | null {
  const value = textOf(doc.extracted_fields?.total ?? doc.extracted_fields?.amount);
  return value ? formatBRL(value) : null;
}

function matches(doc: DocumentOut, ui: QueueUi): boolean {
  if (ui.type === "xml" && doc.format !== "xml") return false;
  if (ui.type === "danfe" && !(doc.kind === "nfe" && doc.format !== "xml")) return false;
  if (ui.type === "boleto" && doc.kind !== "boleto") return false;
  if (ui.code !== "all" && !doc.findings.some((f) => f.code === ui.code)) return false;
  const q = ui.search.trim().toLowerCase();
  if (!q) return true;
  const fields = doc.extracted_fields ?? {};
  const haystack = [
    doc.original_name,
    textOf(fields.order_reference),
    textOf(fields.order_id),
    party(doc),
    ...doc.findings.map((f) => f.code),
  ];
  return haystack.join(" ").toLowerCase().includes(q);
}

function nextStep(doc: DocumentOut): string {
  const mode = formMode(doc);
  if (mode === "blank")
    return "A leitura não aproveitou nenhum campo. Preencha todos, conferindo no documento ao lado.";
  if (mode === "confirm")
    return "Confira as duplicatas no documento ao lado e confirme, ou ajuste o que estiver diferente.";
  return "Corrija o campo destacado conferindo no documento ao lado, ou rejeite o documento.";
}

export function QueuePage({ go }: { go: (page: Page) => void }) {
  const query = useExceptions();
  return (
    <Loaded query={query}>
      {(docs) => <Queue docs={docs} go={go} />}
    </Loaded>
  );
}

function Queue({ docs, go }: { docs: DocumentOut[]; go: (page: Page) => void }) {
  const { ui, patch } = useQueueUi();
  const api = useApi();
  const refresh = useRefreshAll();
  const toast = useToast();
  const formRef = useRef<HTMLFormElement>(null);
  const [rejecting, setRejecting] = useState(false);

  const list = useMemo(() => docs.filter((d) => matches(d, ui)), [docs, ui]);
  const codes = useMemo(
    () => [...new Set(docs.flatMap((d) => d.findings.map((f) => f.code)))].sort(),
    [docs],
  );
  const index = Math.max(0, list.findIndex((d) => d.id === ui.selectedId));
  const active = list[index];

  const select = (id: string) => {
    patch({ selectedId: id, showAll: false });
  };
  const step = (delta: number) => {
    const next = list[(index + delta + list.length) % list.length];
    if (next) select(next.id);
  };
  const neighbor = () => list[index + 1] ?? list[index - 1];

  const reject = useMutation({
    mutationFn: (reason: string) => {
      if (!active) throw new Error("nothing selected");
      return api.reject(active.id, reason);
    },
    onSuccess: async () => {
      const name = active?.original_name ?? "Documento";
      patch({ selectedId: neighbor()?.id ?? null, showAll: false });
      setRejecting(false);
      toast(`${name} rejeitado com motivo registrado.`, "warn");
      await refresh();
    },
  });

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key === "Enter") {
        formRef.current?.requestSubmit();
        return;
      }
      const el = event.target;
      const typing = el instanceof HTMLElement && ["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName);
      if (typing || event.ctrlKey || event.metaKey || event.altKey || rejecting) return;
      if (event.key === "j" || event.key === "J" || event.key === "ArrowDown") {
        event.preventDefault();
        step(1);
      } else if (event.key === "k" || event.key === "K" || event.key === "ArrowUp") {
        event.preventDefault();
        step(-1);
      } else if ((event.key === "r" || event.key === "R") && active) {
        event.preventDefault();
        setRejecting(true);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  });

  return (
    <>
      <header className="page-header">
        <div className="title-group">
          <h1 className="page-title">Fila de exceções</h1>
          <span className="eyebrow-tag">
            {list.length} de {docs.length} pendentes
          </span>
        </div>
        {active ? (
          <div className="header-right">
            <span style={{ fontSize: "0.825rem", color: "var(--muted)", fontFamily: "var(--font-mono)" }}>
              Item {index + 1} de {list.length}
            </span>
            <button className="btn btn-sm" type="button" disabled={list.length <= 1} onClick={() => { step(-1); }}>
              ← Anterior
            </button>
            <button className="btn btn-sm" type="button" disabled={list.length <= 1} onClick={() => { step(1); }}>
              Próximo →
            </button>
          </div>
        ) : null}
      </header>

      <div className="toolbar">
        <div className="filter-chips" role="group" aria-label="Filtrar por tipo">
          {TYPE_CHIPS.map(([value, label]) => (
            <button
              key={value}
              className="chip"
              type="button"
              aria-pressed={ui.type === value}
              onClick={() => {
                patch({ type: value });
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <div style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
          <select
            className="select-input"
            style={{ width: "auto", minWidth: "170px" }}
            aria-label="Filtrar por regra"
            value={ui.code}
            onChange={(event) => {
              patch({ code: event.target.value });
            }}
          >
            <option value="all">Todos os motivos</option>
            {codes.map((c) => (
              <option key={c} value={c}>
                {c}
              </option>
            ))}
          </select>
          <input
            id="search-input"
            className="text-input"
            style={{ width: "220px" }}
            type="search"
            placeholder="Buscar arquivo, pedido (/)"
            aria-label="Buscar na fila"
            value={ui.search}
            onChange={(event) => {
              patch({ search: event.target.value });
            }}
          />
        </div>
      </div>

      {!active ? (
        <div className="card empty-state" style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}>
          <h2 className="panel-title">{docs.length === 0 ? "Fila zerada" : "Nenhuma exceção encontrada"}</h2>
          <p className="panel-sub" style={{ marginTop: "0.35rem" }}>
            {docs.length === 0
              ? "Nada aguarda revisão. Envie um documento para testar o fluxo."
              : "Limpe os filtros para ver todas as exceções."}
          </p>
          {docs.length === 0 ? (
            <button className="btn btn-primary" type="button" onClick={() => { go("upload"); }}>
              Enviar documento
            </button>
          ) : (
            <button
              className="btn btn-primary"
              type="button"
              onClick={() => {
                patch({ type: "all", code: "all", search: "" });
              }}
            >
              Limpar filtros
            </button>
          )}
        </div>
      ) : (
        <div className="queue-split">
          <div className="card queue-list" role="listbox" aria-label="Lista de documentos em exceção">
            {list.map((doc) => {
              const amount = amountOf(doc);
              return (
                <button
                  key={doc.id}
                  className="queue-item"
                  type="button"
                  role="option"
                  aria-selected={doc.id === active.id}
                  onClick={() => {
                    select(doc.id);
                  }}
                >
                  <div className="queue-item-top">
                    <span className="queue-item-name" title={doc.original_name}>
                      {doc.original_name}
                    </span>
                    <span className="code-tag">{doc.findings[0]?.code ?? "EXCECAO"}</span>
                  </div>
                  <div className="queue-item-meta">
                    <span>
                      {tagOf(doc)}
                      {party(doc) ? ` · ${party(doc)}` : ""}
                    </span>
                    {amount ? <strong style={{ fontFamily: "var(--font-mono)", color: "var(--text)" }}>{amount}</strong> : null}
                  </div>
                </button>
              );
            })}
          </div>

          <div className="card queue-detail">
            <div className="panel-head">
              <div>
                <h2 className="panel-title">{active.original_name}</h2>
                <div style={{ fontSize: "0.8125rem", color: "var(--muted)" }}>
                  {tagOf(active)}
                  {party(active) ? ` · ${party(active)}` : ""}
                </div>
              </div>
              <span className={`pill ${formMode(active) === "blank" ? "bad" : "warn"}`}>
                {formMode(active) === "blank" ? "Preenchimento manual" : (active.findings[0]?.code ?? "")}
              </span>
            </div>

            <div className={`next-step-banner ${formMode(active) === "blank" ? "bad" : ""}`}>
              <div className="finding-title">
                <span>O que fazer agora:</span>
                <span style={{ fontWeight: 500 }}>{nextStep(active)}</span>
              </div>
              {active.findings.map((f) => (
                <div className="finding-detail" key={`${f.code}-${f.reason}`}>
                  <strong>{f.code}:</strong> {f.motive} <span>{f.reason}</span>
                </div>
              ))}
            </div>

            <div className="workspace-grid">
              <DocViewer key={`viewer-${active.id}`} doc={active} />
              <CorrectionForm
                key={`form-${active.id}`}
                doc={active}
                formRef={formRef}
                showAll={ui.showAll}
                onToggleAll={() => {
                  patch({ showAll: !ui.showAll });
                }}
                onReject={() => {
                  setRejecting(true);
                }}
                onDone={() => {
                  patch({ selectedId: neighbor()?.id ?? null, showAll: false });
                }}
              />
            </div>
          </div>
        </div>
      )}

      {rejecting && active ? (
        <ReasonModal
          title={`Rejeitar ${active.original_name}`}
          sub="A rejeição encerra o documento sem criar título a pagar."
          chips={REJECT_REASONS}
          confirmLabel="Confirmar rejeição"
          busy={reject.isPending}
          error={reject.error?.message ?? null}
          onConfirm={(reason) => {
            reject.mutate(reason);
          }}
          onClose={() => {
            setRejecting(false);
            reject.reset();
          }}
        />
      ) : null}
    </>
  );
}
