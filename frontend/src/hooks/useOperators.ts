import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useMemo, useState } from "react";
import {
  connectOperator,
  disconnectOperator,
  fetchOperators,
  type OperatorProvider,
  type OperatorStatus,
} from "../api";

export const OPERATORS_QUERY_KEY = ["operators"] as const;
const PREFERRED_OPERATOR_KEY = "s2e.preferredOperator";

function readPreferredOperator(): OperatorProvider | null {
  try {
    const raw = window.localStorage.getItem(PREFERRED_OPERATOR_KEY);
    if (raw === "SWIGGY" || raw === "ZOMATO") {
      return raw;
    }
  } catch {
    // Ignore storage access errors.
  }
  return null;
}

function writePreferredOperator(provider: OperatorProvider): void {
  try {
    window.localStorage.setItem(PREFERRED_OPERATOR_KEY, provider);
  } catch {
    // Ignore storage access errors.
  }
}

export interface ConnectOperatorVars {
  provider: OperatorProvider;
  credential: string;
}

export function useOperators() {
  return useQuery<OperatorStatus[]>({
    queryKey: OPERATORS_QUERY_KEY,
    queryFn: fetchOperators,
  });
}

export function useConnectOperator() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ provider, credential }: ConnectOperatorVars) =>
      connectOperator(provider, credential),
    onSuccess: async (updated) => {
      writePreferredOperator(updated.provider);
      await queryClient.invalidateQueries({ queryKey: OPERATORS_QUERY_KEY });
    },
  });
}

export function useDisconnectOperator() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (provider: OperatorProvider) => disconnectOperator(provider),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: OPERATORS_QUERY_KEY });
    },
  });
}

export function useOperator() {
  const query = useOperators();
  const [preferredProvider, setPreferredProvider] = useState<OperatorProvider | null>(
    readPreferredOperator,
  );

  const selectOperator = useCallback((provider: OperatorProvider) => {
    writePreferredOperator(provider);
    setPreferredProvider(provider);
  }, []);

  const connectedOperators = useMemo(
    () => (query.data ?? []).filter((op) => op.connected),
    [query.data],
  );

  const selectedOperator = useMemo(() => {
    if (connectedOperators.length === 0) {
      return null;
    }
    if (connectedOperators.length === 1) {
      return connectedOperators[0];
    }
    if (preferredProvider) {
      const match = connectedOperators.find(
        (op) => op.provider === preferredProvider,
      );
      if (match) {
        return match;
      }
    }
    return connectedOperators[0];
  }, [connectedOperators, preferredProvider]);

  return {
    selectedOperator,
    connectedOperators,
    operators: query.data ?? [],
    isLoading: query.isLoading,
    error: query.error,
    refetch: query.refetch,
    selectOperator,
  };
}
