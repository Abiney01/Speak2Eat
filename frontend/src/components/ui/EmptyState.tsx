import type { ReactNode } from "react";

export interface EmptyStateProps {
  title: string;
  description?: string;
  action?: ReactNode;
  className?: string;
}

export function EmptyState({
  title,
  description,
  action,
  className,
}: EmptyStateProps) {
  const classes = ["flex flex-col items-start gap-2 py-4", className]
    .filter(Boolean)
    .join(" ");

  return (
    <div className={classes}>
      <p className="text-base font-medium text-ink">{title}</p>
      {description && <p className="text-sm text-ink-soft">{description}</p>}
      {action && <div className="pt-1">{action}</div>}
    </div>
  );
}
