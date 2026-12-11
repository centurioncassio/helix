import { useId, useState } from "react";
import { Modal } from "./Modal";

interface Props {
  title: string;
  sub: string;
  chips: string[];
  confirmLabel: string;
  busy: boolean;
  error: string | null;
  onConfirm: (reason: string) => void;
  onClose: () => void;
}

/** A reason is mandatory (I10): the confirm button stays off until one is typed or picked. */
export function ReasonModal({ title, sub, chips, confirmLabel, busy, error, onConfirm, onClose }: Props) {
  const [reason, setReason] = useState("");
  const inputId = useId();
  const text = reason.trim();
  return (
    <Modal title={title} onClose={onClose}>
      <div className="finding-detail">{sub}</div>
      <div className="filter-chips">
        {chips.map((chip) => (
          <button
            key={chip}
            type="button"
            className="chip"
            onClick={() => {
              setReason(chip);
            }}
          >
            {chip}
          </button>
        ))}
      </div>
      <div>
        <label className="field-label" htmlFor={inputId}>
          Motivo (registrado na trilha · I10)
        </label>
        <textarea
          id={inputId}
          className="textarea-input"
          rows={2}
          placeholder="Descreva o motivo..."
          value={reason}
          onChange={(event) => {
            setReason(event.target.value);
          }}
          onKeyDown={(event) => {
            if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && text && !busy) onConfirm(text);
          }}
        />
      </div>
      {error ? (
        <div className="error-note" role="alert">
          {error}
        </div>
      ) : null}
      <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
        <button className="btn btn-sm" type="button" onClick={onClose}>
          Cancelar
        </button>
        <button
          className="btn btn-sm btn-danger"
          type="button"
          disabled={!text || busy}
          onClick={() => {
            onConfirm(text);
          }}
        >
          {confirmLabel}
        </button>
      </div>
    </Modal>
  );
}
