import type { ReactNode } from "react";
import { BrandMark } from "./ui";

interface TopBarProps {
  center?: ReactNode;
  right?: ReactNode;
  onLogoClick?: () => void;
}

export function TopBar({ center, right, onLogoClick }: TopBarProps) {
  return (
    <header className="border-b border-line">
      <div className="mx-auto flex max-w-page flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4 sm:px-8">
        <div className="flex min-h-11 items-center justify-between gap-3 sm:contents">
          {onLogoClick ? (
            <button
              type="button"
              onClick={onLogoClick}
              aria-label="Speak2Eat"
              className="inline-flex min-h-11 items-center rounded-field px-1 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink sm:order-1"
            >
              <BrandMark size="md" />
            </button>
          ) : (
            <div className="inline-flex min-h-11 items-center sm:order-1">
              <BrandMark size="md" />
            </div>
          )}

          {right && (
            <div className="flex items-center gap-2 sm:order-3">{right}</div>
          )}
        </div>

        {center && (
          <div className="min-w-0 sm:order-2 sm:flex sm:flex-1 sm:justify-center">
            {center}
          </div>
        )}
      </div>
    </header>
  );
}
