import type { ReactNode } from "react";
import { ChevronLeftIcon } from "./icons";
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
            <ChevronLeftIcon />
          </IconButton>
        )}
        <BrandMark size={brandSize} />
      </div>
      {right && <div className="flex items-center gap-2 shrink-0">{right}</div>}
    </header>
  );
}
