import { useState } from "react";
import type { DeliveryAddress } from "../api";
import { useAddresses } from "../hooks/useProfile";
import { AddressSheet } from "./AddressSheet";
import { ChevronDownIcon, Icon, MapPinIcon } from "./ui";

function formatAddressLabel(address: DeliveryAddress): string {
  const label = address.label?.trim();
  if (label) return label;
  const city = address.city?.trim();
  const line1 = address.line1?.trim();
  return city || line1 || "Address";
}

function formatAddressAriaLabel(address: DeliveryAddress): string {
  const parts = [address.label?.trim(), address.line1?.trim(), address.city?.trim()].filter(
    Boolean,
  );
  return parts.length > 0
    ? `Delivery address: ${parts.join(", ")}. Change`
    : "Add delivery address";
}

export function AddressChip() {
  const { data: addresses = [], isLoading } = useAddresses();
  const [open, setOpen] = useState(false);

  const defaultAddress =
    addresses.find((addr) => addr.is_default) ?? addresses[0] ?? null;

  const chipText = isLoading
    ? "Loading"
    : defaultAddress
      ? formatAddressLabel(defaultAddress)
      : "Add address";

  const ariaLabel = isLoading
    ? "Loading address"
    : defaultAddress
      ? formatAddressAriaLabel(defaultAddress)
      : "Add delivery address";

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-label={ariaLabel}
        className="inline-flex min-h-12 w-full max-w-full min-w-0 cursor-pointer items-center gap-2.5 rounded-pill border border-tint-strong bg-tint px-4 py-1.5 text-left transition-colors motion-reduce:transition-none hover:bg-tint-strong/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink sm:w-auto sm:max-w-48"
      >
        <Icon size="md" className="shrink-0 text-accent">
          <MapPinIcon />
        </Icon>
        <span className="min-w-0 flex-1">
          <span className="block text-xs leading-tight text-ink-soft">
            Delivering to
          </span>
          <span className="block truncate text-sm font-semibold leading-tight text-ink">
            {chipText}
          </span>
        </span>
        <ChevronDownIcon
          strokeWidth="1.8"
          className={`h-4 w-4 shrink-0 text-ink transition-transform duration-(--dur-fast) motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
        />
      </button>

      <AddressSheet open={open} onClose={() => setOpen(false)} />
    </>
  );
}
