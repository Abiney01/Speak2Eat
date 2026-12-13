import type { ButtonHTMLAttributes, ReactNode, Ref } from "react";
import { Spinner } from "./Spinner";

export type ButtonVariant = "primary" | "secondary" | "ghost" | "go" | "danger" | "tint";
export type ButtonSize = "sm" | "md" | "lg";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
  ref?: Ref<HTMLButtonElement>;
  children: ReactNode;
}

const VARIANT_CLASSES: Record<ButtonVariant, string> = {
  primary: "bg-accent text-accent-ink hover:bg-accent-hover",
  secondary: "bg-surface text-ink border border-line-strong shadow-card hover:bg-tint/60",
  tint: "bg-tint text-ink border border-tint-strong hover:bg-tint-strong",
  ghost: "bg-transparent text-ink hover:bg-tint/60",
  go: "bg-go text-go-ink hover:bg-accent-hover",
  danger: "bg-alert-soft text-alert border border-alert hover:opacity-90",
};

const SIZE_CLASSES: Record<ButtonSize, string> = {
  sm: "min-h-11 px-4 text-sm font-medium",
  md: "min-h-11 px-5 text-base font-medium",
  lg: "min-h-14 px-6 text-base font-semibold",
};

export function Button({
  variant = "primary",
  size,
  loading = false,
  disabled = false,
  type = "button",
  ref,
  className,
  children,
  ...props
}: ButtonProps) {
  const resolvedSize = size ?? (variant === "go" ? "lg" : "md");
  const isDisabled = disabled || loading;

  const classes = [
    "relative inline-flex items-center justify-center rounded-pill transition-[opacity,background-color] duration-(--dur-fast) ease-out motion-reduce:transition-none cursor-pointer",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    VARIANT_CLASSES[variant],
    SIZE_CLASSES[resolvedSize],
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <button
      ref={ref}
      type={type}
      disabled={isDisabled}
      aria-busy={loading || undefined}
      className={classes}
      {...props}
    >
      <span className={loading ? "invisible inline-flex items-center gap-2" : "inline-flex items-center gap-2"}>
        {children}
      </span>
      {loading && (
        <span className="absolute inset-0 flex items-center justify-center">
          <Spinner size="sm" />
        </span>
      )}
    </button>
  );
}
