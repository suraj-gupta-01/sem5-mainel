import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

interface PresenterState { presenter: boolean; toggle: () => void }
const PresenterContext = createContext<PresenterState>({ presenter: false, toggle: () => undefined });
const KEY = "authz.presenter";

function isTypingTarget(t: EventTarget | null): boolean {
  if (!(t instanceof HTMLElement)) return false;
  return t.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName);
}

/** DESIGN.md §9: Shift+P toggles; root font 14→17px; persisted in sessionStorage. */
export function PresenterProvider({ children }: { children: ReactNode }) {
  const [presenter, setPresenter] = useState(() => sessionStorage.getItem(KEY) === "1");
  const toggle = useCallback(() => setPresenter((p) => !p), []);

  useEffect(() => {
    sessionStorage.setItem(KEY, presenter ? "1" : "0");
    document.documentElement.dataset.presenter = presenter ? "true" : "false";
  }, [presenter]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey && e.key.toLowerCase() === "p" && !isTypingTarget(e.target)) {
        e.preventDefault();
        toggle();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [toggle]);

  const value = useMemo(() => ({ presenter, toggle }), [presenter, toggle]);
  return <PresenterContext.Provider value={value}>{children}</PresenterContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function usePresenter(): PresenterState {
  return useContext(PresenterContext);
}
