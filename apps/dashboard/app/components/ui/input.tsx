import type { ComponentProps } from "react";
import { cn } from "~/lib/utils";

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      data-slot="input"
      className={cn(
        "min-h-11 w-full min-w-0 rounded-lg border border-input bg-background px-3 py-2 file:mr-3 file:rounded-md file:bg-secondary file:px-3 file:py-1 file:font-medium aria-invalid:border-destructive",
        className,
      )}
      {...props}
    />
  );
}
