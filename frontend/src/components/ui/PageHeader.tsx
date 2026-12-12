import type { ReactNode } from "react";
import { BrandMark, type BrandMarkSize } from "./BrandMark";
import { IconButton } from "./IconButton";

export interface PageHeaderProps {
  onBack?: () => void;
  backLabel?: string;
  brandSize?: BrandMarkSize;
  right?: ReactNode;
  className?: string;
}

export function PageHeader({
  onBack,
  backLabel = "Back",
  brandSize = "md",
  right,
  className,
}: PageHeaderProps) {
  const classes = ["flex items-center justify-between gap-3 py-3", className]
    .filter(Boolean)
    .join(" ");

  return (
    <header className={classes}>
      <div className="flex items-center gap-2.5 min-w-0">
        {onBack && (
          <IconButton
            aria-label={backLabel}
            variant="secondary"
            size="md"
            onClick={onBack}
          >
            <svg
              aria-hidden="true"
              viewBox="0 0 20 20"
              fill="none"
              className="h-5 w-5"
            >
              <path
                d="M12.5 5l-5 5 5 5"
                stroke="currentColor"
                strokeWidth="1.75"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </IconButton>
        )}
        <BrandMark size={brandSize} />
      </div>
      {right && <div className="flex items-center gap-2 shrink-0">{right}</div>}
    </header>
  );
}
