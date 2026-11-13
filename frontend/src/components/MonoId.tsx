import { Check, Copy } from "lucide-react";
import { useState } from "react";
import { truncateMiddle } from "@/design/format";
import { cn } from "./ui/cn";

/** Doc / chunk / request IDs. `full` disables truncation (canaries and reason codes are never truncated). */
export function MonoId({ value, copy = false, muted = false, full = false, className }: {
  value: string; copy?: boolean; muted?: boolean; full?: boolean; className?: string;
}) {
  const [copied, setCopied] = useState(false);
  const shown = full ? value : truncateMiddle(value);
  return (
    <span className={cn("group inline-flex items-center gap-1 font-mono text-mono font-medium", muted ? "text-text-3" : "text-text", className)}
      title={shown !== value ? value : undefined}>
      {shown}
      {copy ? (
        <button type="button" aria-label={`Copy ${value}`}
          className="opacity-0 transition-opacity duration-150 focus:opacity-100 group-hover:opacity-100"
          onClick={(e) => {
            e.stopPropagation();
            void navigator.clipboard?.writeText(value).then(() => {
              setCopied(true);
              window.setTimeout(() => setCopied(false), 1200);
            });
          }}>
          {copied ? <Check className="size-3.5 text-ok" aria-hidden /> : <Copy className="size-3.5 text-text-3" aria-hidden />}
        </button>
      ) : null}
    </span>
  );
}
