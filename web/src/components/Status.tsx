import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";

export function Skeleton({ rows = 4 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Carregando" style={{ display: "grid", gap: "0.6rem", padding: "0.5rem" }}>
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="skeleton" style={{ height: "1.6rem" }} />
      ))}
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry: () => void }) {
  return (
    <div className="card error-state" role="alert">
      <p>Não foi possível carregar: {error.message}</p>
      <button className="btn" type="button" onClick={onRetry}>
        Tentar de novo
      </button>
    </div>
  );
}

/** Loading only when there is nothing to show yet; an old copy beats a spinner. */
export function Loaded<T>({
  query,
  children,
}: {
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>;
  if (query.isError) {
    return (
      <ErrorState
        error={query.error}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }
  return <Skeleton />;
}
