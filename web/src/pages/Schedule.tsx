import { useMutation } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { CSV_URL } from "../api/client";
import { useApi, usePayables, useRefreshAll } from "../api/queries";
import type { PayableState } from "../api/types";
import { Loaded } from "../components/Status";
import { PAYABLE_STATES } from "../lib/labels";
import { formatBRL, formatCents, sumCents } from "../lib/money";
import { useToast } from "../state";

const FILTERS: ["all" | PayableState, string][] = [
  ["all", "Todos"],
  ["approved", "Aprovado"],
  ["awaiting_approval", "Aguardando aprovação"],
  ["awaiting_boleto", "Aguardando boleto"],
  ["exported", "Exportado"],
  ["refused", "Recusado"],
];

export function SchedulePage() {
  const payables = usePayables();
  const api = useApi();
  const refresh = useRefreshAll();
  const toast = useToast();
  const [filter, setFilter] = useState<"all" | PayableState>("all");
  const [search, setSearch] = useState("");

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (payables.data ?? [])
      .filter((p) => filter === "all" || p.state === filter)
      .filter((p) => !q || `${p.supplier_cnpj} ${p.order_id}`.toLowerCase().includes(q))
      .sort((a, b) => a.due_date.localeCompare(b.due_date));
  }, [payables.data, filter, search]);
  const ready = (payables.data ?? []).filter((p) => p.state === "approved");

  const send = useMutation({
    mutationFn: async () => {
      let sent = 0;
      let failed = 0;
      for (const p of ready) {
        try {
          await api.sendToErp(p.id);
          sent += 1;
        } catch {
          failed += 1;
        }
      }
      return { sent, failed };
    },
    onSuccess: async ({ sent, failed }) => {
      const plural = sent === 1 ? "" : "s";
      toast(
        failed === 0
          ? `${String(sent)} título${plural} enviado${plural} ao ERP simulado.`
          : `${String(sent)} enviado${plural}, ${String(failed)} com falha. Tente de novo.`,
        failed === 0 ? "good" : "warn",
      );
      await refresh();
    },
  });

  return (
    <>
      <header className="page-header">
        <div className="title-group">
          <h1 className="page-title">Agenda de pagamentos</h1>
          <span className="eyebrow-tag">
            {rows.length} títulos · {formatCents(sumCents(rows.map((p) => p.amount)))}
          </span>
        </div>
        <div className="header-right">
          <a className="btn btn-sm btn-link" href={CSV_URL} download="payables.csv">
            Exportar CSV
          </a>
          <button
            className="btn btn-sm btn-primary"
            type="button"
            disabled={ready.length === 0 || send.isPending}
            onClick={() => {
              send.mutate();
            }}
          >
            Enviar ao ERP ({ready.length})
          </button>
        </div>
      </header>

      <div className="toolbar">
        <div className="filter-chips" role="group" aria-label="Filtrar por situação">
          {FILTERS.map(([value, label]) => (
            <button
              key={value}
              className="chip"
              type="button"
              aria-pressed={filter === value}
              onClick={() => {
                setFilter(value);
              }}
            >
              {label}
            </button>
          ))}
        </div>
        <input
          id="search-input"
          className="text-input"
          style={{ width: "230px" }}
          type="search"
          placeholder="Buscar CNPJ ou pedido (/)"
          aria-label="Buscar na agenda"
          value={search}
          onChange={(event) => {
            setSearch(event.target.value);
          }}
        />
      </div>

      <section className="card panel panel-fill">
        <Loaded query={payables}>
          {() => (
            <div className="table-scroll" role="region" aria-label="Títulos da agenda" tabIndex={0}>
              <table className="table">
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
                  {rows.length > 0 ? (
                    rows.map((p) => {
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
                    })
                  ) : (
                    <tr>
                      <td colSpan={6} className="empty-state">
                        Nenhum título para este filtro.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          )}
        </Loaded>
      </section>
    </>
  );
}
