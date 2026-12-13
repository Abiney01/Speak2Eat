import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "../api";
import * as api from "../api";
import { LoginPage } from "./LoginPage";

function renderLoginPage() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <LoginPage />
    </QueryClientProvider>,
  );
}

describe("LoginPage accessibility and error handling", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("has accessible labels and switches autocomplete between current-password and new-password", async () => {
    const user = userEvent.setup();
    renderLoginPage();

    const emailInput = screen.getByLabelText("Email address");
    const passwordInput = screen.getByLabelText("Password");

    expect(emailInput).toHaveAttribute("autocomplete", "email");
    expect(passwordInput).toHaveAttribute("autocomplete", "current-password");

    await user.click(screen.getByRole("tab", { name: "Create account" }));
    expect(passwordInput).toHaveAttribute("autocomplete", "new-password");
  });

  it("moves focus to the first field with an error and submits on Enter", async () => {
    const user = userEvent.setup();
    const loginSpy = vi.spyOn(api, "loginUser").mockResolvedValue({
      user_id: "u1",
      email: "a@example.com",
    });

    renderLoginPage();

    const emailInput = screen.getByLabelText("Email address");
    const passwordInput = screen.getByLabelText("Password");

    emailInput.focus();
    await user.keyboard("{Enter}");
    expect(emailInput).toHaveFocus();
    expect(emailInput).toHaveAttribute("aria-invalid", "true");

    await user.type(emailInput, "a@example.com");
    await user.keyboard("{Enter}");
    expect(passwordInput).toHaveFocus();
    expect(passwordInput).toHaveAttribute("aria-invalid", "true");

    await user.type(passwordInput, "supersecretpassword");
    await user.keyboard("{Enter}");
    expect(loginSpy).toHaveBeenCalledWith("a@example.com", "supersecretpassword");
  });

  it("shows generic error on failed login and calm message on 429", async () => {
    const user = userEvent.setup();
    const loginSpy = vi
      .spyOn(api, "loginUser")
      .mockRejectedValueOnce(new ApiError("User not found", 401))
      .mockRejectedValueOnce(new ApiError("Rate limit exceeded", 429));

    renderLoginPage();

    await user.type(screen.getByLabelText("Email address"), "a@example.com");
    await user.type(screen.getByLabelText("Password"), "wrongpassword1");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password.",
    );

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Too many attempts, try again in a minute.",
    );
    expect(loginSpy).toHaveBeenCalledTimes(2);
  });
});
