import { useExceptions, usePayables, useSummary } from "../api/queries";
import { Loaded } from "../components/Status";
import { formatBRL, formatCents, sumCents } from "../lib/money";
import { PAYABLE_STATES } from "../lib/labels";
import { useQueueUi, type Page } from "../state";

function percent(part: number, total: number): string {
  if (total === 0) return "0,0";
  return (Math.round((part / total) * 1000) / 10).toFixed(1).replace(".", ",");
}

function width(part: number, total: number, floor = 0): string {
  if (total === 0) return `${String(floor)}%`;
  return `${Math.max(floor, (part / total) * 100).toFixed(1)}%`;
}

export function OverviewPage({ go }: { go: (page: Page) => void }) {
  const summary = useSummary();
  const exceptions = useExceptions();
  const payables = usePayables();
  const { patch } = useQueueUi();

  return (
    <>
      <header className="page-header">
        <div className="title-group">
          <h1 className="page-title">Visão geral</h1>
          <span className="eyebrow-tag">CONTAS A PAGAR · VERTEX STORE</span>
        </div>
        <div className="header-right">
          {summary.data ? (
            <div className="period-badge">
              <span className="period-dot" />
              Lote demo · {summary.data.documents_total} docs
            </div>
          ) : null}
          <button
            className="btn btn-sm btn-primary"
            type="button"
            onClick={() => {
              go("queue");
            }}
          >
            Abrir fila{summary.data ? ` (${String(summary.data.exceptions_open)})` : ""}
          </button>
        </div>
      </header>

      <Loaded query={summary}>
        {(s) => (
          <>
            <section className="kpi-grid" aria-label="Indicadores do lote">
              <div className="card kpi">
                <div className="kpi-label">Processados</div>
                <div className="kpi-value">{s.documents_total}</div>
                <div className="kpi-hint">XML, DANFE e boletos</div>
              </div>
              <div className="card kpi good">
                <div className="kpi-label">Conciliação direta</div>
                <div className="kpi-value">{percent(s.documents_reconciled_direct, s.documents_total)}%</div>
                <div className="kpi-hint">{s.documents_reconciled_direct} sem humano</div>
              </div>
              <div className="card kpi warn">
                <div className="kpi-label">Exceções abertas</div>
                <div className="kpi-value">{s.exceptions_open}</div>
                <div className="kpi-hint">Prontas para revisão</div>
              </div>
              <div className="card kpi secondary">
                <div className="kpi-label">Aguardando aprovação</div>
                <div className="kpi-value">{s.payables_awaiting_approval}</div>
                <div className="kpi-hint">{formatBRL(s.payables_awaiting_approval_amount)} em revisão</div>
              </div>
              <div className="card kpi good">
                <div className="kpi-label">Agendado / Exportado</div>
                <div className="kpi-value">{formatBRL(s.payables_scheduled_amount)}</div>
                <div className="kpi-hint">{s.payables_scheduled} títulos prontos</div>
              </div>
            </section>

            <section className="grid-2">
              <div className="card panel">
                <div className="panel-head">
                  <h2 className="panel-title">Destino dos documentos</h2>
                  <span className="panel-stat">3 vias: Pedido ↔ NF-e ↔ Boleto</span>
                </div>
                <p className="panel-sub">Só falhas de regra ou confirmação de IA chegam à fila humana.</p>
                <div className="bar-list">
                  {[
                    ["Conciliados automático", s.documents_reconciled_direct, "good", 0],
                    ["Corrigidos por analista", s.documents_corrected, "", 6],
                    ["Exceções pendentes", s.exceptions_open, "warn", 6],
                    ["Rejeitados com motivo", s.documents_rejected, "bad", 4],
                  ].map(([label, value, tone, floor]) => (
                    <div className="bar-row" key={String(label)}>
                      <span className="bar-label">{label}</span>
                      <div className="bar-track" aria-hidden="true">
                        <div
                          className={`bar-fill ${String(tone)}`}
                          style={{ width: width(Number(value), s.documents_total, Number(value) > 0 ? Number(floor) : 0) }}
                        />
                      </div>
                      <span className="bar-val">{value}</span>
                    </div>
                  ))}
                </div>
              </div>

              <div className="card panel">
                <div className="panel-head">
                  <h2 className="panel-title">Principais motivos na fila</h2>
                  <span className="panel-stat">Clique para abrir filtrado</span>
                </div>
                <p className="panel-sub">Cada código leva direto aos documentos correspondentes.</p>
                <Loaded query={exceptions}>
                  {(docs) => {
                    const counts = new Map<string, number>();
                    for (const doc of docs) {
                      for (const f of doc.findings) counts.set(f.code, (counts.get(f.code) ?? 0) + 1);
                    }
                    const top = [...counts].sort((a, b) => b[1] - a[1]).slice(0, 5);
                    const max = Math.max(1, ...top.map(([, n]) => n));
                    if (top.length === 0) return <div className="empty-state">Fila zerada!</div>;
                    return (
                      <div className="bar-list">
                        {top.map(([code, n]) => (
                          <button
                            key={code}
                            className="bar-row clickable"
                            type="button"
                            onClick={() => {
                              patch({ code, type: "all", search: "", selectedId: null, showAll: false });
                              go("queue");
                            }}
                          >
                            <span className="bar-label">
                              <span className="code-tag">{code}</span>
                            </span>
                            <div className="bar-track" aria-hidden="true">
                              <div className="bar-fill warn" style={{ width: `${((n / max) * 100).toFixed(0)}%` }} />
                            </div>
                            <span className="bar-val">
                              {n} doc{n > 1 ? "s" : ""}
                            </span>
                          </button>
                        ))}
                      </div>
                    );
                  }}
                </Loaded>
              </div>
            </section>
          </>
        )}
      </Loaded>

      <section className="card panel panel-fill">
        <div className="panel-head">
          <h2 className="panel-title">Próximos vencimentos</h2>
          <div style={{ display: "flex", gap: "0.45rem" }}>
            <button
              className="btn btn-sm"
              type="button"
              onClick={() => {
                go("approvals");
              }}
            >
              Aprovações
            </button>
            <button
              className="btn btn-sm"
              type="button"
              onClick={() => {
                go("schedule");
              }}
            >
              Ver agenda completa
            </button>
          </div>
        </div>
        <Loaded query={payables}>
          {(rows) => {
            const upcoming = rows
              .filter((p) => p.state === "approved" || p.state === "awaiting_approval")
              .sort((a, b) => a.due_date.localeCompare(b.due_date))
              .slice(0, 6);
            const total = formatCents(sumCents(upcoming.map((p) => p.amount)));
            return (
              <div className="table-scroll" role="region" aria-label="Próximos vencimentos" tabIndex={0}>
                <table className="table">
                  <caption className="sr-only">Próximos vencimentos, total {total}</caption>
                  <thead>
                    <tr>
                      <th>Vencimento</th>
                      <th>Fornecedor (CNPJ)</th>
                      <th>Pedido</th>
                      <th>Dup.</th>
                      <th className="num">Valor</th>
                      <th>Situação</th>
                    </tr>
                  </thead>
                  <tbody>
                    {upcoming.map((p) => {
                      const st = PAYABLE_STATES[p.state];
                      return (
                        <tr key={p.id}>
                          <td style={{ fontFamily: "var(--font-mono)" }}>{p.due_date}</td>
                          <td style={{ fontFamily: "var(--font-mono)" }}>{p.supplier_cnpj}</td>
                          <td>
                            <span className="code-tag">{p.order_id}</span>
                          </td>
                          <td>{p.installment_number}</td>
                          <td className="num">{formatBRL(p.amount)}</td>
                          <td>
                            <span className={`pill ${st.tone}`}>{st.label}</span>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            );
          }}
        </Loaded>
      </section>
    </>
  );
}
