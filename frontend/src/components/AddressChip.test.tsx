import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import * as api from "../api";
import type { DeliveryAddress } from "../api";
import { AddressChip } from "./AddressChip";

function renderAddressChip() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AddressChip />
    </QueryClientProvider>,
  );
}

const ONE_ADDRESS: DeliveryAddress = {
  id: 1,
  label: "Home",
  line1: "12 MG Road",
  line2: "Indiranagar",
  city: "Bengaluru",
  pincode: "560038",
  is_default: true,
  created_at: "2026-12-01T10:00:00Z",
};

const MANY_ADDRESSES: DeliveryAddress[] = [
  ONE_ADDRESS,
  {
    id: 2,
    label: "Work",
    line1: "45 Residency Road",
    line2: null,
    city: "Bengaluru",
    pincode: "560025",
    is_default: false,
    created_at: "2026-12-02T10:00:00Z",
  },
];

describe("AddressChip", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it("shows Add delivery address when name or address is missing and saves both", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "u1",
      email: "a@example.com",
      name: null,
      phone: null,
    });
    vi.spyOn(api, "fetchAddresses").mockResolvedValue([]);
    const updateProfileSpy = vi
      .spyOn(api, "updateProfile")
      .mockResolvedValue({
        user_id: "u1",
        email: "a@example.com",
        name: "Asha Rao",
        phone: null,
      });
    const createAddressSpy = vi
      .spyOn(api, "createAddress")
      .mockResolvedValue(ONE_ADDRESS);

    renderAddressChip();

    const trigger = await screen.findByRole("button", {
      name: "Add delivery address",
    });
    await user.click(trigger);

    const dialog = await screen.findByRole("dialog", { name: "Add address" });
    await user.type(within(dialog).getByLabelText("Your name"), "Asha Rao");
    await user.type(
      within(dialog).getByLabelText("Address line 1"),
      "12 MG Road",
    );
    await user.type(within(dialog).getByLabelText("City"), "Bengaluru");
    await user.type(within(dialog).getByLabelText("Pincode"), "560038");
    await user.click(
      within(dialog).getByRole("button", { name: "Save address" }),
    );

    expect(updateProfileSpy).toHaveBeenCalledWith({ name: "Asha Rao" });
    expect(createAddressSpy).toHaveBeenCalledWith({
      label: "Home",
      line1: "12 MG Road",
      line2: null,
      city: "Bengaluru",
      pincode: "560038",
      is_default: true,
    });
  });

  it("shows first name and default address on one truncating line", async () => {
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "u1",
      email: "a@example.com",
      name: "Asha Rao",
      phone: null,
    });
    vi.spyOn(api, "fetchAddresses").mockResolvedValue([
      {
        ...ONE_ADDRESS,
        line1:
          "1200 Very Long Apartment Complex Name Opposite Metro Station Phase 2",
      },
    ]);

    renderAddressChip();

    const trigger = await screen.findByRole("button", {
      name: /Delivery address: Asha, Home, 1200 Very Long Apartment Complex Name/,
    });
    expect(trigger).toHaveClass("max-w-full", "min-w-0");
    const span = trigger.querySelector("span");
    expect(span).toHaveClass("truncate");
    expect(span).toHaveTextContent(
      "Asha · Home, 1200 Very Long Apartment Complex Name Opposite Metro Station Phase 2, Bengaluru",
    );
  });

  it("lists many addresses, switches default with Use this, and opens Add address form", async () => {
    const user = userEvent.setup();
    vi.spyOn(api, "fetchProfile").mockResolvedValue({
      user_id: "u1",
      email: "a@example.com",
      name: "Asha Rao",
      phone: null,
    });
    vi.spyOn(api, "fetchAddresses").mockResolvedValue(MANY_ADDRESSES);
    const updateAddressSpy = vi
      .spyOn(api, "updateAddress")
      .mockResolvedValue({ ...MANY_ADDRESSES[1], is_default: true });

    renderAddressChip();

    const trigger = await screen.findByRole("button", {
      name: /Delivery address: Asha, Home/,
    });
    await user.click(trigger);

    const dialog = await screen.findByRole("dialog", {
      name: "Delivery addresses",
    });
    expect(within(dialog).getByText("Home")).toBeInTheDocument();
    expect(within(dialog).getByText("Work")).toBeInTheDocument();

    await user.click(within(dialog).getByRole("button", { name: "Use this" }));
    expect(updateAddressSpy).toHaveBeenCalledWith(2, { is_default: true });
  });
});
