import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { UserMenu } from "./UserMenu";

describe("UserMenu", () => {
  it("shows initials avatar trigger, display name, food app row, and supports keyboard nav + Escape", async () => {
    const user = userEvent.setup();
    render(
      <UserMenu
        displayName="Bala Iyer"
        email="asha@example.com"
        operatorLabel="Swiggy"
        isPracticeMode
        onSwitchOperator={vi.fn()}
        onLogout={vi.fn()}
        onDeleteAccount={vi.fn()}
      />,
    );

    const trigger = screen.getByRole("button", {
      name: "Account menu for Bala Iyer",
    });
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    const avatar = within(trigger).getByText("BI");
    expect(avatar).toBeInTheDocument();
    expect(avatar).toHaveClass("h-12", "w-12", "bg-tint");
    expect(within(trigger).queryByText("Bala Iyer")).not.toBeInTheDocument();
    await user.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");

    const menu = screen.getByRole("menu");
    expect(within(menu).getByText("Bala Iyer")).toBeInTheDocument();
    expect(within(menu).getByText("asha@example.com")).toBeInTheDocument();
    expect(
      within(menu).getByText("Food app: Swiggy (practice)"),
    ).toBeInTheDocument();
    const switchItem = within(menu).getByRole("menuitem", {
      name: "Switch operator",
    });
    const signOutItem = within(menu).getByRole("menuitem", {
      name: "Sign out",
    });
    const deleteItem = within(menu).getByRole("menuitem", {
      name: "Delete my data",
    });

    expect(switchItem).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(signOutItem).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(deleteItem).toHaveFocus();
    await user.keyboard("{ArrowUp}");
    expect(signOutItem).toHaveFocus();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("opens Delete my data confirm dialog requiring password and calls onDeleteAccount", async () => {
    const user = userEvent.setup();
    const onDeleteAccount = vi.fn().mockResolvedValue(undefined);

    render(
      <UserMenu
        displayName="Asha"
        email="asha@example.com"
        onSwitchOperator={vi.fn()}
        onLogout={vi.fn()}
        onDeleteAccount={onDeleteAccount}
      />,
    );

    await user.click(
      screen.getByRole("button", { name: "Account menu for Asha" }),
    );
    await user.click(screen.getByRole("menuitem", { name: "Delete my data" }));

    const dialog = await screen.findByRole("dialog", { name: "Delete my data" });
    await user.type(
      within(dialog).getByLabelText("Current password"),
      "secret-password",
    );
    await user.click(
      within(dialog).getByRole("button", { name: "Confirm delete" }),
    );

    expect(onDeleteAccount).toHaveBeenCalledWith("secret-password");
  });
});
