import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "./cn";

const buttonVariants = cva(
  "inline-flex items-center justify-center gap-2 whitespace-nowrap rounded-sm border text-ui font-medium transition-colors duration-150 ease-out disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        primary: "border-primary bg-primary text-white hover:bg-primary-hover hover:border-primary-hover",
        secondary: "border-border-strong bg-surface text-text hover:bg-surface-2",
        ghost: "border-transparent bg-transparent text-text-2 hover:bg-surface-2 hover:text-text",
        danger: "border-danger bg-danger text-white hover:opacity-90",
        "danger-outline": "border-danger bg-surface text-danger hover:bg-danger-soft",
      },
      size: { sm: "h-8 px-3 text-meta", md: "h-9 px-4", icon: "h-8 w-8 p-0" },
    },
    defaultVariants: { variant: "secondary", size: "md" },
  },
);

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, type = "button", ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return <Comp ref={ref} type={type} className={cn(buttonVariants({ variant, size }), className)} {...props} />;
  },
);
Button.displayName = "Button";
