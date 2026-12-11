import { useMutation } from "@tanstack/react-query";
import { useEffect, useId, useRef, useState } from "react";
import type { Ref } from "react";
import { useApi, useRefreshAll } from "../api/queries";
import type { DocumentOut, Installment } from "../api/types";
import {
  blankLabels,
  buildPatch,
  flaggedKeys,
  formMode,
  initialValues,
  openFields,
  readInstallments,
} from "../lib/fields";
import { fieldsOf, INSTALLMENT_LABELS } from "../lib/labels";
import { useToast } from "../state";

interface Props {
  doc: DocumentOut;
  showAll: boolean;
  onToggleAll: () => void;
  onReject: () => void;
  onDone: () => void;
  formRef: Ref<HTMLFormElement>;
}

const SUBMIT_LABEL = {
  blank: "Enviar preenchimento",
  confirm: "Confirmar e revalidar",
  fix: "Salvar correção",
} as const;

/**
 * Values come from the document (untrusted): they only ever go into input `value`s and text
 * nodes. Nothing is sent but what the person changed, except the installments of a DANFE being
 * confirmed. Which rule failed, and why, stays the API's call.
 */
export function CorrectionForm({ doc, showAll, onToggleAll, onReject, onDone, formRef }: Props) {
  const api = useApi();
  const refresh = useRefreshAll();
  const toast = useToast();
  const uid = useId();
  const mode = formMode(doc);
  const all = fieldsOf(doc.kind);
  const flagged = flaggedKeys(doc);
  const visible = showAll || mode === "blank" ? all : openFields(doc, mode);

  const [values, setValues] = useState(() => initialValues(doc));
  const known = readInstallments(doc);
  const [installments, setInstallments] = useState<Installment[]>(() =>
    known.length > 0 ? known : [{ number: "001", due_date: "", amount: "" }],
  );
  const [error, setError] = useState<string | null>(null);
  const grid = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const target =
      grid.current?.querySelector<HTMLInputElement>(".form-field.flagged input") ??
      grid.current?.querySelector<HTMLInputElement>("input");
    target?.focus();
  }, []);

  const showInstallments = doc.kind === "nfe" && (mode !== "fix" || showAll);
  const patch = buildPatch(doc, mode, values, installments);
  const save = useMutation({
    mutationFn: () => api.correct(doc.id, patch),
    onSuccess: async () => {
      toast(`${doc.original_name} revalidado e enviado para as regras.`);
      await refresh();
      onDone();
    },
    onError: (failure: Error) => {
      const blanks = blankLabels(doc, values, installments);
      setError(failure.message + (blanks.length > 0 ? ` Campos em branco: ${blanks.join(", ")}.` : ""));
    },
  });

  const canSave = !save.isPending && (mode !== "fix" || Object.keys(patch).length > 0);
  const hidden = all.length - visible.length;

  const setInstallment = (index: number, name: keyof Installment, value: string) => {
    setInstallments((rows) => rows.map((row, i) => (i === index ? { ...row, [name]: value } : row)));
  };

  return (
    <form
      ref={formRef}
      className="form-shell"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        if (!canSave) return;
        setError(null);
        save.mutate();
      }}
    >
      <div className="form-body" ref={grid}>
        {showInstallments ? (
          <div className="dup-box">
            <div className="panel-head" style={{ margin: 0 }}>
              <strong style={{ fontSize: "0.86rem" }}>Duplicatas da nota (conferir no documento)</strong>
              <button
                className="btn btn-sm"
                type="button"
                onClick={() => {
                  setInstallments((rows) => [
                    ...rows,
                    { number: String(rows.length + 1).padStart(3, "0"), due_date: "", amount: "" },
                  ]);
                }}
              >
                + Duplicata
              </button>
            </div>
            <div className="dup-head" aria-hidden="true">
              <span>{INSTALLMENT_LABELS.number}</span>
              <span>{INSTALLMENT_LABELS.due_date}</span>
              <span>{INSTALLMENT_LABELS.amount}</span>
              <span />
            </div>
            {installments.map((row, i) => (
              <div className="dup-row" key={i}>
                {(["number", "due_date", "amount"] as const).map((name) => (
                  <input
                    key={name}
                    className="text-input"
                    value={row[name]}
                    aria-label={`${INSTALLMENT_LABELS[name]} da duplicata ${String(i + 1)}`}
                    onChange={(event) => {
                      setInstallment(i, name, event.target.value);
                    }}
                  />
                ))}
                <button
                  className="btn btn-sm"
                  type="button"
                  aria-label={`Remover duplicata ${String(i + 1)}`}
                  disabled={installments.length === 1}
                  onClick={() => {
                    setInstallments((rows) => rows.filter((_, j) => j !== i));
                  }}
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        ) : null}

        {visible.length > 0 ? (
          <div className="form-grid">
            {visible.map((meta) => (
              <div
                key={meta.key}
                className={`form-field ${meta.full || visible.length === 1 ? "full" : ""} ${flagged.has(meta.key) && mode !== "blank" ? "flagged" : ""}`}
              >
                <label className="field-label" htmlFor={`${uid}-${meta.key}`}>
                  {meta.label}
                  {flagged.has(meta.key) && mode !== "blank" ? " · revisar" : ""}
                </label>
                <input
                  id={`${uid}-${meta.key}`}
                  className="text-input"
                  name={meta.key}
                  value={values[meta.key] ?? ""}
                  aria-describedby={meta.help ? `${uid}-${meta.key}-help` : undefined}
                  onChange={(event) => {
                    setValues((current) => ({ ...current, [meta.key]: event.target.value }));
                  }}
                />
                {meta.help ? (
                  <div className="field-help" id={`${uid}-${meta.key}-help`}>
                    {meta.help}
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        ) : null}

        {mode !== "blank" ? (
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", paddingTop: "0.2rem", gap: "0.5rem" }}>
            <span style={{ fontSize: "0.8125rem", color: "var(--muted)" }}>
              {showAll
                ? "Exibindo todos os campos do documento."
                : `${String(hidden)} campo${hidden === 1 ? "" : "s"} oculto${hidden === 1 ? "" : "s"}.`}
            </span>
            <button className="btn btn-sm" type="button" onClick={onToggleAll}>
              {showAll ? "Mostrar só o necessário" : `Ver todos os ${String(all.length)} campos`}
            </button>
          </div>
        ) : (
          <div style={{ fontSize: "0.8125rem", color: "var(--muted)" }}>
            Nenhum campo foi aproveitado da leitura. Preencha todos, conferindo no documento.
          </div>
        )}
        {error ? (
          <div className="error-note" role="alert">
            {error}
          </div>
        ) : null}
      </div>

      <div className="action-bar">
        <button className="btn btn-danger" type="button" onClick={onReject}>
          Rejeitar <kbd>R</kbd>
        </button>
        <button className="btn btn-primary" type="submit" disabled={!canSave}>
          {SUBMIT_LABEL[mode]}
        </button>
      </div>
    </form>
  );
}
