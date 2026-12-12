import { useState } from "react";
import type { DeliveryAddress } from "../api";
import { useAddresses, useProfile } from "../hooks/useProfile";
import { AddressSheet } from "./AddressSheet";
import { Icon } from "./ui";

function getFirstName(fullName: string | null | undefined): string {
  if (!fullName) return "";
  return fullName.trim().split(/\s+/)[0] ?? "";
}

function formatAddressLine(address: DeliveryAddress): string {
  const area = address.line2?.trim() || address.line1?.trim();
  const location = [area, address.city].filter(Boolean).join(", ");
  if (address.label && location) {
    return `${address.label} · ${location}`;
  }
  return address.label || location;
}

export function AddressChip() {
  const { data: profile } = useProfile();
  const { data: addresses = [], isLoading } = useAddresses();
  const [open, setOpen] = useState(false);

  const firstName = getFirstName(profile?.name);
  const defaultAddress =
    addresses.find((addr) => addr.is_default) ?? addresses[0] ?? null;
  const needsSetup = !firstName || !defaultAddress;

  const chipText = isLoading
    ? "Loading address"
    : needsSetup
      ? "Add delivery address"
      : formatAddressLine(defaultAddress);

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        aria-label={
          needsSetup
            ? "Add delivery address"
            : `Delivery address: ${formatAddressLine(defaultAddress)}`
        }
        className="inline-flex min-h-11 w-full max-w-full min-w-0 cursor-pointer items-center justify-center gap-2 rounded-pill border border-line bg-surface px-4 text-sm font-medium text-ink shadow-card transition-colors hover:bg-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink sm:w-auto sm:max-w-md"
      >
        <Icon size="sm" className="text-ink-soft">
          <svg viewBox="0 0 20 20" fill="none">
            <path
              d="M10 17.5s5-4.5 5-8.75a5 5 0 1 0-10 0C5 13 10 17.5 10 17.5Z"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinejoin="round"
            />
            <circle
              cx="10"
              cy="8.75"
              r="1.75"
              stroke="currentColor"
              strokeWidth="1.6"
            />
          </svg>
        </Icon>
        <span className="truncate">{chipText}</span>
        <Icon size="sm" className="text-ink-soft">
          <svg viewBox="0 0 20 20" fill="none">
            <path
              d="m5.5 7.75 4.5 4.5 4.5-4.5"
              stroke="currentColor"
              strokeWidth="1.6"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </Icon>
      </button>

      <AddressSheet open={open} onClose={() => setOpen(false)} />
    </>
  );
}
