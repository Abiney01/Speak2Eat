import type { ReactNode } from "react";

export type IconSize = "sm" | "md" | "lg";

export interface IconProps {
  size?: IconSize;
  "aria-hidden"?: boolean;
  className?: string;
  children: ReactNode;
}

const SIZE_CLASSES: Record<IconSize, string> = {
  sm: "h-4 w-4",
  md: "h-5 w-5",
  lg: "h-6 w-6",
};

export function Icon({
  size = "md",
  "aria-hidden": ariaHidden = true,
  className,
  children,
}: IconProps) {
  const classes = [
    "inline-flex items-center justify-center shrink-0 text-current [&>svg]:h-full [&>svg]:w-full",
    SIZE_CLASSES[size],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <span aria-hidden={ariaHidden} className={classes}>
      {children}
    </span>
  );
}
