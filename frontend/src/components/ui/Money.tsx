import { formatInr } from "../../utils/format";

export interface MoneyProps {
  amount: number;
  className?: string;
}

export function Money({ amount, className }: MoneyProps) {
  const classes = ["tabular-nums", className].filter(Boolean).join(" ");
  return <span className={classes}>{formatInr(amount)}</span>;
}
