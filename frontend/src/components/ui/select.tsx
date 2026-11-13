import * as SelectPrimitive from "@radix-ui/react-select";
import { Check, ChevronDown } from "lucide-react";
import { cn } from "./cn";

export interface Option<T extends string> { value: T; label: React.ReactNode }

export function Select<T extends string>({ value, onChange, options, id, className, ariaLabel, placeholder, mono }: {
  value: T | undefined; onChange: (v: T) => void; options: readonly Option<T>[]; id?: string; className?: string;
  ariaLabel?: string; placeholder?: string; mono?: boolean;
}) {
  return (
    <SelectPrimitive.Root value={value} onValueChange={(v) => onChange(v as T)}>
      <SelectPrimitive.Trigger id={id} aria-label={ariaLabel}
        className={cn("inline-flex h-9 min-w-24 items-center justify-between gap-2 rounded-sm border border-border-strong bg-surface px-3 text-ui text-text", mono && "font-mono text-mono", className)}>
        <SelectPrimitive.Value placeholder={placeholder} />
        <SelectPrimitive.Icon><ChevronDown className="size-4 text-text-3" aria-hidden /></SelectPrimitive.Icon>
      </SelectPrimitive.Trigger>
      <SelectPrimitive.Portal>
        <SelectPrimitive.Content position="popper" sideOffset={4}
          className="z-50 max-h-80 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-sm border border-border bg-surface shadow-overlay">
          <SelectPrimitive.Viewport className="p-1">
            {options.map((o) => (
              <SelectPrimitive.Item key={o.value} value={o.value}
                className={cn("relative flex cursor-pointer select-none items-center rounded-sm py-1.5 pl-7 pr-3 text-ui outline-none data-[highlighted]:bg-surface-2", mono && "font-mono text-mono")}>
                <SelectPrimitive.ItemIndicator className="absolute left-2"><Check className="size-4" aria-hidden /></SelectPrimitive.ItemIndicator>
                <SelectPrimitive.ItemText>{o.label}</SelectPrimitive.ItemText>
              </SelectPrimitive.Item>
            ))}
          </SelectPrimitive.Viewport>
        </SelectPrimitive.Content>
      </SelectPrimitive.Portal>
    </SelectPrimitive.Root>
  );
}
