import type { ReactNode } from "react";
import { Button } from "./ui/button";
import { Dialog } from "./ui/dialog";

export function ConfirmDialog({ open, onOpenChange, title, body, danger = false, confirmLabel = "Confirm", onConfirm, busy }: {
  open: boolean; onOpenChange: (v: boolean) => void; title: string; body: ReactNode; danger?: boolean;
  confirmLabel?: string; onConfirm: () => void; busy?: boolean;
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange} title={title} description={body} width={440}
      footer={<>
        <Button onClick={() => onOpenChange(false)}>Cancel</Button>
        <Button variant={danger ? "danger" : "primary"} disabled={busy} onClick={onConfirm}>{confirmLabel}</Button>
      </>} />
  );
}
