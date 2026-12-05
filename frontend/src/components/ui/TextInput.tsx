import type { InputHTMLAttributes, Ref } from "react";
import { useFieldContext } from "./fieldContext";

export interface TextInputProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
  ref?: Ref<HTMLInputElement>;
}

export function TextInput({
  id,
  invalid,
  ref,
  className,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
  ...props
}: TextInputProps) {
  const field = useFieldContext();
  const resolvedId = id ?? field?.inputId;
  const resolvedDescribedBy =
    [field?.describedBy, ariaDescribedBy].filter(Boolean).join(" ") || undefined;
  const isInvalid = invalid ?? field?.hasError ?? false;

  const classes = [
    "w-full min-h-12 px-3.5 py-2.5 rounded-field bg-surface text-ink text-base",
    "placeholder:text-ink-soft border transition-colors duration-150 ease-out",
    isInvalid ? "border-alert" : "border-line",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <input
      ref={ref}
      id={resolvedId}
      aria-describedby={resolvedDescribedBy}
      aria-invalid={ariaInvalid ?? (isInvalid || undefined)}
      className={classes}
      {...props}
    />
  );
}
