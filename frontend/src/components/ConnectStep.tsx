import { useState, type FormEvent } from "react";
import type { OperatorProvider, OperatorStatus } from "../api";
import { Banner, Button, Field, Sheet, TextInput } from "./ui";

export interface ConnectStepProps {
  operator: OperatorStatus | null;
  open: boolean;
  isLoading: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (provider: OperatorProvider, credential: string) => Promise<void> | void;
}

function getAccessCopy(provider: OperatorProvider): string {
  if (provider === "SWIGGY") {
    return "Connecting will sign you in with Swiggy and place orders as you.";
  }
  return "Practice mode only. This saves a mock session locally and does not connect to a real Zomato account.";
}

interface ConnectStepFormProps {
  operator: OperatorStatus;
  isLoading: boolean;
  error: string | null;
  onClose: () => void;
  onSubmit: (provider: OperatorProvider, credential: string) => Promise<void> | void;
}

function ConnectStepForm({
  operator,
  isLoading,
  error,
  onClose,
  onSubmit,
}: ConnectStepFormProps) {
  const [credential, setCredential] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = credential.trim();
    if (!trimmed) {
      setValidationError("Enter a mock credential to continue.");
      return;
    }
    setValidationError(null);
    await onSubmit(operator.provider, trimmed);
  };

  return (
    <form onSubmit={handleSubmit} className="flex flex-col gap-4" noValidate>
      <p className="text-base text-ink">{getAccessCopy(operator.provider)}</p>

      {error && <Banner variant="alert">{error}</Banner>}

      <Field
        label="Mock credential"
        hint="Enter any practice token or label to simulate connecting."
        error={validationError ?? undefined}
      >
        <TextInput
          name="credential"
          type="text"
          value={credential}
          onChange={(event) => setCredential(event.target.value)}
          placeholder="e.g. practice-token"
          autoComplete="off"
          disabled={isLoading}
        />
      </Field>

      <div className="flex flex-wrap items-center justify-end gap-3 pt-2">
        <Button
          type="button"
          variant="ghost"
          disabled={isLoading}
          onClick={onClose}
        >
          Cancel
        </Button>
        <Button type="submit" variant="primary" loading={isLoading}>
          Connect
        </Button>
      </div>
    </form>
  );
}

export function ConnectStep({
  operator,
  open,
  isLoading,
  error,
  onClose,
  onSubmit,
}: ConnectStepProps) {
  if (!operator) {
    return null;
  }

  return (
    <Sheet
      open={open}
      onClose={isLoading ? () => {} : onClose}
      title={`Connect ${operator.label}`}
    >
      {open && (
        <ConnectStepForm
          key={operator.provider}
          operator={operator}
          isLoading={isLoading}
          error={error}
          onClose={onClose}
          onSubmit={onSubmit}
        />
      )}
    </Sheet>
  );
}
