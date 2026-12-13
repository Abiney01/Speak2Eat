import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, type OperatorStatus } from "../api";
import * as api from "../api";
import { App } from "../App";

function renderApp() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <App />
    </QueryClientProvider>,
  );
}

const DISCONNECTED_OPS: OperatorStatus[] = [
  { provider: "SWIGGY", label: "Swiggy", connected: false, mode: "mock" },
  { provider: "ZOMATO", label: "Zomato", connected: false, mode: "mock" },
];

const SWIGGY_CONNECTED_OPS: OperatorStatus[] = [
  { provider: "SWIGGY", label: "Swiggy", connected: true, mode: "mock" },
  { provider: "ZOMATO", label: "Zomato", connected: false, mode: "mock" },
];

describe("Screen B: OperatorPage and App operator flows", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    window.localStorage.clear();
    vi.spyOn(api, "fetchCurrentUser").mockResolvedValue({
      user_id: "u1",
      email: "a@example.com",
    });
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "u1",
      email: "a@example.com",
      name: "Asha",
      phone: null,
    });
    vi.spyOn(api, "fetchAddresses").mockResolvedValue([]);
  });

  it("runs the first-time flow through ConnectStep to Home and shows Zomato practice-only copy", async () => {
    const user = userEvent.setup();
    let currentOps = [...DISCONNECTED_OPS];
    vi.spyOn(api, "fetchOperators").mockImplementation(async () => currentOps);
    const connectSpy = vi
      .spyOn(api, "connectOperator")
      .mockImplementation(async (provider) => {
        currentOps = currentOps.map((op) =>
          op.provider === provider ? { ...op, connected: true } : op,
        );
        return currentOps.find((op) => op.provider === provider)!;
      });

    renderApp();

    expect(
      await screen.findByRole("heading", { name: "Choose an operator" }),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Practice")).toHaveLength(2);
    expect(screen.getAllByText("Not connected")).toHaveLength(2);

    // Check Zomato copy first, then cancel
    await user.click(screen.getByRole("radio", { name: /Zomato/ }));
    await user.click(screen.getByRole("button", { name: "Connect to Zomato" }));
    const zomatoDialog = await screen.findByRole("dialog", {
      name: "Connect Zomato",
    });
    expect(zomatoDialog).toHaveTextContent("Practice mode only");
    await user.click(within(zomatoDialog).getByRole("button", { name: "Cancel" }));

    // Connect Swiggy and land on Home
    await user.click(screen.getByRole("radio", { name: /Swiggy/ }));
    await user.click(screen.getByRole("button", { name: "Connect to Swiggy" }));
    const swiggyDialog = await screen.findByRole("dialog", {
      name: "Connect Swiggy",
    });
    expect(swiggyDialog).toHaveTextContent(
      "Connecting will sign you in with Swiggy and place orders as you.",
    );

    await user.type(
      within(swiggyDialog).getByLabelText("Mock credential"),
      "demo-cred",
    );
    await user.click(within(swiggyDialog).getByRole("button", { name: "Connect" }));

    expect(connectSpy).toHaveBeenCalledWith("SWIGGY", "demo-cred");
    expect(
      await screen.findByRole("button", { name: "Start voice session" }),
    ).toBeInTheDocument();
  });

  it("sends returning connected users straight to Home and lets Switch operator return without disconnecting", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchOperators").mockResolvedValue(SWIGGY_CONNECTED_OPS);
    const disconnectSpy = vi.spyOn(api, "disconnectOperator");

    renderApp();

    expect(
      await screen.findByRole("button", { name: "Start voice session" }),
    ).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Asha/i }));
    await user.click(screen.getByRole("menuitem", { name: "Switch operator" }));

    expect(
      await screen.findByRole("heading", { name: "Choose an operator" }),
    ).toBeInTheDocument();
    expect(disconnectSpy).not.toHaveBeenCalled();
    expect(screen.getByText("Connected · Selected")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Back to session" }),
    ).toBeInTheDocument();
  });

  it("disconnects a connected operator without leaving OperatorPage", async () => {
    const user = userEvent.setup();
    let currentOps = [...SWIGGY_CONNECTED_OPS];
    vi.spyOn(api, "fetchOperators").mockImplementation(async () => currentOps);
    const disconnectSpy = vi
      .spyOn(api, "disconnectOperator")
      .mockImplementation(async (provider) => {
        currentOps = currentOps.map((op) =>
          op.provider === provider ? { ...op, connected: false } : op,
        );
        return currentOps.find((op) => op.provider === provider)!;
      });

    renderApp();

    await screen.findByRole("button", { name: "Start voice session" });
    await user.click(screen.getByRole("button", { name: /Asha/i }));
    await user.click(screen.getByRole("menuitem", { name: "Switch operator" }));

    await user.click(await screen.findByRole("button", { name: "Disconnect" }));
    expect(disconnectSpy).toHaveBeenCalledWith("SWIGGY");
    expect(await screen.findAllByText("Not connected")).toHaveLength(2);
  });

  it("shows an error banner and stays in ConnectStep on a simulated 500 failure", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchOperators").mockResolvedValue(DISCONNECTED_OPS);
    vi.spyOn(api, "connectOperator").mockRejectedValue(
      new ApiError("Internal server error", 500),
    );

    renderApp();

    await screen.findByRole("heading", { name: "Choose an operator" });
    await user.click(screen.getByRole("radio", { name: /Zomato/ }));
    await user.click(screen.getByRole("button", { name: "Connect to Zomato" }));

    const dialog = await screen.findByRole("dialog", { name: "Connect Zomato" });
    await user.type(within(dialog).getByLabelText("Mock credential"), "bad-cred");
    await user.click(within(dialog).getByRole("button", { name: "Connect" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Internal server error",
    );
    expect(dialog).toBeInTheDocument();
  });
});
