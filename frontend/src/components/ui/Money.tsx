const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});

const inrPaiseFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  minimumFractionDigits: 2,
  maximumFractionDigits: 2,
});

export interface MoneyProps {
  amount?: number;
  paise?: number;
  className?: string;
}

export function Money({ amount, paise, className }: MoneyProps) {
  const classes = ["tabular-nums", className].filter(Boolean).join(" ");
  if (paise !== undefined) {
    return <span className={classes}>{inrPaiseFormatter.format(paise / 100)}</span>;
  }
  return <span className={classes}>{inrFormatter.format(amount ?? 0)}</span>;
}
