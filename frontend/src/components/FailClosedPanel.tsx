import { RotateCw, ShieldAlert } from "lucide-react";
import { Button } from "./ui/button";

export function FailClosedPanel({ onRetry, code = "AUTHZ_UNAVAILABLE" }: { onRetry?: () => void; code?: string }) {
  return (
    <div role="alert" data-testid="fail-closed"
      className="flex w-full items-start gap-4 rounded-lg border p-4"
      style={{ background: "var(--danger-soft)", borderColor: "var(--danger)" }}>
      <ShieldAlert aria-hidden className="mt-0.5 size-5 text-danger" />
      <div className="flex-1">
        <p className="text-section font-semibold text-danger">Authorization unavailable. Nothing was released.</p>
        <p className="mt-1 text-ui text-text-2">The policy registry could not be reached, so the request failed closed.</p>
        <p className="mt-2 font-mono text-mono text-text-2">{code}</p>
      </div>
      {onRetry ? <Button onClick={onRetry}><RotateCw aria-hidden />Retry</Button> : null}
    </div>
  );
}
