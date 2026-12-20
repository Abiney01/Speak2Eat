import type { ReactNode } from "react";

export interface EmptyStateProps {
  title: string;
  description?: string;
  icon?: ReactNode;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({
  title,
  description,
  icon,
  action,
  className,
}: EmptyStateProps) {
  const classes = ["flex flex-col items-start gap-2 py-4", className]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      {icon && (
        <span
          aria-hidden="true"
          className="inline-flex items-center justify-center rounded-field bg-tint text-ink p-2.5"
        >
          {icon}
        </span>
      )}
      <p className="text-base font-medium text-ink">{title}</p>
      {description && <p className="text-sm text-ink-soft">{description}</p>}
      {action && <div className="pt-1">{action}</div>}
    </div>
  );
}
