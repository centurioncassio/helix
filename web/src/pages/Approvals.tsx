import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useApi, usePayables, useRefreshAll } from "../api/queries";
import type { PayableOut } from "../api/types";
import { ReasonModal } from "../components/ReasonModal";
import { Loaded } from "../components/Status";
import { explainRule, REFUSE_REASONS, USERS } from "../lib/labels";
import { formatBRL } from "../lib/money";
import { useToast, useUser } from "../state";

export function ApprovalsPage() {
  const payables = usePayables();
  const { user, setUserId } = useUser();
  const api = useApi();
  const refresh = useRefreshAll();
  const toast = useToast();
  const [refused, setRefused] = useState<PayableOut | null>(null);
  // What the API said when it refused an approval, per payable (I8/I9 live in the API).
  const [blocked, setBlocked] = useState<Record<string, string>>({});

  const approve = useMutation({
    mutationFn: (p: PayableOut) => api.approve(p.id),
    onSuccess: async (_, p) => {
      setBlocked((all) => Object.fromEntries(Object.entries(all).filter(([id]) => id !== p.id)));
      toast(`Título ${p.order_id} (${formatBRL(p.amount)}) aprovado e agendado.`);
      await refresh();
    },
    onError: (failure, p) => {
      setBlocked((all) => ({ ...all, [p.id]: explainRule(failure.message) }));
    },
  });

  const refuse = useMutation({
    mutationFn: ({ p, reason }: { p: PayableOut; reason: string }) => api.refuse(p.id, reason),
    onSuccess: async (_, { p }) => {
      setRefused(null);
      toast(`Título ${p.order_id} recusado.`, "warn");
      await refresh();
    },
  });

  return (
    <>
      <header className="page-header">
        <div className="title-group">
          <h1 className="page-title">Aprovações</h1>
          <span className="eyebrow-tag">ALÇADA E SEGREGAÇÃO (I8 · I9)</span>
        </div>
        <div className="header-right">
          <div className="period-badge">
            <span className="period-dot" />
            {user.name} · {user.roleLabel}
          </div>
        </div>
      </header>

      <Loaded query={payables}>
        {(rows) => {
          const pending = rows.filter((p) => p.state === "awaiting_approval");
          if (pending.length === 0) {
            return (
              <div className="card empty-state" style={{ flex: 1, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center" }}>
                <h2 className="panel-title">Nenhum título aguardando aprovação</h2>
                <p className="panel-sub" style={{ marginTop: "0.35rem" }}>
                  Todos os títulos pendentes já foram decididos.
                </p>
              </div>
            );
          }
          return (
            <section className="approval-grid" aria-label="Títulos aguardando aprovação">
              {pending.map((p) => (
                <article className="card approval-card" key={p.id}>
                  <div className="panel-head" style={{ margin: 0 }}>
                    <div>
                      <h2 className="panel-title">Pedido {p.order_id}</h2>
                      <div style={{ fontSize: "0.8125rem", color: "var(--muted)", fontFamily: "var(--font-mono)" }}>
                        CNPJ {p.supplier_cnpj}
                      </div>
                    </div>
                    <strong style={{ fontFamily: "var(--font-display)", fontSize: "1.32rem", fontVariantNumeric: "tabular-nums" }}>
                      {formatBRL(p.amount)}
                    </strong>
                  </div>
                  <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap", alignItems: "center" }}>
                    <span className="code-tag">Dup. {p.installment_number}</span>
                    <span className="pill warn">Vence {p.due_date}</span>
                  </div>

                  {blocked[p.id] ? (
                    <div className="guard-note" role="alert">
                      <span>{blocked[p.id]}</span>
                      <span style={{ display: "flex", gap: "0.4rem", flexWrap: "wrap" }}>
                        {USERS.filter((u) => u.id !== user.id).map((u) => (
                          <button
                            key={u.id}
                            className="btn btn-sm"
                            type="button"
                            onClick={() => {
                              setUserId(u.id);
                              toast(`Usuário alterado para ${u.name}.`);
                            }}
                          >
                            Trocar para {u.name}
                          </button>
                        ))}
                      </span>
                    </div>
                  ) : null}

                  <div className="row-actions">
                    <button
                      className="btn btn-primary"
                      type="button"
                      disabled={approve.isPending}
                      onClick={() => {
                        approve.mutate(p);
                      }}
                    >
                      Aprovar
                    </button>
                    <button
                      className="btn btn-danger"
                      type="button"
                      onClick={() => {
                        refuse.reset();
                        setRefused(p);
                      }}
                    >
                      Recusar
                    </button>
                  </div>
                </article>
              ))}
            </section>
          );
        }}
      </Loaded>

      {refused ? (
        <ReasonModal
          title={`Recusar título ${refused.order_id}`}
          sub={`CNPJ ${refused.supplier_cnpj} · ${formatBRL(refused.amount)}`}
          chips={REFUSE_REASONS}
          confirmLabel="Confirmar recusa"
          busy={refuse.isPending}
          error={refuse.error?.message ?? null}
          onConfirm={(reason) => {
            refuse.mutate({ p: refused, reason });
          }}
          onClose={() => {
            setRefused(null);
          }}
        />
      ) : null}
    </>
  );
}
