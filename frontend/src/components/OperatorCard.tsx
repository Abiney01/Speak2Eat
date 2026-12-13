import type { KeyboardEvent } from "react";
import type { OperatorProvider, OperatorStatus } from "../api";
import swiggyLogo from "../assets/swiggy.svg";
import zomatoLogo from "../assets/zomato.svg";
import { Badge, Button } from "./ui";

const OPERATOR_LOGO: Record<OperatorProvider, string> = {
  SWIGGY: swiggyLogo,
  ZOMATO: zomatoLogo,
};

interface OperatorCardProps {
  operator: OperatorStatus;
  isSelected?: boolean;
  isFocused?: boolean;
  isDisconnecting?: boolean;
  onChoose: (provider: OperatorProvider) => void;
  onDisconnect?: (provider: OperatorProvider) => void;
  onKeyDown?: (event: KeyboardEvent<HTMLDivElement>) => void;
  cardRef?: (el: HTMLDivElement | null) => void;
}

export function OperatorCard({
  operator,
  isSelected = false,
  isFocused = false,
  isDisconnecting = false,
  onChoose,
  onDisconnect,
  onKeyDown,
  cardRef,
}: OperatorCardProps) {
  const statusText = operator.connected
    ? isSelected
      ? "Connected · Selected"
      : "Connected"
    : "Not connected";

  return (
    <div
      ref={cardRef}
      role="radio"
      aria-checked={isSelected}
      tabIndex={isFocused ? 0 : -1}
      onClick={() => onChoose(operator.provider)}
      onKeyDown={(event) => {
        if (event.key === " " || event.key === "Enter") {
          event.preventDefault();
          onChoose(operator.provider);
          return;
        }
        onKeyDown?.(event);
      }}
      className={[
        "relative flex cursor-pointer flex-col gap-4 rounded-panel border p-5 shadow-card transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none",
        "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
        isSelected
          ? "border-go bg-tint-strong"
          : "border-line bg-surface hover:bg-tint/40",
      ].join(" ")}
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3.5">
          <span
            aria-hidden="true"
            className="inline-flex h-12 w-16 shrink-0 items-center justify-center rounded-field border border-line bg-bg p-1.5"
          >
            <img
              src={OPERATOR_LOGO[operator.provider]}
              alt=""
              className="h-full w-full object-contain"
            />
          </span>
          <div className="flex flex-col gap-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-xl font-semibold text-ink">
                {operator.label}
              </h2>
              <Badge variant="tint">Practice</Badge>
            </div>
            <p
              className={
                operator.connected
                  ? "text-sm font-medium text-ink"
                  : "text-sm text-ink-soft"
              }
            >
              {statusText}
            </p>
          </div>
        </div>

        <span
          aria-hidden="true"
          className={[
            "mt-1 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-pill border-2 transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none",
            isSelected ? "border-go bg-go" : "border-ink-soft bg-surface",
          ].join(" ")}
        >
          {isSelected && (
            <span className="h-2 w-2 rounded-pill bg-go-ink" />
          )}
        </span>
      </div>

      {operator.connected && onDisconnect && (
        <div
          className="flex items-center justify-end pt-1"
          onClick={(e) => e.stopPropagation()}
        >
          <Button
            variant="ghost"
            size="sm"
            loading={isDisconnecting}
            onClick={() => onDisconnect(operator.provider)}
          >
            Disconnect
          </Button>
        </div>
      )}
    </div>
  );
}
