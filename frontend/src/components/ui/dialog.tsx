import * as DialogPrimitive from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "./cn";

export function Dialog({ open, onOpenChange, title, description, children, footer, width = 480 }: {
  open: boolean; onOpenChange: (v: boolean) => void; title: string; description?: ReactNode; children?: ReactNode;
  footer?: ReactNode; width?: number;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-[rgba(17,24,39,.32)]" />
        <DialogPrimitive.Content style={{ width }}
          className="fixed left-1/2 top-1/2 z-50 max-h-[85vh] max-w-[92vw] -translate-x-1/2 -translate-y-1/2 overflow-auto rounded-lg border border-border bg-surface p-6 shadow-overlay">
          <DialogPrimitive.Title className="text-section font-semibold">{title}</DialogPrimitive.Title>
          {description ? (
            <DialogPrimitive.Description className="mt-1 text-ui text-text-2">{description}</DialogPrimitive.Description>
          ) : (
            <DialogPrimitive.Description className="sr-only">{title}</DialogPrimitive.Description>
          )}
          {children ? <div className="mt-4">{children}</div> : null}
          {footer ? <div className="mt-6 flex justify-end gap-2">{footer}</div> : null}
          <DialogPrimitive.Close aria-label="Close" className="absolute right-4 top-4 rounded-sm text-text-3 hover:text-text">
            <X className="size-4" aria-hidden />
          </DialogPrimitive.Close>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}

/** Right-hand drawer (shadcn "Sheet"). */
export function Sheet({ open, onOpenChange, title, description, children, width = 480 }: {
  open: boolean; onOpenChange: (v: boolean) => void; title: ReactNode; description?: ReactNode; children: ReactNode;
  width?: number;
}) {
  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-40 bg-[rgba(17,24,39,.2)]" />
        <DialogPrimitive.Content style={{ width }}
          className={cn("fixed inset-y-0 right-0 z-50 flex max-w-full flex-col overflow-auto rounded-l-lg border-l border-border bg-surface shadow-overlay")}>
          <div className="flex items-start justify-between border-b border-border p-4">
            <div>
              <DialogPrimitive.Title className="text-section font-semibold">{title}</DialogPrimitive.Title>
              <DialogPrimitive.Description className={description ? "mt-1 text-meta text-text-2" : "sr-only"}>
                {description ?? "Details"}
              </DialogPrimitive.Description>
            </div>
            <DialogPrimitive.Close aria-label="Close" className="rounded-sm text-text-3 hover:text-text">
              <X className="size-4" aria-hidden />
            </DialogPrimitive.Close>
          </div>
          <div className="flex-1 p-4">{children}</div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
