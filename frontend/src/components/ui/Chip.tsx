import type { ReactNode } from "react";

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
          "transition-colors duration-150 ease-out motion-reduce:transition-none cursor-pointer",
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
        <button
          type="button"
          aria-pressed={selected}
          disabled={disabled}
          onClick={onSelect}
          className="inline-flex items-center min-h-9 px-3 rounded-pill cursor-pointer focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink disabled:cursor-not-allowed"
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
            "inline-flex items-center justify-center h-9 w-9 rounded-pill cursor-pointer",
            "transition-colors duration-150 ease-out motion-reduce:transition-none",
            "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
            "disabled:cursor-not-allowed",
            selected ? "hover:bg-bg/20" : "hover:bg-tint-strong",
          ].join(" ")}
        >
          <svg
            aria-hidden="true"
            viewBox="0 0 16 16"
            fill="none"
            className="h-3.5 w-3.5"
          >
            <path
              d="M4 4l8 8M12 4L4 12"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
            />
          </svg>
        </button>
      )}
    </span>
  );
}
