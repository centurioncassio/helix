import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { USERS, type DemoUser } from "./lib/labels";

function stored(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}

function store(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Private mode: the choice just does not survive a reload.
  }
}

/* ---------- user (simulated login) ---------- */

interface UserState {
  user: DemoUser;
  setUserId: (id: string) => void;
}

const UserContext = createContext<UserState | null>(null);

export function UserProvider({ children }: { children: ReactNode }) {
  const [id, setId] = useState(() => stored("helix.user") ?? USERS[0]?.id ?? "");
  const value = useMemo<UserState>(() => {
    const user = USERS.find((u) => u.id === id) ?? USERS[0];
    if (!user) throw new Error("no users configured");
    return {
      user,
      setUserId: (next) => {
        store("helix.user", next);
        setId(next);
      },
    };
  }, [id]);
  return <UserContext value={value}>{children}</UserContext>;
}

export function useUser(): UserState {
  const value = useContext(UserContext);
  if (!value) throw new Error("UserProvider missing");
  return value;
}

/* ---------- theme ---------- */

type Theme = "dark" | "light";
interface ThemeState {
  theme: Theme;
  toggle: () => void;
}

const ThemeContext = createContext<ThemeState | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => (stored("helix.theme") === "light" ? "light" : "dark"));
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    store("helix.theme", theme);
  }, [theme]);
  const toggle = useCallback(() => {
    setTheme((t) => (t === "dark" ? "light" : "dark"));
  }, []);
  const value = useMemo(() => ({ theme, toggle }), [theme, toggle]);
  return <ThemeContext value={value}>{children}</ThemeContext>;
}

export function useTheme(): ThemeState {
  const value = useContext(ThemeContext);
  if (!value) throw new Error("ThemeProvider missing");
  return value;
}

/* ---------- toasts ---------- */

export type Tone = "good" | "warn" | "bad";
interface ToastAction {
  label: string;
  onClick: () => void;
}
interface ToastItem {
  id: number;
  message: string;
  tone: Tone;
  action?: ToastAction;
}
type Push = (message: string, tone?: Tone, action?: ToastAction) => void;

const ToastContext = createContext<Push | null>(null);
let nextToast = 1;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const dismiss = useCallback((id: number) => {
    setItems((all) => all.filter((t) => t.id !== id));
  }, []);
  const push = useCallback<Push>(
    (message, tone = "good", action) => {
      const id = nextToast++;
      setItems((all) => [...all, { id, message, tone, action }]);
      setTimeout(() => {
        dismiss(id);
      }, 6000);
    },
    [dismiss],
  );
  return (
    <ToastContext value={push}>
      {children}
      <div className="toast-region" role="status" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast ${t.tone}`}>
            <span>{t.message}</span>
            {t.action ? (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => {
                  t.action?.onClick();
                  dismiss(t.id);
                }}
              >
                {t.action.label}
              </button>
            ) : null}
          </div>
        ))}
      </div>
    </ToastContext>
  );
}

export function useToast(): Push {
  const value = useContext(ToastContext);
  if (!value) throw new Error("ToastProvider missing");
  return value;
}

/* ---------- page (hash route: the static build needs no server fallback) ---------- */

export const PAGES = ["overview", "queue", "approvals", "schedule", "upload"] as const;
export type Page = (typeof PAGES)[number];

function pageFromHash(): Page {
  const name = window.location.hash.replace(/^#\/?/, "");
  return PAGES.find((p) => p === name) ?? "overview";
}

export function usePage(): [Page, (page: Page) => void] {
  const [page, setPage] = useState<Page>(pageFromHash);
  useEffect(() => {
    const onHash = () => {
      setPage(pageFromHash());
    };
    window.addEventListener("hashchange", onHash);
    return () => {
      window.removeEventListener("hashchange", onHash);
    };
  }, []);
  const go = useCallback((next: Page) => {
    window.location.hash = `/${next}`;
  }, []);
  return [page, go];
}

/* ---------- queue filters and selection survive a page change ---------- */

export type TypeFilter = "all" | "xml" | "danfe" | "boleto";
export interface QueueUi {
  type: TypeFilter;
  code: string;
  search: string;
  selectedId: string | null;
  showAll: boolean;
}
interface QueueUiState {
  ui: QueueUi;
  patch: (change: Partial<QueueUi>) => void;
}

const QueueUiContext = createContext<QueueUiState | null>(null);

export function QueueUiProvider({ children }: { children: ReactNode }) {
  const [ui, setUi] = useState<QueueUi>({
    type: "all",
    code: "all",
    search: "",
    selectedId: null,
    showAll: false,
  });
  const patch = useCallback((change: Partial<QueueUi>) => {
    setUi((current) => ({ ...current, ...change }));
  }, []);
  const value = useMemo(() => ({ ui, patch }), [ui, patch]);
  return <QueueUiContext value={value}>{children}</QueueUiContext>;
}

export function useQueueUi(): QueueUiState {
  const value = useContext(QueueUiContext);
  if (!value) throw new Error("QueueUiProvider missing");
  return value;
}
