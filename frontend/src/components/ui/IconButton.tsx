import type { ButtonHTMLAttributes, ReactNode } from "react";
import { Spinner } from "./Spinner";

export type IconButtonVariant = "primary" | "secondary" | "ghost" | "go" | "danger";
export type IconButtonSize = "md" | "lg";

export interface IconButtonProps
  extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "aria-label"> {
  "aria-label": string;
  variant?: IconButtonVariant;
  size?: IconButtonSize;
  loading?: boolean;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<IconButtonVariant, string> = {
  primary: "bg-accent text-accent-ink hover:bg-accent-hover",
  secondary: "bg-surface text-ink border border-line-strong hover:bg-bg",
  ghost: "bg-transparent text-ink hover:bg-tint/60",
  go: "bg-go text-go-ink hover:bg-accent-hover",
  danger: "bg-alert-soft text-alert border border-alert hover:opacity-90",
};

const SIZE_CLASSES: Record<IconButtonSize, string> = {
  md: "h-11 w-11 min-h-11 min-w-11",
  lg: "h-14 w-14 min-h-14 min-w-14",
};

export function IconButton({
  variant = "secondary",
  size = "md",
  loading = false,
  disabled = false,
  type = "button",
  className,
  children,
  ...props
}: IconButtonProps) {
  const isDisabled = disabled || loading;

  const classes = [
    "inline-flex items-center justify-center rounded-pill transition-opacity duration-(--dur-fast) ease-out motion-reduce:transition-none cursor-pointer shrink-0",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    VARIANT_CLASSES[variant],
    SIZE_CLASSES[size],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button
      type={type}
      disabled={isDisabled}
      aria-busy={loading || undefined}
      className={classes}
      {...props}
    >
      {loading ? <Spinner size="sm" /> : children}
    </button>
  );
}
