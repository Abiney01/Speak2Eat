import type { ReactNode } from "react";
import { Money } from "./Money";

export interface PriceRowProps {
  label: ReactNode;
  amount: number;
  emphasis?: boolean;
  className?: string;
}

export function PriceRow({
  label,
  amount,
  emphasis = false,
  className,
}: PriceRowProps) {
  const classes = [
    "flex items-baseline justify-between gap-4",
    emphasis ? "text-base font-semibold text-ink" : "text-sm text-ink-soft",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      <span>{label}</span>
      <Money amount={amount} className={emphasis ? "text-ink" : "text-ink"} />
    </div>
  );
}
