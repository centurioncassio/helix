import { useMutation } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { ApiError } from "../api/client";
import { useApi, useRefreshAll } from "../api/queries";
import type { DocumentKind } from "../api/types";
import { useToast, type Page } from "../state";

interface Sent {
  name: string;
  hash: string;
  status: string;
  tone: string;
  dest: string;
}

const KIND_LABELS: Record<DocumentKind, string> = {
  nfe: "NF-e (XML ou DANFE em PDF)",
  boleto: "Boleto (PDF)",
};

export function UploadPage({ go }: { go: (page: Page) => void }) {
  const api = useApi();
  const refresh = useRefreshAll();
  const toast = useToast();
  const [kind, setKind] = useState<DocumentKind>("nfe");
  const [history, setHistory] = useState<Sent[]>([]);
  const [dragging, setDragging] = useState(false);
  const [lock, setLock] = useState<{ message: string; until: number } | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!lock) return;
    const timer = setTimeout(() => {
      setLock(null);
    }, Math.max(0, lock.until - Date.now()));
    return () => {
      clearTimeout(timer);
    };
  }, [lock]);

  const upload = useMutation({
    mutationFn: (file: File) => api.upload(file, kind),
    onSuccess: (result, file) => {
      setProblem(null);
      const hash = result.content_hash.slice(0, 12);
      if (result.resent) {
        setHistory((h) => [{ name: file.name, hash, status: "Reenvio deduplicado", tone: "info", dest: "Nada duplicado (I1)" }, ...h]);
        toast("Este arquivo já tinha sido recebido; nada foi duplicado.", "warn");
      } else {
        setHistory((h) => [{ name: file.name, hash, status: "Recebido", tone: "good", dest: "Processando" }, ...h]);
        toast(`${file.name} recebido. O resultado aparece na fila ou na agenda.`, "good", {
          label: "Abrir fila",
          onClick: () => {
            go("queue");
          },
        });
      }
      // Not awaited: the upload is done, and a file chosen meanwhile must not be dropped.
      void refresh();
      // The worker processes in the background: look again a few times.
      for (const wait of [3000, 8000, 15000]) setTimeout(() => void refresh(), wait);
    },
    onError: (failure, file) => {
      if (failure instanceof ApiError && failure.status === 429) {
        setLock({ message: failure.message, until: Date.now() + (failure.retryAfter ?? 60) * 1000 });
      } else {
        setProblem(failure.message);
      }
      setHistory((h) => [{ name: file.name, hash: "—", status: "Recusado", tone: "bad", dest: failure.message }, ...h]);
    },
  });

  const take = (file: File | undefined) => {
    if (file && !upload.isPending) upload.mutate(file);
  };

  return (
    <>
      <header className="page-header">
        <div className="title-group">
          <h1 className="page-title">Enviar documento</h1>
          <span className="eyebrow-tag">UPLOAD · SHA-256 (I1) · LIMITE NO SERVIDOR (T13)</span>
        </div>
      </header>

      <section className="grid-2" style={{ flex: 1, minHeight: 0 }}>
        <div className="card panel" style={{ gap: "0.8rem" }}>
          <div className="panel-head">
            <h2 className="panel-title">Novo arquivo</h2>
            <span className="panel-stat">XML ou PDF · até 10 MB</span>
          </div>

          {lock ? (
            <div className="guard-note" role="alert">
              <span>{lock.message} As outras telas seguem ativas.</span>
            </div>
          ) : (
            <>
              <div>
                <label className="field-label" htmlFor="upload-kind">
                  Tipo do documento
                </label>
                <select
                  id="upload-kind"
                  className="select-input"
                  value={kind}
                  onChange={(event) => {
                    setKind(event.target.value as DocumentKind);
                  }}
                >
                  {(Object.keys(KIND_LABELS) as DocumentKind[]).map((k) => (
                    <option key={k} value={k}>
                      {KIND_LABELS[k]}
                    </option>
                  ))}
                </select>
              </div>

              <label
                className={`dropzone ${dragging ? "dragover" : ""}`}
                onDragOver={(event) => {
                  event.preventDefault();
                  setDragging(true);
                }}
                onDragLeave={() => {
                  setDragging(false);
                }}
                onDrop={(event) => {
                  event.preventDefault();
                  setDragging(false);
                  take(event.dataTransfer.files[0]);
                }}
              >
                <input
                  ref={input}
                  type="file"
                  accept=".xml,.pdf"
                  className="sr-only"
                  aria-label="Arquivo XML ou PDF"
                  disabled={upload.isPending}
                  onChange={(event) => {
                    take(event.target.files?.[0]);
                    event.target.value = "";
                  }}
                />
                <div style={{ fontFamily: "var(--font-display)", fontWeight: 700, fontSize: "1rem" }}>
                  {upload.isPending ? "Enviando..." : "Arraste um arquivo XML ou PDF aqui"}
                </div>
                <div style={{ color: "var(--muted)", fontSize: "0.835rem", marginTop: "0.25rem" }}>
                  ou clique para escolher no computador
                </div>
              </label>
              {problem ? (
                <div className="error-note" role="alert">
                  {problem}
                </div>
              ) : null}
            </>
          )}
        </div>

        <div className="card panel">
          <div className="panel-head">
            <h2 className="panel-title">Envios desta sessão</h2>
            <span className="panel-stat">{history.length}</span>
          </div>
          <p className="panel-sub">Cada arquivo é verificado por magic bytes e hash antes de entrar no processador.</p>
          {history.length === 0 ? (
            <div className="empty-state">Nenhum envio realizado nesta sessão.</div>
          ) : (
            <div className="table-scroll" role="region" aria-label="Envios desta sessão" tabIndex={0}>
              <table className="table">
                <thead>
                  <tr>
                    <th>Arquivo</th>
                    <th>Resultado</th>
                    <th>Destino</th>
                  </tr>
                </thead>
                <tbody>
                  {history.map((h, i) => (
                    <tr key={`${h.name}-${String(i)}`}>
                      <td>
                        <strong>{h.name}</strong>
                        <br />
                        <span style={{ fontSize: "0.8125rem", color: "var(--muted)", fontFamily: "var(--font-mono)" }}>{h.hash}</span>
                      </td>
                      <td>
                        <span className={`pill ${h.tone}`}>{h.status}</span>
                      </td>
                      <td>{h.dest}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </>
  );
}
