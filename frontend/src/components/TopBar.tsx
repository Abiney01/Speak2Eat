import type { ReactNode } from "react";
import { useGreeting } from "../hooks/useGreeting";
import { useOnlineStatus, type OnlineStatus } from "../hooks/useOnlineStatus";
import { BrandMark } from "./ui";

interface TopBarProps {
  center?: ReactNode;
  right?: ReactNode;
  userName?: string | null;
  onLogoClick?: () => void;
}

const STATUS_CONFIG: Record<
  OnlineStatus,
  { label: string; dotClass: string; textClass: string }
> = {
  online: {
    label: "Online",
    dotClass: "bg-online",
    textClass: "text-online",
  },
  reconnecting: {
    label: "Reconnecting",
    dotClass: "bg-line-strong",
    textClass: "text-ink-soft",
  },
  offline: {
    label: "Offline",
    dotClass: "bg-ink",
    textClass: "font-medium text-ink",
  },
};

export function TopBar({ center, right, userName, onLogoClick }: TopBarProps) {
  const greeting = useGreeting(userName);
  const onlineStatus = useOnlineStatus();
  const statusInfo = STATUS_CONFIG[onlineStatus];

  return (
    <header className="px-4 pt-[max(1rem,env(safe-area-inset-top))] sm:px-8">
      <div className="mx-auto flex max-w-page flex-col gap-3 rounded-panel border border-line bg-surface px-4 py-3 shadow-card sm:flex-row sm:items-center sm:justify-between sm:gap-3 sm:px-5 lg:min-h-20 lg:gap-4 lg:py-2.5">
        <div className="flex min-h-12 items-center justify-between gap-2 sm:contents">
          {onLogoClick ? (
            <button
              type="button"
              onClick={onLogoClick}
              aria-label="Speak2Eat"
              className="inline-flex min-h-11 shrink-0 cursor-pointer items-center rounded-field px-1 text-left focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink sm:order-1"
            >
              <BrandMark size="md" />
            </button>
          ) : (
            <div className="inline-flex min-h-11 shrink-0 items-center sm:order-1">
              <BrandMark size="md" />
            </div>
          )}

          <div className="flex shrink-0 items-center gap-2.5 sm:order-6">
            <div
              role="status"
              aria-live="polite"
              aria-label={`Connection status: ${statusInfo.label}`}
              className="inline-flex items-center gap-1.5 text-sm"
            >
              <span
                aria-hidden="true"
                className={`h-2 w-2 shrink-0 rounded-pill ${statusInfo.dotClass}`}
              />
              <span className={`hidden sm:inline ${statusInfo.textClass}`}>
                {statusInfo.label}
              </span>
            </div>

            {right && (
              <>
                <span
                  aria-hidden="true"
                  className="hidden h-8 w-px shrink-0 bg-line sm:block"
                />
                {right}
              </>
            )}
          </div>
        </div>

        <span
          aria-hidden="true"
          className="hidden h-8 w-px shrink-0 bg-line lg:order-2 lg:block"
        />

        <div className="hidden min-w-0 items-center gap-2.5 sm:order-3 sm:flex">
          <svg
            aria-hidden="true"
            viewBox="0 0 20 20"
            fill="none"
            className="h-5 w-5 shrink-0 text-accent"
          >
            <circle cx="10" cy="10" r="3.5" stroke="currentColor" strokeWidth="1.6" />
            <path
              d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
            />
          </svg>
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold leading-tight text-ink lg:text-base">
              {greeting.title}
            </p>
            <p className="hidden truncate text-sm leading-tight text-ink-soft lg:block">
              {greeting.subtitle}
            </p>
          </div>
        </div>

        <span
          aria-hidden="true"
          className="hidden h-8 w-px shrink-0 bg-line sm:order-4 sm:block"
        />

        {center && (
          <div className="min-w-0 sm:order-5 sm:flex sm:flex-1 sm:justify-center">
            {center}
          </div>
        )}
      </div>
    </header>
  );
}
