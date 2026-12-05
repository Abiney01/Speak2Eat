export interface SpinnerProps {
  size?: "sm" | "md" | "lg";
  label?: string;
  className?: string;
}

const SIZE_CLASSES: Record<NonNullable<SpinnerProps["size"]>, string> = {
  sm: "h-4 w-4 border-2",
  md: "h-5 w-5 border-2",
  lg: "h-6 w-6 border-2",
};

export function Spinner({ size = "md", label, className }: SpinnerProps) {
  const classes = [
    "inline-block shrink-0 rounded-pill border-current border-t-transparent animate-spin motion-reduce:animate-none",
    SIZE_CLASSES[size],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  if (label) {
    return <span role="status" aria-label={label} className={classes} />;
  }

  return <span aria-hidden="true" className={classes} />;
}
