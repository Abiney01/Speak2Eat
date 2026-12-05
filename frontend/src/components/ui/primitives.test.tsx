import { useState } from "react";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  Banner,
  Button,
  Field,
  Money,
  Sheet,
  Switch,
  TextInput,
} from "./index";

describe("Money", () => {
  it("formats en-IN grouping for 123456", () => {
    render(<Money amount={123456} />);
    expect(screen.getByText("₹1,23,456")).toBeInTheDocument();
  });

  it("formats zero", () => {
    render(<Money amount={0} />);
    expect(screen.getByText("₹0")).toBeInTheDocument();
  });

  it("formats negative amounts", () => {
    render(<Money amount={-250} />);
    expect(screen.getByText("-₹250")).toBeInTheDocument();
  });

  it("rounds fractional rupees without float math", () => {
    render(<Money amount={340.6} />);
    expect(screen.getByText("₹341")).toBeInTheDocument();
  });
});

describe("Button", () => {
  it("sets aria-busy and disables clicks when loading", async () => {
    const user = userEvent.setup();
    const onClick = vi.fn();

    render(
      <Button loading onClick={onClick}>
        Confirm order
      </Button>,
    );

    const button = screen.getByRole("button", { name: "Confirm order" });
    expect(button).toHaveAttribute("aria-busy", "true");
    expect(button).toBeDisabled();

    await user.click(button);
    expect(onClick).not.toHaveBeenCalled();
  });
});

describe("Field and TextInput", () => {
  it("sets aria-invalid and aria-describedby when error is present", () => {
    render(
      <Field label="Delivery note" hint="Optional" error="Too long">
        <TextInput />
      </Field>,
    );

    const input = screen.getByLabelText("Delivery note");
    expect(input).toHaveAttribute("aria-invalid", "true");

    const describedBy = input.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    const ids = describedBy!.split(" ");
    expect(ids).toHaveLength(2);
    expect(document.getElementById(ids[0])).toHaveTextContent("Optional");
    expect(document.getElementById(ids[1])).toHaveTextContent("Too long");
  });
});

describe("Switch", () => {
  it("exposes role=switch, aria-checked, and toggles with Space and Enter", async () => {
    const user = userEvent.setup();

    function ControlledSwitch() {
      const [checked, setChecked] = useState(false);
      return (
        <Switch
          checked={checked}
          onCheckedChange={setChecked}
          label="Voice confirmations"
        />
      );
    }

    render(<ControlledSwitch />);

    const toggle = screen.getByRole("switch", { name: "Voice confirmations" });
    expect(toggle).toHaveAttribute("aria-checked", "false");

    toggle.focus();
    await user.keyboard(" ");
    expect(toggle).toHaveAttribute("aria-checked", "true");

    await user.keyboard("{Enter}");
    expect(toggle).toHaveAttribute("aria-checked", "false");
  });
});

describe("Sheet", () => {
  function SheetHarness() {
    const [open, setOpen] = useState(false);
    return (
      <div>
        <button type="button" onClick={() => setOpen(true)}>
          Open sheet
        </button>
        <Sheet open={open} onClose={() => setOpen(false)} title="Confirm order">
          <button type="button">First action</button>
          <button type="button">Second action</button>
        </Sheet>
      </div>
    );
  }

  it("locks body scroll, traps Tab inside, closes on Escape, and restores focus", async () => {
    const user = userEvent.setup();
    render(<SheetHarness />);

    const trigger = screen.getByRole("button", { name: "Open sheet" });
    await user.click(trigger);

    const dialog = screen.getByRole("dialog", { name: "Confirm order" });
    expect(dialog).toBeInTheDocument();
    expect(document.body.style.overflow).toBe("hidden");

    const closeBtn = screen.getByRole("button", { name: "Close" });
    const firstBtn = screen.getByRole("button", { name: "First action" });
    const secondBtn = screen.getByRole("button", { name: "Second action" });

    expect(closeBtn).toHaveFocus();

    await user.tab();
    expect(firstBtn).toHaveFocus();

    await user.tab();
    expect(secondBtn).toHaveFocus();

    await user.tab();
    expect(closeBtn).toHaveFocus();

    await user.tab({ shift: true });
    expect(secondBtn).toHaveFocus();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(document.body.style.overflow).toBe("");
    expect(trigger).toHaveFocus();
  });
});

describe("Banner", () => {
  it("uses role=alert for alert variant and role=status for info variant", () => {
    render(
      <div>
        <Banner variant="info">Practice mode</Banner>
        <Banner variant="alert">Cart changed</Banner>
      </div>,
    );

    expect(screen.getByRole("status")).toHaveTextContent("Practice mode");
    expect(screen.getByRole("alert")).toHaveTextContent("Cart changed");
  });
});
