import * as Menu from "@radix-ui/react-dropdown-menu";
import { ChevronDown, Diamond, LogOut, Presentation, Users } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { useDevState, useHealth } from "@/api/queries";
import { useAuth } from "@/auth/useAuth";
import { EpochPill } from "@/components/EpochPill";
import { HealthDot } from "@/components/HealthDot";
import { TenantChip } from "@/components/TenantChip";
import { usePresenter } from "./PresenterMode";

const itemCls = "flex cursor-pointer select-none items-center gap-2 rounded-sm px-2 py-1.5 text-ui outline-none data-[highlighted]:bg-surface-2";

function IdentityMenu() {
  const { subject, signOut } = useAuth();
  const { presenter, toggle } = usePresenter();
  const navigate = useNavigate();
  if (!subject) return null;
  return (
    <Menu.Root>
      <Menu.Trigger className="inline-flex h-9 items-center gap-2 rounded-sm border border-border bg-surface px-2 hover:bg-surface-2">
        <TenantChip tenant={subject.tenant_id} />
        <span className="text-text-3">·</span>
        <span className="font-mono text-mono">{subject.user_id}</span>
        <ChevronDown aria-hidden className="size-4 text-text-3" />
      </Menu.Trigger>
      <Menu.Portal>
        <Menu.Content align="end" sideOffset={6} className="z-50 min-w-56 rounded-lg border border-border bg-surface p-1 shadow-overlay">
          <div className="px-2 py-1.5 text-meta text-text-2">
            Role <span className="font-mono text-text">{subject.role}</span>
            {subject.department ? <> · <span className="font-mono text-text">{subject.department}</span></> : null}
          </div>
          <Menu.Separator className="my-1 h-px bg-border" />
          <Menu.Item className={itemCls} onSelect={() => navigate("/signin")}><Users aria-hidden className="size-4" />Switch user</Menu.Item>
          <Menu.Item className={itemCls} onSelect={toggle}>
            <Presentation aria-hidden className="size-4" />{presenter ? "Exit presenter mode" : "Presenter mode"}
            <span className="ml-auto font-mono text-meta text-text-3">Shift+P</span>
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

export function TopBar() {
  const health = useHealth();
  const dev = useDevState();
  const epoch = health.data?.status === "ok" ? health.data.epoch : dev.data?.epoch;
  return (
    <header className="flex h-14 shrink-0 items-center gap-4 border-b border-border bg-surface px-6">
      <div className="flex items-center gap-2 text-section font-semibold">
        <Diamond aria-hidden className="size-5 text-primary" strokeWidth={1.75} />
        AuthZ Integrity Console
      </div>
      <div className="ml-auto flex items-center gap-4">
        <EpochPill epoch={epoch} />
        <HealthDot />
        <IdentityMenu />
      </div>
    </header>
  );
}
