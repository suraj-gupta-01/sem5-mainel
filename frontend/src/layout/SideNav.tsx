import { FlaskConical, MessageSquareText, ScrollText, Settings2, ShieldCheck, SlidersHorizontal, type LucideIcon } from "lucide-react";
import { NavLink } from "react-router-dom";
import { useDevMode } from "@/api/queries";
import { isAdminRole, isPlatform, useAuth } from "@/auth/useAuth";
import { cn } from "@/components/ui/cn";
import { usePresenter } from "./PresenterMode";

interface Item { to: string; label: string; icon: LucideIcon }

function NavItem({ item }: { item: Item }) {
  const Icon = item.icon;
  return (
    <NavLink to={item.to} title={item.label}
      className={({ isActive }) => cn(
        "flex h-9 items-center gap-3 rounded-sm px-3 text-ui font-medium transition-colors duration-150",
        isActive ? "bg-primary-soft text-primary" : "text-text-2 hover:bg-surface-2 hover:text-text",
      )}>
      <Icon aria-hidden className="size-5 shrink-0" strokeWidth={1.75} />
      <span className="nav-label">{item.label}</span>
    </NavLink>
  );
}

export function SideNav() {
  const { subject } = useAuth();
  const devMode = useDevMode();
  const { presenter } = usePresenter();
  const main: Item[] = [{ to: "/ask", label: "Ask", icon: MessageSquareText }];
  if (isAdminRole(subject?.role)) main.push({ to: "/policies", label: "Policies", icon: SlidersHorizontal });
  if (isPlatform(subject?.role)) main.push({ to: "/integrity", label: "Integrity", icon: ShieldCheck });
  const research: Item[] = devMode === "on" ? [
    { to: "/lab", label: "Attack Lab", icon: FlaskConical },
    ...(presenter ? [] : [
      { to: "/audit", label: "Audit", icon: ScrollText },
      { to: "/system", label: "System", icon: Settings2 },
    ]),
  ] : [];
  return (
    <nav aria-label="Main" className="side-nav flex w-[232px] shrink-0 flex-col gap-1 border-r border-border bg-surface p-3">
      {main.map((i) => <NavItem key={i.to} item={i} />)}
      {research.length > 0 ? (
        <>
          <div className="nav-label mt-4 px-3 pb-1 text-meta font-medium uppercase tracking-wide text-text-3">Research</div>
          <div aria-hidden className="nav-divider mx-3 my-2 hidden h-px bg-border" />
          {research.map((i) => <NavItem key={i.to} item={i} />)}
        </>
      ) : null}
    </nav>
  );
}
