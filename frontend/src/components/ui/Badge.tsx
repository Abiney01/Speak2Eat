import type { ReactNode } from "react";

export type BadgeVariant = "neutral" | "live" | "alert" | "tint" | "practice";

export interface BadgeProps {
  variant?: BadgeVariant;
  children: ReactNode;
  className?: string;
}

const VARIANT_CLASSES: Record<BadgeVariant, string> = {
  neutral: "bg-bg text-ink border border-line",
  tint: "bg-tint text-ink border border-tint-strong",
  practice: "bg-tint text-ink border border-line font-semibold",
  live: "bg-live text-live-ink",
  alert: "bg-alert-soft text-alert",
};

export function Badge({
  variant = "neutral",
  children,
  className,
}: BadgeProps) {
  const classes = [
    "inline-flex items-center gap-1.5 rounded-pill px-2.5 py-0.5 text-xs font-medium",
    VARIANT_CLASSES[variant],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return <span className={classes}>{children}</span>;
}
