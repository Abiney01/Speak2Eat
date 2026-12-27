import type { ReactNode } from "react";
import { useGreeting, type GreetingPeriod } from "../hooks/useGreeting";
import { useOnlineStatus, type OnlineStatus } from "../hooks/useOnlineStatus";
import type { HeaderInsightCardData } from "../api";
import { HeaderInsightCard } from "./HeaderInsightCard";
import { BrandMark } from "./ui";

interface TopBarProps {
  center?: ReactNode;
  right?: ReactNode;
  userName?: string | null;
  onLogoClick?: () => void;
  wide?: boolean;
  showInsight?: boolean;
  insightCards?: HeaderInsightCardData[];
  insightLoading?: boolean;
  insightError?: boolean;
}

const STATUS_CONFIG: Record<
  OnlineStatus,
  { label: string; dotClass: string }
> = {
  online: {
    label: "Online",
    dotClass: "rounded-pill border-2 border-surface bg-online",
  },
  reconnecting: {
    label: "Reconnecting",
    dotClass: "rounded-pill border-2 border-line-strong bg-surface",
  },
  offline: {
    label: "Offline",
    dotClass: "rounded-[2px] border-2 border-surface bg-ink",
  },
};

function GreetingIcon({ period }: { period: GreetingPeriod }) {
  if (period === "evening") {
    return (
      <svg
        aria-hidden="true"
        viewBox="0 0 20 20"
        fill="none"
        className="h-5 w-5 shrink-0 text-accent"
      >
        <path
          d="M14.8 12.6A6 6 0 0 1 7.4 5.2a6.2 6.2 0 1 0 7.4 7.4Z"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
      </svg>
    );
  }
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 20 20"
      fill="none"
      className="h-5 w-5 shrink-0 text-accent"
    >
      <circle
        cx="10"
        cy="10"
        r={period === "afternoon" ? "4" : "3.5"}
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <path
        d="M10 2.5v2M10 15.5v2M2.5 10h2M15.5 10h2M4.7 4.7l1.4 1.4M13.9 13.9l1.4 1.4M15.3 4.7l-1.4 1.4M6.1 13.9l-1.4 1.4"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function TopBar({
  center,
  right,
  userName,
  onLogoClick,
  wide = false,
  showInsight = false,
  insightCards,
  insightLoading = false,
  insightError = false,
}: TopBarProps) {
  const greeting = useGreeting(userName);
  const onlineStatus = useOnlineStatus();
  const statusInfo = STATUS_CONFIG[onlineStatus];

  return (
    <header className="pt-[max(1rem,env(safe-area-inset-top))]">
      <div
        className={[
          "mx-auto px-4 sm:px-8",
          wide
            ? "max-w-page lg:w-[85%] lg:max-w-none lg:px-0"
            : "max-w-page",
        ].join(" ")}
      >
      <div className="flex flex-col gap-3 rounded-panel border border-line bg-surface px-4 py-3 shadow-card sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:gap-x-3 sm:gap-y-3 sm:px-5 xl:min-h-24 xl:flex-nowrap xl:gap-4 xl:py-3">
        {/* Brand + Avatar group */}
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
            {right && (
              <>
                <span
                  aria-hidden="true"
                  className="hidden h-9 w-px shrink-0 bg-line xl:block"
                />
                <div className="relative inline-flex shrink-0 items-center">
                  {right}
                  <span
                    role="status"
                    aria-live="polite"
                    className="pointer-events-none absolute right-0.5 bottom-0.5 flex items-center justify-center"
                  >
                    <span
                      aria-hidden="true"
                      className={`h-3 w-3 shrink-0 ${statusInfo.dotClass}`}
                    />
                    <span className="sr-only">
                      Connection status: {statusInfo.label}
                    </span>
                  </span>
                </div>
              </>
            )}
            {!right && (
              <span role="status" aria-live="polite" className="inline-flex items-center">
                <span
                  aria-hidden="true"
                  className={`h-3 w-3 shrink-0 ${statusInfo.dotClass}`}
                />
                <span className="sr-only">
                  Connection status: {statusInfo.label}
                </span>
              </span>
            )}
          </div>
        </div>

        <span
          aria-hidden="true"
          className="hidden h-9 w-px shrink-0 bg-line xl:order-2 xl:block"
        />

        {/* Greeting (IST icon, waving hand emoji, curved accent underline) */}
        <div className="hidden min-w-0 items-center gap-2.5 sm:order-2 sm:flex xl:order-3">
          <GreetingIcon period={greeting.period} />
          <div className="min-w-0">
            <p className="text-sm font-semibold leading-tight text-ink lg:text-base">
              {greeting.title}{" "}
              <span aria-hidden="true" role="img">
                👋
              </span>
            </p>
            <div className="hidden lg:block">
              <p className="text-sm leading-tight text-ink-soft">
                {greeting.subtitle}
              </p>
              <svg
                aria-hidden="true"
                viewBox="0 0 110 8"
                fill="none"
                className="mt-0.5 h-2 w-24 text-warm-stroke"
              >
                <path
                  d="M2 6C30 1.5 76 1.5 108 5.5"
                  stroke="currentColor"
                  strokeWidth="2.5"
                  strokeLinecap="round"
                />
              </svg>
            </div>
          </div>
        </div>

        {/* Fun Fact / Craving now rotating card (Home only; centred 340px row 2 below 1280px) */}
        {showInsight && (
          <div className="flex w-full min-w-0 justify-center sm:order-7 sm:basis-full xl:order-4 xl:w-auto xl:basis-auto xl:shrink-0">
            <HeaderInsightCard
              cards={insightCards}
              isLoading={insightLoading}
              isError={insightError}
            />
          </div>
        )}

        <span
          aria-hidden="true"
          className="hidden h-9 w-px shrink-0 bg-line xl:order-5 xl:block"
        />

        {/* Compact address pill */}
        {center && (
          <div className="min-w-0 sm:order-4 sm:flex sm:shrink-0 sm:justify-end xl:order-5">
            {center}
          </div>
        )}
      </div>
      </div>
    </header>
  );
}
