import { useState } from "react";
import { Outlet, useLocation } from "react-router-dom";
import { useEffect } from "react";
import { FaultBanner } from "./FaultBanner";
import { SideNav } from "./SideNav";
import { TopBar } from "./TopBar";

/** Tinted frame (sidebar + 48px top bar, no rule between them) around one white sheet. */
export function AppShell() {
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  useEffect(() => setMenu(false), [loc.pathname]);
  return (
    <div className="app-frame bg-bg">
      <aside className="app-side" data-open={menu}>
        <SideNav onClose={() => setMenu(false)} />
      </aside>
      <div className="app-top"><TopBar onMenu={() => setMenu(true)} /></div>
      <main className="app-sheet">
        <FaultBanner />
        <Outlet />
      </main>
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
      <div className="min-w-0">
        <h1 className="text-page font-semibold tracking-[-0.01em]">{title}</h1>
        <p className="mt-1 max-w-3xl text-ui text-text-2">{description}</p>
      </div>
      {action ? <div className="flex shrink-0 flex-wrap items-center gap-2">{action}</div> : null}
    </div>
  );
}

/** Content inside the sheet: 24px padding, one gutter. */
export function Page({ children }: { children: React.ReactNode; wide?: boolean }) {
  return <div className="mx-auto max-w-[1400px] p-6 max-[899px]:p-4">{children}</div>;
}
