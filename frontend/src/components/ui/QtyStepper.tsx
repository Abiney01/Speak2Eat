export interface QtyStepperProps {
  qty: number;
  itemName?: string;
  onChangeQty?: (nextQty: number) => void;
  min?: number;
  max?: number;
  className?: string;
}

export function QtyStepper({
  qty,
  itemName,
  onChangeQty,
  min = 0,
  max = 10,
  className,
}: QtyStepperProps) {
  const isReadOnly = !onChangeQty;
  const minusDisabled = isReadOnly || qty <= min;
  const plusDisabled = isReadOnly || qty >= max;

  const decreaseLabel = itemName
    ? `Decrease ${itemName} quantity`
    : "Decrease quantity";
  const increaseLabel = itemName
    ? `Increase ${itemName} quantity`
    : "Increase quantity";

  const classes = [
    "inline-flex items-center gap-1 rounded-pill border border-line bg-surface p-0.5",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  const btnClasses = [
    "relative inline-flex items-center justify-center h-9 w-9 rounded-pill text-ink",
    "before:absolute before:left-1/2 before:top-1/2 before:h-11 before:w-11 before:-translate-1/2 before:content-['']",
    "transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "hover:bg-tint disabled:opacity-45 disabled:cursor-not-allowed cursor-pointer",
  ].join(" ");

  return (
    <div className={classes}>
      <button
        type="button"
        aria-label={decreaseLabel}
        disabled={minusDisabled}
        onClick={() => onChangeQty?.(qty - 1)}
        className={btnClasses}
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5">
          <path
            d="M3.5 8h9"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
          />
        </svg>
      </button>
      <span className="min-w-6 text-center text-sm font-medium text-ink tabular-nums">
        {qty}
      </span>
      <button
        type="button"
        aria-label={increaseLabel}
        disabled={plusDisabled}
        onClick={() => onChangeQty?.(qty + 1)}
        className={btnClasses}
      >
        <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5">
          <path
            d="M8 3.5v9M3.5 8h9"
            stroke="currentColor"
            strokeWidth="1.75"
            strokeLinecap="round"
          />
        </svg>
      </button>
    </div>
  );
}
