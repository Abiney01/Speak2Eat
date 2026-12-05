import type { ReactNode } from "react";

export type BannerVariant = "info" | "alert";

export interface BannerProps {
  variant?: BannerVariant;
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}

const VARIANT_CLASSES: Record<BannerVariant, string> = {
  info: "bg-surface text-ink border border-line",
  alert: "bg-alert-soft text-alert border border-alert",
};

export function Banner({
  variant = "info",
  title,
  action,
  children,
  className,
}: BannerProps) {
  const role = variant === "alert" ? "alert" : "status";
  const classes = [
    "flex flex-wrap items-center justify-between gap-3 rounded-field px-4 py-3 text-sm",
    VARIANT_CLASSES[variant],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div role={role} className={classes}>
      <div className="flex flex-col gap-0.5">
        {title && <p className="font-semibold">{title}</p>}
        <div>{children}</div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
