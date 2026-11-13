import * as SwitchPrimitive from "@radix-ui/react-switch";

export function Switch({ id, checked, onChange, disabled }: {
  id: string; checked: boolean; onChange: (v: boolean) => void; disabled?: boolean;
}) {
  return (
    <SwitchPrimitive.Root id={id} checked={checked} onCheckedChange={onChange} disabled={disabled}
      className="relative inline-flex h-5 w-9 shrink-0 items-center rounded-full border border-border-strong bg-surface-2 transition-colors duration-150 data-[state=checked]:border-primary data-[state=checked]:bg-primary disabled:opacity-50">
      <SwitchPrimitive.Thumb className="block size-4 translate-x-0.5 rounded-full bg-surface transition-transform duration-150 data-[state=checked]:translate-x-4" />
    </SwitchPrimitive.Root>
  );
}
