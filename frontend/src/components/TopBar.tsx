import type { ReactNode } from "react";

export interface TopBarProps {
  center?: ReactNode;
  right?: ReactNode;
  onLogoClick?: () => void;
}

export function TopBar({ center, right, onLogoClick }: TopBarProps) {
  return (
    <header className="border-b border-line bg-bg">
      <div className="mx-auto flex max-w-page flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4 sm:px-8">
        <div className="flex min-h-11 items-center justify-between gap-3 sm:contents">
          {onLogoClick ? (
            <button
              type="button"
              onClick={onLogoClick}
              className="min-h-11 rounded-field px-1 text-left text-xl font-semibold tracking-tight text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink sm:order-1 sm:text-2xl"
            >
              Speak2Eat
            </button>
          ) : (
            <span className="text-xl font-semibold tracking-tight text-ink sm:order-1 sm:text-2xl">
              Speak2Eat
            </span>
          )}

          {right && (
            <div className="flex items-center gap-2 sm:order-3">{right}</div>
          )}
        </div>

        {center && (
          <div className="min-w-0 sm:order-2 sm:flex-1 sm:flex sm:justify-center">
            {center}
          </div>
        )}
      </div>
    </header>
  );
}
