import type { ReactNode, Ref, SelectHTMLAttributes } from "react";
import { useFieldContext } from "./fieldContext";
import { ChevronDownIcon } from "./icons";

export interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  invalid?: boolean;
  leadingIcon?: ReactNode;
  ref?: Ref<HTMLSelectElement>;
}

export function Select({
  id,
  invalid,
  leadingIcon,
  ref,
  className,
  "aria-describedby": ariaDescribedBy,
  "aria-invalid": ariaInvalid,
  children,
  ...props
}: SelectProps) {
  const field = useFieldContext();
  const resolvedId = id ?? field?.inputId;
  const resolvedDescribedBy =
    [field?.describedBy, ariaDescribedBy].filter(Boolean).join(" ") || undefined;
  const isInvalid = invalid ?? field?.hasError ?? false;

  const selectClasses = [
    "appearance-none w-full min-h-12 py-2.5 pr-10 rounded-field bg-surface text-ink text-base",
    leadingIcon ? "pl-10" : "pl-3.5",
    "border transition-colors duration-(--dur-fast) ease-out motion-reduce:transition-none cursor-pointer",
    isInvalid ? "border-alert" : "border-line-strong",
    "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
    "disabled:opacity-50 disabled:cursor-not-allowed",
    className,
  ]
    .filter(Boolean)
    .join(" ");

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
      <select
        ref={ref}
        id={resolvedId}
        aria-describedby={resolvedDescribedBy}
        aria-invalid={ariaInvalid ?? (isInvalid || undefined)}
        className={selectClasses}
        {...props}
      >
        {children}
      </select>
      <span
        aria-hidden="true"
        className="pointer-events-none absolute right-3.5 flex items-center text-ink-soft"
      >
        <ChevronDownIcon />
      </span>
    </div>
  );
}
