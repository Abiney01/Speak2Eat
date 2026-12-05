const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

export interface MoneyProps {
  amount: number;
  className?: string;
}

export function Money({ amount, className }: MoneyProps) {
  const classes = ["tabular-nums", className].filter(Boolean).join(" ");
  return <span className={classes}>{inrFormatter.format(amount)}</span>;
}
