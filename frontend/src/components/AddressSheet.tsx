import { useState, type FormEvent } from "react";
import type { DeliveryAddress } from "../api";
import {
  useAddresses,
  useCreateAddress,
  useProfile,
  useSetDefaultAddress,
  useUpdateProfile,
} from "../hooks/useProfile";
import { Badge, Banner, Button, Field, Sheet, TextInput, useToast } from "./ui";

const PINCODE_RE = /^[1-9][0-9]{5}$/;

function getFirstName(fullName: string | null | undefined): string {
  if (!fullName) return "";
  return fullName.trim().split(/\s+/)[0] ?? "";
}

export interface AddressSheetProps {
  open: boolean;
  onClose: () => void;
}

export function AddressSheet({ open, onClose }: AddressSheetProps) {
  const { showToast } = useToast();
  const { data: profile } = useProfile();
  const { data: addresses = [] } = useAddresses();
  const updateProfileMutation = useUpdateProfile();
  const createAddressMutation = useCreateAddress();
  const setDefaultMutation = useSetDefaultAddress();

  const firstName = getFirstName(profile?.name);
  const defaultAddress: DeliveryAddress | null =
    addresses.find((addr) => addr.is_default) ?? addresses[0] ?? null;
  const needsSetup = !firstName || !defaultAddress;
  const needsName = !firstName;

  const [showAddForm, setShowAddForm] = useState(false);
  const [nameInput, setNameInput] = useState("");
  const [labelInput, setLabelInput] = useState("Home");
  const [line1Input, setLine1Input] = useState("");
  const [line2Input, setLine2Input] = useState("");
  const [cityInput, setCityInput] = useState("");
  const [pincodeInput, setPincodeInput] = useState("");
  const [formError, setFormError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [pendingDefaultId, setPendingDefaultId] = useState<number | null>(null);

  const isSubmitting =
    updateProfileMutation.isPending || createAddressMutation.isPending;

  const isFormVisible = showAddForm || needsSetup;

  const handleClose = () => {
    if (isSubmitting) return;
    setShowAddForm(false);
    setFormError(null);
    setActionError(null);
    onClose();
  };

  const handleUseAddress = async (addressId: number) => {
    setActionError(null);
    setPendingDefaultId(addressId);
    try {
      await setDefaultMutation.mutateAsync(addressId);
      showToast("Default address updated.");
      handleClose();
    } catch (err) {
      setActionError(
        err instanceof Error ? err.message : "Unable to switch address.",
      );
    } finally {
      setPendingDefaultId(null);
    }
  };

  const handleAddSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    setFormError(null);

    const trimmedName = (nameInput || profile?.name || "").trim();
    const trimmedLabel = labelInput.trim();
    const trimmedLine1 = line1Input.trim();
    const trimmedLine2 = line2Input.trim();
    const trimmedCity = cityInput.trim();
    const trimmedPincode = pincodeInput.trim();

    if (needsName && !trimmedName) {
      setFormError("Enter your name so we know who to deliver to.");
      return;
    }
    if (!trimmedLabel || !trimmedLine1 || !trimmedCity) {
      setFormError("Label, address line 1, and city are required.");
      return;
    }
    if (!PINCODE_RE.test(trimmedPincode)) {
      setFormError("Enter a valid 6-digit Indian pincode.");
      return;
    }

    try {
      if (needsName) {
        await updateProfileMutation.mutateAsync({ name: trimmedName });
      }
      await createAddressMutation.mutateAsync({
        label: trimmedLabel,
        line1: trimmedLine1,
        line2: trimmedLine2 || null,
        city: trimmedCity,
        pincode: trimmedPincode,
        is_default: true,
      });
      showToast("Delivery address added.");
      setNameInput("");
      setLabelInput("Home");
      setLine1Input("");
      setLine2Input("");
      setCityInput("");
      setPincodeInput("");
      setShowAddForm(false);
      onClose();
    } catch (err) {
      setFormError(
        err instanceof Error ? err.message : "Unable to save delivery address.",
      );
    }
  };

  return (
    <Sheet
      open={open}
      onClose={handleClose}
      title={isFormVisible ? "Add address" : "Delivery addresses"}
    >
      <div className="flex flex-col gap-4">
        {actionError && <Banner variant="alert">{actionError}</Banner>}

        {!isFormVisible && (
          <>
            {addresses.length > 0 ? (
              <ul className="flex max-h-64 flex-col gap-2 overflow-y-auto pr-1">
                {addresses.map((addr) => (
                  <li
                    key={addr.id}
                    className="flex items-start justify-between gap-3 rounded-field border border-line bg-bg p-3"
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="text-sm font-semibold text-ink">
                          {addr.label}
                        </span>
                        {addr.is_default && (
                          <Badge variant="neutral">Default</Badge>
                        )}
                      </div>
                      <p className="mt-1 break-words text-sm text-ink-soft">
                        {[addr.line1, addr.line2, addr.city, addr.pincode]
                          .filter(Boolean)
                          .join(", ")}
                      </p>
                    </div>
                    <Button
                      variant={addr.is_default ? "ghost" : "secondary"}
                      size="sm"
                      disabled={
                        addr.is_default || pendingDefaultId === addr.id
                      }
                      loading={pendingDefaultId === addr.id}
                      onClick={() => void handleUseAddress(addr.id)}
                    >
                      {addr.is_default ? "Using" : "Use this"}
                    </Button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-ink-soft">No saved addresses yet.</p>
            )}

            <Button
              variant="primary"
              size="md"
              onClick={() => {
                setFormError(null);
                setShowAddForm(true);
              }}
            >
              Add address
            </Button>
          </>
        )}

        {isFormVisible && (
          <form
            onSubmit={(e) => void handleAddSubmit(e)}
            className="flex flex-col gap-3"
          >
            {formError && <Banner variant="alert">{formError}</Banner>}

            {needsName && (
              <Field label="Your name">
                <TextInput
                  required
                  placeholder="e.g. Asha"
                  value={nameInput}
                  onChange={(e) => setNameInput(e.target.value)}
                />
              </Field>
            )}

            <Field label="Label">
              <TextInput
                required
                placeholder="Home, Work"
                value={labelInput}
                onChange={(e) => setLabelInput(e.target.value)}
              />
            </Field>

            <Field label="Address line 1">
              <TextInput
                required
                placeholder="Flat, building, street"
                value={line1Input}
                onChange={(e) => setLine1Input(e.target.value)}
              />
            </Field>

            <Field label="Address line 2" hint="Optional">
              <TextInput
                placeholder="Landmark, area"
                value={line2Input}
                onChange={(e) => setLine2Input(e.target.value)}
              />
            </Field>

            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              <Field label="City">
                <TextInput
                  required
                  placeholder="Bengaluru"
                  value={cityInput}
                  onChange={(e) => setCityInput(e.target.value)}
                />
              </Field>

              <Field label="Pincode">
                <TextInput
                  required
                  inputMode="numeric"
                  maxLength={6}
                  placeholder="560001"
                  value={pincodeInput}
                  onChange={(e) => setPincodeInput(e.target.value)}
                />
              </Field>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
              {!needsSetup && (
                <Button
                  variant="ghost"
                  size="md"
                  disabled={isSubmitting}
                  onClick={() => {
                    setFormError(null);
                    setShowAddForm(false);
                  }}
                >
                  Back
                </Button>
              )}
              <Button type="submit" variant="primary" loading={isSubmitting}>
                Save address
              </Button>
            </div>
          </form>
        )}
      </div>
    </Sheet>
  );
}
