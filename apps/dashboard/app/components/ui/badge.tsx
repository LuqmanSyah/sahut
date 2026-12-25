import { cva, type VariantProps } from "class-variance-authority";
import type { ComponentProps } from "react";
import { cn } from "~/lib/utils";

const badgeVariants = cva(
  "inline-flex w-fit shrink-0 items-center rounded-full px-2.5 py-0.5 text-sm font-medium whitespace-nowrap",
  {
    variants: {
      variant: {
        urgent: "bg-sunset text-night",
        calm: "bg-sage-soft text-sage",
        quiet: "bg-secondary text-secondary-foreground",
        bad: "bg-destructive text-white",
      },
    },
    defaultVariants: { variant: "quiet" },
  },
);

export type BadgeVariant = NonNullable<
  VariantProps<typeof badgeVariants>["variant"]
>;

export function Badge({
  className,
  variant,
  ...props
}: ComponentProps<"span"> & VariantProps<typeof badgeVariants>) {
  return (
    <span
      data-slot="badge"
      className={cn(badgeVariants({ variant }), className)}
      {...props}
    />
  );
}
