import * as AccordionPrimitive from "@radix-ui/react-accordion";
import { ChevronDown } from "lucide-react";
import type { ReactNode } from "react";

export function Accordion({ items }: { items: { value: string; title: ReactNode; content: ReactNode }[] }) {
  return (
    <AccordionPrimitive.Root type="multiple" className="flex flex-col gap-2">
      {items.map((it) => (
        <AccordionPrimitive.Item key={it.value} value={it.value} className="rounded-lg border border-border bg-surface">
          <AccordionPrimitive.Header>
            <AccordionPrimitive.Trigger className="group flex w-full items-center justify-between px-3 py-2 text-ui font-medium">
              {it.title}
              <ChevronDown aria-hidden className="size-4 text-text-3 transition-transform duration-150 group-data-[state=open]:rotate-180" />
            </AccordionPrimitive.Trigger>
          </AccordionPrimitive.Header>
          <AccordionPrimitive.Content className="border-t border-border p-3">{it.content}</AccordionPrimitive.Content>
        </AccordionPrimitive.Item>
      ))}
    </AccordionPrimitive.Root>
  );
}
