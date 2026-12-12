import type { ReactNode } from "react";

export type BannerVariant = "info" | "alert";

export interface BannerProps {
  variant?: BannerVariant;
  title?: string;
  icon?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}

const VARIANT_CLASSES: Record<BannerVariant, string> = {
  info: "bg-tint text-ink border border-tint-strong",
  alert: "bg-alert-soft text-alert border border-alert",
};

export function Banner({
  variant = "info",
  title,
  icon,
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
      <div className="flex items-start gap-2.5 min-w-0">
        {icon && (
          <span aria-hidden="true" className="shrink-0 mt-0.5">
            {icon}
          </span>
        )}
        <div className="flex flex-col gap-0.5 min-w-0">
          {title && <p className="font-semibold">{title}</p>}
          <div>{children}</div>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}
