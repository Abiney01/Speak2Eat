export interface SkeletonProps {
  label?: string;
  className?: string;
}

export function Skeleton({ label, className }: SkeletonProps) {
  const classes = [
    "block rounded-field bg-tint-strong animate-pulse motion-reduce:animate-none",
    className ?? "h-4 w-full",
  ]
    .filter(Boolean)
    .join(" ");

  if (label) {
    return <span role="status" aria-label={label} className={classes} />;
  }

  return <span aria-hidden="true" className={classes} />;
}
