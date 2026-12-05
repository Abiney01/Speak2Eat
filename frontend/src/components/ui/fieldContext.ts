import { createContext, useContext } from "react";

export interface FieldContextValue {
  inputId: string;
  describedBy: string | undefined;
  hasError: boolean;
}

export const FieldContext = createContext<FieldContextValue | null>(null);

export function useFieldContext(): FieldContextValue | null {
  return useContext(FieldContext);
}
