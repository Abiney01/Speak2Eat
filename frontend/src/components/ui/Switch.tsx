import { useId } from "react";

export interface SwitchProps {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  label?: string;
  "aria-label"?: string;
  disabled?: boolean;
  className?: string;
}

export function Switch({
  checked,
  onCheckedChange,
  label,
  "aria-label": ariaLabel,
  disabled = false,
  className,
}: SwitchProps) {
  const labelId = useId();

  const classes = [
    "inline-flex items-center gap-3 min-h-11 min-w-11 rounded-pill cursor-pointer text-left",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-labelledby={label ? labelId : undefined}
      aria-label={label ? undefined : ariaLabel}
      disabled={disabled}
      onClick={() => onCheckedChange(!checked)}
      className={classes}
    >
      <span
        aria-hidden="true"
        className={[
          "relative inline-flex h-7 w-12 shrink-0 items-center rounded-pill border transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none",
          checked ? "bg-accent border-accent" : "bg-line-strong border-line-strong",
        ].join(" ")}
      >
        <span
          className={[
            "inline-block h-5 w-5 rounded-pill shadow-card transition-transform duration-(--dur-fast) ease-out motion-reduce:transition-none",
            checked ? "translate-x-6 bg-accent-ink" : "translate-x-0.5 bg-surface",
          ].join(" ")}
        />
      </span>
      {label && (
        <span id={labelId} className="text-base text-ink">
          {label}
        </span>
      )}
    </button>
  );
}
