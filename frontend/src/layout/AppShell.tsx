import { MonitorX } from "lucide-react";
import { Outlet } from "react-router-dom";
import { FaultBanner } from "./FaultBanner";
import { SideNav } from "./SideNav";
import { TopBar } from "./TopBar";

export function AppShell() {
  return (
    <div className="flex h-screen flex-col">
      <div className="small-screen-notice hidden items-center gap-2 border-b border-border bg-warn-soft px-6 py-2 text-meta">
        <MonitorX aria-hidden className="size-4 text-warn" />
        This console targets screens 1024px and wider.
      </div>
      <TopBar />
      <FaultBanner />
      <div className="flex min-h-0 flex-1">
        <SideNav />
        <main className="min-w-0 flex-1 overflow-auto">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function PageHeader({ title, description, action }: { title: string; description: string; action?: React.ReactNode }) {
  return (
    <div className="mb-6 flex items-start justify-between gap-4 border-b border-border pb-4">
      <div>
        <h1 className="text-page font-semibold">{title}</h1>
        <p className="mt-1 text-ui text-text-2">{description}</p>
      </div>
      {action ? <div className="flex shrink-0 items-center gap-2">{action}</div> : null}
    </div>
  );
}

/** Page content container: max-width 1440, 24px gutter. */
export function Page({ children, wide = false }: { children: React.ReactNode; wide?: boolean }) {
  return <div className={wide ? "p-6" : "mx-auto max-w-[1440px] p-6"}>{children}</div>;
}
