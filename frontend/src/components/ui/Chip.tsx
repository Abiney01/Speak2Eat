import type { ReactNode } from "react";
import { CloseIcon } from "./icons";

export interface ChipProps {
  children: ReactNode;
  selected?: boolean;
  onSelect?: () => void;
  onRemove?: () => void;
  removeLabel?: string;
  disabled?: boolean;
  className?: string;
}

export function Chip({
  children,
  selected = false,
  onSelect,
  onRemove,
  removeLabel,
  disabled = false,
  className,
}: ChipProps) {
  const resolvedRemoveLabel =
    removeLabel ??
    (typeof children === "string" ? `Remove ${children}` : "Remove");

  const baseSurface = selected
    ? "bg-accent text-accent-ink border-accent"
    : "bg-tint text-ink border-line-strong";

  if (onSelect && !onRemove) {
    return (
      <button
        type="button"
        aria-pressed={selected}
        disabled={disabled}
        onClick={onSelect}
        className={[
          "inline-flex items-center gap-1.5 min-h-11 px-4 rounded-pill border text-sm font-medium",
          "transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none cursor-pointer",
          "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
          "disabled:opacity-50 disabled:cursor-not-allowed",
          selected ? baseSurface : `${baseSurface} hover:bg-tint-strong`,
          className,
        ]
          .filter(Boolean)
          .join(" ")}
      >
        {children}
      </button>
    );
  }

  return (
    <span
      className={[
        "inline-flex items-center min-h-11 rounded-pill border text-sm font-medium",
        baseSurface,
        onSelect ? "pl-1 pr-1" : "pl-4 pr-1",
        disabled ? "opacity-50" : "",
        className,
      ]
        .filter(Boolean)
        .join(" ")}
    >
      {onSelect ? (
        // 44px (2.75rem) minus 2px outer border keeps the chip 44px tall; ::before provides the 44px hit area.
        <button
          type="button"
          aria-pressed={selected}
          disabled={disabled}
          onClick={onSelect}
          className="relative inline-flex items-center min-h-[calc(2.75rem-2px)] px-3 rounded-pill cursor-pointer before:absolute before:left-1/2 before:top-1/2 before:h-11 before:w-full before:-translate-1/2 before:content-[''] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:cursor-not-allowed"
        >
          {children}
        </button>
      ) : (
        <span className="py-2 pr-1">{children}</span>
      )}
      {onRemove && (
        <button
          type="button"
          aria-label={resolvedRemoveLabel}
          disabled={disabled}
          onClick={onRemove}
          className={[
            "relative inline-flex items-center justify-center h-9 w-9 rounded-pill cursor-pointer",
            "before:absolute before:left-1/2 before:top-1/2 before:h-11 before:w-9 before:-translate-1/2 before:content-['']",
            "transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
            "disabled:cursor-not-allowed",
            selected ? "hover:bg-bg/20" : "hover:bg-tint-strong",
          ].join(" ")}
        >
          <CloseIcon />
        </button>
      )}
    </span>
  );
}
