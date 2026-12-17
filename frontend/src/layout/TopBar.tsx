import { Menu } from "lucide-react";
import { useDevState, useHealth } from "@/api/queries";
import { EpochPill } from "@/components/EpochPill";
import { HealthDot } from "@/components/HealthDot";
import { Mark } from "./Mark";

/** 48px, on the frame's ground, no rule. It holds the live facts every screen depends on. */
export function TopBar({ onMenu }: { onMenu: () => void }) {
  const health = useHealth();
  const dev = useDevState();
  const epoch = health.data?.status === "ok" ? health.data.epoch : dev.data?.epoch;
  const counts = dev.data?.counts;
  return (
    <header className="flex h-12 items-center gap-5 pl-3 pr-4 min-[900px]:pl-0">
      <button type="button" onClick={onMenu} aria-label="Open menu"
        className="menu-button hidden size-9 items-center justify-center rounded-sm hover:bg-active">
        <Menu aria-hidden className="size-5" />
      </button>
      <span className="flex items-center gap-2 min-[900px]:hidden"><Mark /><span className="text-ui font-semibold">AuthZ Integrity</span></span>
      <HealthDot />
      <span className="max-[899px]:hidden"><EpochPill epoch={epoch} /></span>
      {counts ? (
        <span className="text-meta text-text-2 tabular max-[1099px]:hidden">
          <span className="text-text">{counts.documents}</span> documents · <span className="text-text">{counts.chunks}</span> chunks in the index
        </span>
      ) : null}
      {dev.data ? <span className="ml-auto text-meta text-text-2 max-[899px]:hidden">Demo backend · resets on restart</span> : null}
    </header>
  );
}
