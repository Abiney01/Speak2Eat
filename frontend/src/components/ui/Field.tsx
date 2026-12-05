import { useId, type ReactNode } from "react";
import { FieldContext } from "./fieldContext";

export interface FieldProps {
  label: string;
  htmlFor?: string;
  hint?: string;
  error?: string;
  className?: string;
  children: ReactNode;
}

export function Field({
  label,
  htmlFor,
  hint,
  error,
  className,
  children,
}: FieldProps) {
  const generatedId = useId();
  const inputId = htmlFor ?? generatedId;
  const hintId = hint ? `${inputId}-hint` : undefined;
  const errorId = error ? `${inputId}-error` : undefined;
  const describedBy = [hintId, errorId].filter(Boolean).join(" ") || undefined;

  const classes = ["flex flex-col gap-1.5", className].filter(Boolean).join(" ");

  return (
    <FieldContext.Provider
      value={{ inputId, describedBy, hasError: Boolean(error) }}
    >
      <div className={classes}>
        <label htmlFor={inputId} className="text-sm font-medium text-ink">
          {label}
        </label>
        {children}
        {hint && (
          <p id={hintId} className="text-sm text-ink-soft">
            {hint}
          </p>
        )}
        {error && (
          <p id={errorId} role="alert" className="text-sm text-alert">
            {error}
          </p>
        )}
      </div>
    </FieldContext.Provider>
  );
}
