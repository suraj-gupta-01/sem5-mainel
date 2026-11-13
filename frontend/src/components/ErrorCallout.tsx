import { CircleAlert, RotateCw } from "lucide-react";
import { isApiError } from "@/api/client";
import { errorText } from "@/design/errors";
import { FailClosedPanel } from "./FailClosedPanel";
import { Button } from "./ui/button";

export function ErrorCallout({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const t = errorText(error);
  return (
    <div role="alert" className="flex items-start gap-3 rounded-lg border p-4"
      style={{ background: "var(--warn-soft)", borderColor: "var(--warn)" }}>
      <CircleAlert aria-hidden className="mt-0.5 size-4 text-warn" />
      <div className="flex-1">
        <p className="text-ui font-medium">{t.title}</p>
        {t.detail ? <p className="mt-0.5 text-meta text-text-2">{t.detail}</p> : null}
        <p className="mt-1 font-mono text-mono text-text-3">{t.code}</p>
      </div>
      {onRetry ? <Button size="sm" onClick={onRetry}><RotateCw aria-hidden />Retry</Button> : null}
    </div>
  );
}

/** Error state for data views: 503 → FailClosedPanel, else ErrorCallout (DESIGN.md §6). */
export function DataError({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  if (isApiError(error) && error.code === "AUTHZ_UNAVAILABLE") return <FailClosedPanel onRetry={onRetry} />;
  return <ErrorCallout error={error} onRetry={onRetry} />;
}
