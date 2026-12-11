import { useEffect, useState } from "react";
import { Sidebar } from "./components/Sidebar";
import { ShortcutsModal } from "./components/ShortcutsModal";
import { ApprovalsPage } from "./pages/Approvals";
import { OverviewPage } from "./pages/Overview";
import { QueuePage } from "./pages/Queue";
import { SchedulePage } from "./pages/Schedule";
import { UploadPage } from "./pages/Upload";
import { PAGES, useTheme, usePage, type Page } from "./state";

function isTyping(target: EventTarget | null): boolean {
  const tag = target instanceof HTMLElement ? target.tagName.toLowerCase() : "";
  return tag === "input" || tag === "textarea" || tag === "select";
}

export function App() {
  const [page, go] = usePage();
  const { toggle } = useTheme();
  const [shortcuts, setShortcuts] = useState(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (isTyping(event.target) || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = PAGES[Number(event.key) - 1];
      if (target) {
        go(target);
      } else if (event.key === "t" || event.key === "T") {
        toggle();
      } else if (event.key === "?") {
        setShortcuts((open) => !open);
      } else if (event.key === "/") {
        const search = document.getElementById("search-input");
        if (search) {
          event.preventDefault();
          search.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
    };
  }, [go, toggle]);

  const screens: Record<Page, React.ReactNode> = {
    overview: <OverviewPage go={go} />,
    queue: <QueuePage go={go} />,
    approvals: <ApprovalsPage />,
    schedule: <SchedulePage />,
    upload: <UploadPage go={go} />,
  };

  return (
    <div className="shell">
      <Sidebar
        page={page}
        go={go}
        openShortcuts={() => {
          setShortcuts(true);
        }}
      />
      <main className="main">{screens[page]}</main>
      {shortcuts ? (
        <ShortcutsModal
          onClose={() => {
            setShortcuts(false);
          }}
        />
      ) : null}
    </div>
  );
}
