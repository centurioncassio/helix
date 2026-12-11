import { useQuery } from "@tanstack/react-query";
import { fileUrl } from "../api/client";
import type { DocumentOut } from "../api/types";
import { Skeleton } from "./Status";

async function fetchText(url: string): Promise<string> {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`Falha ${String(response.status)}`);
  return response.text();
}

/**
 * The original, byte for byte. The XML arrives as text/plain and is rendered as a React text
 * node (never parsed or injected as markup, T16); the PDF is the browser's own viewer.
 */
export function DocViewer({ doc }: { doc: DocumentOut }) {
  const url = fileUrl(doc.id);
  const isXml = doc.format === "xml";
  const text = useQuery({
    queryKey: ["file", doc.id],
    queryFn: () => fetchText(url),
    enabled: isXml,
    staleTime: Infinity,
  });

  return (
    <div className="doc-viewer">
      <div className="doc-viewer-bar">
        <span>
          <strong>Documento original</strong>
        </span>
        <a className="btn btn-sm btn-link" href={url} target="_blank" rel="noopener noreferrer">
          Abrir em nova aba
        </a>
      </div>
      {isXml ? (
        <div className="doc-viewer-body">
          {text.isError ? <div className="error-note">Não foi possível abrir o arquivo.</div> : null}
          {text.data === undefined && !text.isError ? <Skeleton rows={6} /> : null}
          {text.data !== undefined ? (
            <div className="doc-paper">
              <pre className="xml-pre doc-text" tabIndex={0} aria-label="Conteúdo do XML">
                {text.data}
              </pre>
            </div>
          ) : null}
        </div>
      ) : (
        <iframe className="doc-frame" src={url} title={`Documento original: ${doc.original_name}`} />
      )}
    </div>
  );
}
