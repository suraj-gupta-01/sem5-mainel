import * as Menu from "@radix-ui/react-dropdown-menu";
import {
  BarChart3, ChevronsUpDown, FlaskConical, LogOut, MessageSquareText, Presentation, ScrollText, Settings2,
  ShieldCheck, SlidersHorizontal, Users, X, type LucideIcon,
} from "lucide-react";
import { Link, NavLink, useNavigate } from "react-router-dom";
import { useDevMode, useQuarantine } from "@/api/queries";
import { isAdminRole, isPlatform, useAuth } from "@/auth/useAuth";
import { TenantChip } from "@/components/TenantChip";
import { cn } from "@/components/ui/cn";
import { Mark } from "./Mark";
import { usePresenter } from "./PresenterMode";

interface Item { to: string; label: string; icon: LucideIcon; count?: number }

function NavItem({ item }: { item: Item }) {
  const Icon = item.icon;
  return (
    <NavLink to={item.to} title={item.label}
      className={({ isActive }) => cn(
        "flex h-9 items-center gap-2.5 rounded-full px-3 text-ui transition-colors duration-150",
        isActive ? "bg-surface text-text" : "text-text-2 hover:bg-active hover:text-text",
      )}>
      <Icon aria-hidden className="size-4 shrink-0" strokeWidth={1.5} />
      <span className="nav-label">{item.label}</span>
      {item.count ? <span className="nav-label ml-auto text-meta tabular text-danger">{item.count}</span> : null}
    </NavLink>
  );
}

const itemCls = "flex cursor-pointer select-none items-center gap-2 rounded-sm px-2 py-1.5 text-ui outline-none data-[highlighted]:bg-surface-2";

function Scope() {
  const { subject, signOut } = useAuth();
  const { presenter, toggle } = usePresenter();
  const navigate = useNavigate();
  if (!subject) return null;
  return (
    <Menu.Root>
      <Menu.Trigger className="flex w-full items-center gap-2 rounded-sm px-2 py-1.5 text-left hover:bg-active/60"
        aria-label={`Signed in as ${subject.user_id}. Switch user or sign out`}>
        <TenantChip tenant={subject.tenant_id} label={false} />
        <span className="nav-label min-w-0 flex-1">
          <span className="block truncate text-ui">{subject.tenant_id === "PLATFORM" ? "Platform" : `Tenant ${subject.tenant_id}`}</span>
          <span className="block truncate text-meta text-text-2">{subject.user_id} · {subject.role === "platform_admin" ? "admin" : subject.role}</span>
        </span>
        <ChevronsUpDown aria-hidden className="nav-label size-4 text-text-3" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="start" sideOffset={6} className="z-50 min-w-56 rounded-xl bg-surface p-1 shadow-overlay">
          <div className="px-2 py-1.5 text-meta text-text-2">
            {subject.role}{subject.department ? ` · ${subject.department}` : ""}
          </div>
          <Menu.Separator className="my-1 h-px bg-border" />
          <Menu.Item className={itemCls} onSelect={() => navigate("/signin")}><Users aria-hidden className="size-4" />Switch user</Menu.Item>
          <Menu.Item className={itemCls} onSelect={toggle}>
            <Presentation aria-hidden className="size-4" />{presenter ? "Exit presenter mode" : "Presenter mode"}
            <span className="ml-auto text-meta text-text-3">Shift P</span>
          </Menu.Item>
          <Menu.Separator className="my-1 h-px bg-border" />
          <Menu.Item className={itemCls} onSelect={() => { signOut(); navigate("/signin"); }}>
            <LogOut aria-hidden className="size-4" />Sign out
          </Menu.Item>
        </Menu.Content>
      </Menu.Portal>
    </Menu.Root>
  );
}

export function SideNav({ onClose }: { onClose?: () => void }) {
  const { subject } = useAuth();
  const devMode = useDevMode();
  const { presenter } = usePresenter();
  const platform = isPlatform(subject?.role);
  const quarantine = useQuarantine(platform);
  const work: Item[] = [{ to: "/ask", label: "Ask and trace", icon: MessageSquareText }];
  if (platform) work.push({ to: "/integrity", label: "Integrity", icon: ShieldCheck, count: quarantine.data?.length });
  if (isAdminRole(subject?.role)) work.push({ to: "/policies", label: "Policies", icon: SlidersHorizontal });
  const evidence: Item[] = [{ to: "/evaluation", label: "Evaluation", icon: BarChart3 }];
  if (devMode === "on") {
    evidence.push({ to: "/lab", label: "Attack lab", icon: FlaskConical });
    if (!presenter) evidence.push({ to: "/audit", label: "Audit log", icon: ScrollText }, { to: "/system", label: "System", icon: Settings2 });
  }
  return (
    <nav aria-label="Main" className="side-nav flex h-full flex-col gap-1 px-3 pb-3">
      <div className="flex h-12 items-center gap-2 px-2.5">
        <Link to="/" className="flex items-center gap-2" title="Back to the overview">
          <Mark />
          <span className="nav-label display text-[1.25rem]">AuthZ Integrity</span>
        </Link>
        {onClose ? (
          <button type="button" onClick={onClose} aria-label="Close menu" className="menu-button ml-auto hidden size-9 items-center justify-center rounded-sm">
            <X aria-hidden className="size-5" />
          </button>
        ) : null}
      </div>
      <Scope />
      <div className="nav-group mt-5 px-2.5 pb-1 text-meta text-text-2">Workflow</div>
      {work.map((i) => <NavItem key={i.to} item={i} />)}
      <div className="nav-group mt-5 px-2.5 pb-1 text-meta text-text-2">Evidence</div>
      {evidence.map((i) => <NavItem key={i.to} item={i} />)}
    </nav>
  );
}
