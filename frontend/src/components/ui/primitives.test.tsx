import { useState } from "react";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import {
  Banner,
  BrandMark,
  Button,
  Chip,
  Field,
  Money,
  QtyStepper,
  Select,
  Sheet,
  Switch,
  Tabs,
  TextInput,
  ToastProvider,
  useToast,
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

describe("Tabs", () => {
  it("supports ArrowRight, ArrowLeft, Home, and End keyboard navigation skipping disabled tabs", async () => {
    const user = userEvent.setup();

    function ControlledTabs() {
      const [value, setValue] = useState("login");
      return (
        <Tabs
          aria-label="Account sections"
          value={value}
          onValueChange={setValue}
          items={[
            { id: "login", label: "Sign in" },
            { id: "disabled", label: "Locked", disabled: true },
            { id: "register", label: "Create account" },
            { id: "help", label: "Help" },
          ]}
        />
      );
    }

    render(<ControlledTabs />);

    const signIn = screen.getByRole("tab", { name: "Sign in" });
    const register = screen.getByRole("tab", { name: "Create account" });
    const help = screen.getByRole("tab", { name: "Help" });

    signIn.focus();
    expect(signIn).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{ArrowRight}");
    expect(register).toHaveFocus();
    expect(register).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{End}");
    expect(help).toHaveFocus();
    expect(help).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{Home}");
    expect(signIn).toHaveFocus();
    expect(signIn).toHaveAttribute("aria-selected", "true");

    await user.keyboard("{ArrowLeft}");
    expect(help).toHaveFocus();
    expect(help).toHaveAttribute("aria-selected", "true");
  });
});

describe("Chip", () => {
  it("calls onRemove when the remove button is clicked", async () => {
    const user = userEvent.setup();
    const onRemove = vi.fn();

    render(<Chip onRemove={onRemove}>No onion</Chip>);

    const removeBtn = screen.getByRole("button", { name: "Remove No onion" });
    await user.click(removeBtn);
    expect(onRemove).toHaveBeenCalledTimes(1);
  });
});

describe("Select", () => {
  it("associates Field label, hint, and error with the native select", () => {
    render(
      <Field label="Spice level" hint="Choose default spice" error="Required">
        <Select defaultValue="medium">
          <option value="mild">Mild</option>
          <option value="medium">Medium</option>
        </Select>
      </Field>,
    );

    const select = screen.getByLabelText("Spice level");
    expect(select).toHaveAttribute("aria-invalid", "true");
    const describedBy = select.getAttribute("aria-describedby");
    expect(describedBy).toBeTruthy();
    const ids = describedBy!.split(" ");
    expect(document.getElementById(ids[0])).toHaveTextContent("Choose default spice");
    expect(document.getElementById(ids[1])).toHaveTextContent("Required");
  });
});

describe("QtyStepper", () => {
  it("disables minus and plus buttons by default when read-only", () => {
    render(<QtyStepper qty={2} itemName="Masala dosa" />);

    expect(
      screen.getByRole("button", { name: "Decrease Masala dosa quantity" }),
    ).toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Increase Masala dosa quantity" }),
    ).toBeDisabled();
    expect(screen.getByText("2")).toBeInTheDocument();
  });

  it("calls onChangeQty when interactive", async () => {
    const user = userEvent.setup();
    const onChangeQty = vi.fn();
    render(<QtyStepper qty={2} itemName="Masala dosa" onChangeQty={onChangeQty} />);

    await user.click(
      screen.getByRole("button", { name: "Increase Masala dosa quantity" }),
    );
    expect(onChangeQty).toHaveBeenCalledWith(3);
  });
});

describe("BrandMark", () => {
  it("renders static mark by default without animate-dance", () => {
    const { container } = render(<BrandMark />);
    const svg = container.querySelector("svg");
    expect(svg).toBeInTheDocument();
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).not.toHaveClass("motion-safe:animate-dance");
    expect(svg).not.toHaveClass("animate-dance");
    const wordmark = screen.getByText(
      (_, el) =>
        el?.tagName === "SPAN" &&
        el.classList.contains("font-semibold") &&
        el.textContent === "Speak2Eat",
    );
    expect(wordmark).not.toHaveClass("motion-safe:animate-dance");
    expect(screen.getByText("Eat")).toHaveClass("text-accent");
  });

  it("animates the aria-hidden SVG and wordmark when animated is true", () => {
    const { container } = render(<BrandMark animated />);
    const svg = container.querySelector("svg");
    const wordmark = screen.getByText(
      (_, el) =>
        el?.tagName === "SPAN" &&
        el.classList.contains("font-semibold") &&
        el.textContent === "Speak2Eat",
    );

    expect(svg).toBeInTheDocument();
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveClass("motion-safe:animate-dance", "origin-bottom");

    expect(wordmark).toHaveClass("motion-safe:animate-dance");
  });
});

describe("ToastProvider", () => {
  it("shows and dismisses a toast notification", async () => {
    const user = userEvent.setup();
    function Trigger() {
      const { showToast } = useToast();
      return (
        <button type="button" onClick={() => showToast("Order confirmed.")}>
          Notify
        </button>
      );
    }

    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );

    await user.click(screen.getByRole("button", { name: "Notify" }));
    expect(screen.getByRole("status")).toHaveTextContent("Order confirmed.");

    await user.click(screen.getByRole("button", { name: "Dismiss notification" }));
    await waitFor(() => {
      expect(screen.queryByRole("status")).not.toBeInTheDocument();
    });
  });

  it("gives the dismiss button a 44px hit-area pseudo-element while staying visually 32px", async () => {
    const user = userEvent.setup();
    function Trigger() {
      const { showToast } = useToast();
      return (
        <button type="button" onClick={() => showToast("Saved.")}>
          Notify
        </button>
      );
    }

    render(
      <ToastProvider>
        <Trigger />
      </ToastProvider>,
    );

    await user.click(screen.getByRole("button", { name: "Notify" }));
    const dismiss = screen.getByRole("button", { name: "Dismiss notification" });
    expect(dismiss).toHaveClass(
      "relative",
      "h-8",
      "w-8",
      "before:h-11",
      "before:w-11",
    );
  });
});

describe("Hit-area 44px primitives", () => {
  it("gives Chip remove button a 44px hit area while keeping 36px visual size", () => {
    render(
      <Chip onSelect={() => {}} onRemove={() => {}}>
        South Indian
      </Chip>,
    );
    const selectBtn = screen.getByRole("button", { name: "South Indian" });
    const removeBtn = screen.getByRole("button", { name: "Remove South Indian" });
    expect(selectBtn).toHaveClass("min-h-[calc(2.75rem-2px)]", "before:h-11");
    expect(removeBtn).toHaveClass(
      "relative",
      "h-9",
      "w-9",
      "before:h-11",
      "before:w-9",
    );
  });

  it("gives QtyStepper buttons a 44px hit area while keeping 36px visual size", () => {
    render(<QtyStepper qty={2} itemName="Idli" onChangeQty={() => {}} />);
    const dec = screen.getByRole("button", { name: "Decrease Idli quantity" });
    const inc = screen.getByRole("button", { name: "Increase Idli quantity" });
    for (const btn of [dec, inc]) {
      expect(btn).toHaveClass(
        "relative",
        "h-9",
        "w-9",
        "before:h-11",
        "before:w-11",
      );
    }
  });
});
