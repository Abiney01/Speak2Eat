import type { InputHTMLAttributes, ReactNode, Ref } from "react";
import { useFieldContext } from "./fieldContext";

export interface TextInputProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
  leadingIcon?: ReactNode;
  trailing?: ReactNode;
  ref?: Ref<HTMLInputElement>;
}

export function TextInput({
  id,
  invalid,
  leadingIcon,
  trailing,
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
    "w-full min-h-12 py-2.5 rounded-field bg-surface text-ink text-base",
    leadingIcon ? "pl-10" : "pl-3.5",
    trailing ? "pr-12" : "pr-3.5",
    "placeholder:text-ink-soft border transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none",
    isInvalid ? "border-alert" : "border-line-strong",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  const input = (
    <input
      ref={ref}
      id={resolvedId}
      aria-describedby={resolvedDescribedBy}
      aria-invalid={ariaInvalid ?? (isInvalid || undefined)}
      className={classes}
      {...props}
    />
  );

  if (!leadingIcon && !trailing) {
    return input;
  }

  return (
    <div className="relative flex items-center w-full">
      {leadingIcon && (
        <span
          aria-hidden="true"
          className="pointer-events-none absolute left-3.5 flex items-center text-ink-soft"
        >
          {leadingIcon}
        </span>
      )}
      {input}
      {trailing && (
        <span className="absolute right-1.5 flex items-center">{trailing}</span>
      )}
    </div>
  );
}
