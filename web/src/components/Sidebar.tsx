import { useExceptions, usePayables } from "../api/queries";
import { USERS } from "../lib/labels";
import { PAGES, useTheme, useUser, type Page } from "../state";

const ICONS: Record<Page, string[]> = {
  overview: [
    "M3 3h7v9H3z",
    "M14 3h7v5h-7z",
    "M14 12h7v9h-7z",
    "M3 16h7v5H3z",
  ],
  queue: [
    "M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z",
    "M12 9v4",
    "M12 17h.01",
  ],
  approvals: ["M9 11l3 3L22 4", "M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"],
  schedule: ["M3 6a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z", "M16 2v4", "M8 2v4", "M3 10h18"],
  upload: ["M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4", "M17 8l-5-5-5 5", "M12 3v12"],
};

const LABELS: Record<Page, string> = {
  overview: "Visão geral",
  queue: "Fila de exceções",
  approvals: "Aprovações",
  schedule: "Agenda de pagamentos",
  upload: "Enviar documento",
};

interface Props {
  page: Page;
  go: (page: Page) => void;
  openShortcuts: () => void;
}

export function Sidebar({ page, go, openShortcuts }: Props) {
  const { user, setUserId } = useUser();
  const { theme, toggle } = useTheme();
  const exceptions = useExceptions().data;
  const payables = usePayables().data;
  const counts: Partial<Record<Page, { value: string; tone: string }>> = {
    queue: { value: exceptions ? String(exceptions.length) : "…", tone: "warn" },
    approvals: {
      value: payables ? String(payables.filter((p) => p.state === "awaiting_approval").length) : "…",
      tone: "accent",
    },
    schedule: { value: payables ? String(payables.length) : "…", tone: "" },
  };

  return (
    <aside className="sidebar" aria-label="Navegação principal">
      <div className="brand">
        <div className="brand-row">
          <svg className="brand-mark" viewBox="0 0 40 40" fill="none" aria-hidden="true">
            <defs>
              <linearGradient id="hxGrad" x1="0" y1="0" x2="40" y2="40" gradientUnits="userSpaceOnUse">
                <stop offset="0%" stopColor="var(--accent)" />
                <stop offset="100%" stopColor="var(--accent-2)" />
              </linearGradient>
            </defs>
            <polygon points="20,2 36,11 36,29 20,38 4,29 4,11" stroke="url(#hxGrad)" strokeWidth="2.6" fill="none" />
            <path d="M13,12 C21,12 19,28 27,28" stroke="url(#hxGrad)" strokeWidth="2.6" strokeLinecap="round" />
            <path d="M27,12 C19,12 21,28 13,28" stroke="url(#hxGrad)" strokeWidth="2.6" strokeLinecap="round" opacity="0.6" />
            <circle cx="20" cy="20" r="3.2" fill="url(#hxGrad)" />
          </svg>
          <span className="brand-word">HELIX</span>
        </div>
        <div className="brand-sub">
          <span className="brand-company">VERTEX STORE</span>
          <span>FINANCEIRO</span>
        </div>
      </div>

      <div className="user-box">
        <label className="field-label" htmlFor="user-select">
          Usuário (login simulado)
        </label>
        <select
          id="user-select"
          className="select-input"
          value={user.id}
          onChange={(event) => {
            setUserId(event.target.value);
          }}
        >
          {USERS.map((u) => (
            <option key={u.id} value={u.id}>
              {u.name}
            </option>
          ))}
        </select>
        <div className="user-meta">
          <span>{user.roleLabel}</span>
        </div>
      </div>

      <nav className="nav" aria-label="Telas do sistema">
        {PAGES.map((p, i) => {
          const badge = counts[p];
          return (
            <button
              key={p}
              type="button"
              className="nav-btn"
              aria-current={p === page ? "page" : undefined}
              onClick={() => {
                go(p);
              }}
            >
              <span className="nav-left">
                <svg className="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
                  {ICONS[p].map((d) => (
                    <path key={d} d={d} />
                  ))}
                </svg>
                <span>{LABELS[p]}</span>
              </span>
              {badge ? (
                <span className={`nav-badge ${badge.tone}`}>{badge.value}</span>
              ) : (
                <kbd>{i + 1}</kbd>
              )}
            </button>
          );
        })}
      </nav>

      <div className="sidebar-footer">
        <button className="theme-toggle" type="button" onClick={toggle}>
          <span className="switch-track" aria-hidden="true">
            <span className="switch-thumb" />
          </span>
          <span>{theme === "dark" ? "Tema claro" : "Tema escuro"}</span>
        </button>
        <button className="kbd-btn" type="button" title="Atalhos de teclado (?)" aria-label="Atalhos de teclado" onClick={openShortcuts}>
          <kbd>?</kbd>
        </button>
      </div>
    </aside>
  );
}

export { LABELS as PAGE_LABELS };
