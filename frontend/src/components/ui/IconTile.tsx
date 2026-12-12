import type { ReactNode } from "react";

export type IconTileVariant = "tint" | "surface" | "alert";
export type IconTileSize = "sm" | "md";

export interface IconTileProps {
  variant?: IconTileVariant;
  size?: IconTileSize;
  className?: string;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<IconTileVariant, string> = {
  tint: "bg-tint text-ink border border-tint-strong",
  surface: "bg-surface text-ink border border-line",
  alert: "bg-alert-soft text-alert border border-alert/30",
};

const SIZE_CLASSES: Record<IconTileSize, string> = {
  sm: "h-8 w-8 rounded-field",
  md: "h-10 w-10 rounded-field",
};

export function IconTile({
  variant = "tint",
  size = "md",
  className,
  children,
}: IconTileProps) {
  const classes = [
    "inline-flex items-center justify-center shrink-0",
    VARIANT_CLASSES[variant],
    SIZE_CLASSES[size],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <span aria-hidden="true" className={classes}>
      {children}
    </span>
  );
}
