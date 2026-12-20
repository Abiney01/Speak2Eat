import { useState } from "react";
import type { DeliveryAddress } from "../api";
import { useAddresses } from "../hooks/useProfile";
import { AddressSheet } from "./AddressSheet";
import { ChevronDownIcon, Icon, MapPinIcon } from "./ui";

function formatAddressLine(address: DeliveryAddress): string {
  const label = address.label?.trim();
  const line1 = address.line1?.trim();
  const city = address.city?.trim();
  const location = [line1, city].filter(Boolean).join(", ");
  if (label && location) {
    return `${label} · ${location}`;
  }
  return label || location;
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
    ? "Loading address"
    : defaultAddress
      ? formatAddressLine(defaultAddress)
      : "Add delivery address";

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
        className="inline-flex min-h-12 w-full max-w-full min-w-0 cursor-pointer items-center gap-3 rounded-pill border border-tint-strong bg-tint py-1.5 pr-2 pl-3.5 text-left transition-colors motion-reduce:transition-none hover:bg-tint-strong/60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink sm:w-auto sm:min-w-64 sm:max-w-md"
      >
        <Icon size="md" className="text-accent">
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
        <span
          aria-hidden="true"
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-pill bg-surface text-ink"
        >
          <ChevronDownIcon
            strokeWidth="1.6"
            className={`h-5 w-5 transition-transform duration-(--dur-fast) motion-reduce:transition-none ${open ? "rotate-180" : ""}`}
          />
        </span>
      </button>

      <AddressSheet open={open} onClose={() => setOpen(false)} />
    </>
  );
}
