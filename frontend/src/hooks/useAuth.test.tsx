import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, renderHook, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import { RequireAuth } from "../components/RequireAuth";
import { CURRENT_USER_QUERY_KEY, useDeleteAccount, useLogout } from "./useAuth";
import { PREFERENCES_QUERY_KEY } from "./useTasteProfile";

describe("useAuth cache clearing", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("clears cached preferences on logout", async () => {
    vi.spyOn(api, "logoutUser").mockResolvedValue(undefined);
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(PREFERENCES_QUERY_KEY, {
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });

    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useLogout(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync();
    });

    expect(queryClient.getQueryData(PREFERENCES_QUERY_KEY)).toBeUndefined();
  });

  it("clears cached preferences on delete-account", async () => {
    vi.spyOn(api, "deleteMyData").mockResolvedValue(undefined);
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(PREFERENCES_QUERY_KEY, {
      user_id: 1,
      cuisines: ["south indian"],
      spice_level: "medium",
      diet: "veg",
      allergies: [],
      budget_min_paise: 20000,
      budget_max_paise: 40000,
      dislikes: [],
    });

    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useDeleteAccount(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync("secret123");
    });

    expect(queryClient.getQueryData(PREFERENCES_QUERY_KEY)).toBeUndefined();
  });

  it("lands on LoginPage with no error flash after logout", async () => {
    vi.spyOn(api, "fetchCurrentUser")
      .mockResolvedValueOnce({
        user_id: "1",
        email: "user@example.com",
      })
      .mockResolvedValue(null);
    vi.spyOn(api, "logoutUser").mockResolvedValue(undefined);

    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    queryClient.setQueryData(CURRENT_USER_QUERY_KEY, {
      user_id: "1",
      email: "user@example.com",
    });

    function LogoutHarness() {
      const logout = useLogout();
      return (
        <button type="button" onClick={() => void logout.mutateAsync()}>
          Log out
        </button>
      );
    }

    render(
      <QueryClientProvider client={queryClient}>
        <RequireAuth>
          <LogoutHarness />
        </RequireAuth>
      </QueryClientProvider>,
    );

    const logoutBtn = await screen.findByRole("button", { name: "Log out" });
    await act(async () => {
      fireEvent.click(logoutBtn);
    });

    expect(await screen.findByRole("button", { name: "Sign in" })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
