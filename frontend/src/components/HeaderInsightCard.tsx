import { useEffect, useState, type FocusEvent } from "react";
import type { HeaderInsightCardData } from "../api";
import foodBowlImg from "../assets/food-bowl.svg";
import { Skeleton } from "./ui";

const ROTATION_INTERVAL_MS = 5000;
const TRANSITION_MS = 400;

interface HeaderInsightCardProps {
  cards?: HeaderInsightCardData[];
  isLoading?: boolean;
  isError?: boolean;
}

function usePrefersReducedMotion(): boolean {
  const [reduced, setReduced] = useState<boolean>(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return false;
    }
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  });

  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
      return;
    }
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (event: MediaQueryListEvent) => setReduced(event.matches);
    mq.addEventListener("change", onChange);
    return () => mq.removeEventListener("change", onChange);
  }, []);

  return reduced;
}

function renderHighlighted(text: string, highlight: string) {
  const needle = highlight.trim();
  if (!needle) return text;
  const idx = text.toLowerCase().indexOf(needle.toLowerCase());
  if (idx === -1) return text;
  return (
    <>
      {text.slice(0, idx)}
      <strong className="font-semibold text-accent">
        {text.slice(idx, idx + needle.length)}
      </strong>
      {text.slice(idx + needle.length)}
    </>
  );
}

function SparkleIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 16 16"
      fill="none"
      className="h-3.5 w-3.5 shrink-0"
    >
      <path
        d="M8 1.5l1.35 3.65L13 6.5l-3.65 1.35L8 11.5 6.65 7.85 3 6.5l3.65-1.35L8 1.5Z"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function HeaderInsightCard({
  cards = [],
  isLoading = false,
  isError = false,
}: HeaderInsightCardProps) {
  const prefersReducedMotion = usePrefersReducedMotion();
  const cardsKey = cards.map((c) => `${c.kind}:${c.line1}:${c.line2}`).join("|");
  const [indexState, setIndexState] = useState<{
    key: string;
    index: number;
    prevIndex: number | null;
    transitionId: number;
  }>({ key: cardsKey, index: 0, prevIndex: null, transitionId: 0 });
  const [phase, setPhase] = useState<"idle" | "animating">("idle");
  const [isHovered, setIsHovered] = useState(false);
  const [isFocused, setIsFocused] = useState(false);
  const [isTabHidden, setIsTabHidden] = useState<boolean>(
    () => typeof document !== "undefined" && document.visibilityState === "hidden",
  );

  // Derive active/previous indexes so changing cards resets immediately to 0.
  const activeIndex =
    cards.length === 0
      ? 0
      : indexState.key === cardsKey
        ? indexState.index % cards.length
        : 0;
  const prevIndex =
    !prefersReducedMotion &&
    indexState.key === cardsKey &&
    indexState.prevIndex !== null &&
    indexState.prevIndex < cards.length
      ? indexState.prevIndex
      : null;

  const canRotate = !isLoading && !isError && cards.length > 1;
  const shouldAutoRotate =
    canRotate &&
    !prefersReducedMotion &&
    !isHovered &&
    !isFocused &&
    !isTabHidden;

  useEffect(() => {
    if (typeof document === "undefined") return;
    const onVisibilityChange = () => {
      setIsTabHidden(document.visibilityState === "hidden");
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => document.removeEventListener("visibilitychange", onVisibilityChange);
  }, []);

  useEffect(() => {
    if (!shouldAutoRotate) return;
    const id = window.setInterval(() => {
      setIndexState((prev) => {
        const current = prev.key === cardsKey ? prev.index % cards.length : 0;
        const next = (current + 1) % cards.length;
        return {
          key: cardsKey,
          index: next,
          prevIndex: current,
          transitionId: prev.transitionId + 1,
        };
      });
    }, ROTATION_INTERVAL_MS);
    return () => window.clearInterval(id);
  }, [shouldAutoRotate, cardsKey, cards.length]);

  useEffect(() => {
    if (prevIndex === null || prefersReducedMotion) return;
    const rafId = window.requestAnimationFrame(() => setPhase("animating"));
    const doneId = window.setTimeout(() => {
      setIndexState((prev) => ({ ...prev, prevIndex: null }));
      setPhase("idle");
    }, TRANSITION_MS);
    return () => {
      window.cancelAnimationFrame(rafId);
      window.clearTimeout(doneId);
    };
  }, [indexState.transitionId, prevIndex, prefersReducedMotion]);

  const currentCard = cards[activeIndex] ?? null;
  const prevCard = prevIndex !== null ? cards[prevIndex] ?? null : null;
  const isAnimating = prevCard !== null && phase === "animating";
  const badgeText = currentCard?.badge ?? "Fun Fact";

  const handleBlur = (event: FocusEvent<HTMLDivElement>) => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setIsFocused(false);
    }
  };

  const stepCard = (delta: number) => {
    if (cards.length <= 1) return;
    setIndexState((prev) => ({
      key: cardsKey,
      index: (activeIndex + delta + cards.length) % cards.length,
      prevIndex: null,
      transitionId: prev.transitionId + 1,
    }));
  };

  return (
    <div
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
      onFocus={() => setIsFocused(true)}
      onBlur={handleBlur}
      className="relative flex min-h-18 w-full min-w-0 items-center gap-3 rounded-panel border border-tint-strong/60 bg-tint px-3.5 py-2 pt-3 lg:w-auto lg:min-w-72 lg:max-w-sm"
    >
      {/* Overlapping badge (stacked crossfade when badge text changes) */}
      <span className="absolute -top-2.5 left-20 inline-grid min-w-24 items-center rounded-pill bg-warm px-2.5 py-0.5 text-xs font-semibold leading-tight text-warm-ink">
        {prevCard && (
          <span
            aria-hidden="true"
            className={[
              "col-start-1 row-start-1 inline-flex items-center justify-center gap-1 transition-[opacity,transform] duration-[400ms] ease-(--ease-out) motion-reduce:transition-none",
              isAnimating ? "opacity-0 -translate-y-1" : "opacity-100 translate-y-0",
            ].join(" ")}
          >
            <SparkleIcon />
            <span>{prevCard.badge}</span>
          </span>
        )}
        <span
          className={[
            "col-start-1 row-start-1 inline-flex items-center justify-center gap-1 transition-[opacity,transform] duration-[400ms] ease-(--ease-out) motion-reduce:transition-none",
            prevCard && !isAnimating
              ? "opacity-0 translate-y-1"
              : "opacity-100 translate-y-0",
          ].join(" ")}
        >
          <SparkleIcon />
          <span>{badgeText}</span>
        </span>
      </span>

      {/* Food bowl image matching natural 780:632 aspect ratio with no cropping */}
      <div className="relative h-11 w-[54px] shrink-0 overflow-visible">
        <img
          src={foodBowlImg}
          alt=""
          aria-hidden="true"
          className="block h-full w-full object-contain"
        />
        <svg
          aria-hidden="true"
          viewBox="0 0 24 24"
          fill="none"
          className="pointer-events-none absolute -top-2 -right-2 h-5 w-5 text-accent"
        >
          <path
            d="M6 12l2-4M11 13l4-3M13 17l5-1"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
          />
        </svg>
      </div>

      {/* Text region — stacked crossfade in one grid cell so height never jumps, no aria-live */}
      <div className="min-w-0 flex-1 text-xs leading-snug text-ink sm:text-sm sm:leading-tight">
        {isLoading ? (
          <div className="space-y-1.5 py-0.5" aria-busy="true">
            <Skeleton label="Loading insight" className="h-3.5 w-36" />
            <Skeleton className="h-3.5 w-28" />
          </div>
        ) : isError || !currentCard ? (
          <p className="text-ink-soft">Insights unavailable right now.</p>
        ) : (
          <div className="grid min-h-9 items-center">
            {prevCard && (
              <div
                aria-hidden="true"
                className={[
                  "col-start-1 row-start-1 transition-[opacity,transform] duration-[400ms] ease-(--ease-out) motion-reduce:transition-none",
                  isAnimating
                    ? "opacity-0 -translate-y-1.5"
                    : "opacity-100 translate-y-0",
                ].join(" ")}
              >
                <p className="break-words">
                  {renderHighlighted(prevCard.line1, prevCard.highlight)}
                </p>
                <p className="break-words">
                  {renderHighlighted(prevCard.line2, prevCard.highlight)}
                </p>
              </div>
            )}
            <div
              className={[
                "col-start-1 row-start-1 transition-[opacity,transform] duration-[400ms] ease-(--ease-out) motion-reduce:transition-none",
                prevCard && !isAnimating
                  ? "opacity-0 translate-y-1.5"
                  : "opacity-100 translate-y-0",
              ].join(" ")}
            >
              <p className="break-words">
                {renderHighlighted(currentCard.line1, currentCard.highlight)}
              </p>
              <p className="break-words">
                {renderHighlighted(currentCard.line2, currentCard.highlight)}
              </p>
            </div>
          </div>
        )}
      </div>

      {/* Controls: prev/next under reduced motion */}
      {canRotate && prefersReducedMotion && (
        <div className="flex shrink-0 items-center">
          <button
            type="button"
            onClick={() => stepCard(-1)}
            aria-label="Previous insight"
            className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-pill text-ink-soft transition-colors motion-reduce:transition-none hover:bg-tint-strong/50 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" className="h-4 w-4">
              <path
                d="M12.5 5 7.5 10l5 5"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
          <button
            type="button"
            onClick={() => stepCard(1)}
            aria-label="Next insight"
            className="inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center rounded-pill text-ink-soft transition-colors motion-reduce:transition-none hover:bg-tint-strong/50 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            <svg aria-hidden="true" viewBox="0 0 20 20" fill="none" className="h-4 w-4">
              <path
                d="M7.5 5 12.5 10l-5 5"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </button>
        </div>
      )}
    </div>
  );
}
