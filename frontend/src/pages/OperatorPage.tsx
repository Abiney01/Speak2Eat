import { useRef, useState, type KeyboardEvent } from "react";
import type { OperatorProvider } from "../api";
import { ConnectStep } from "../components/ConnectStep";
import { OperatorCard } from "../components/OperatorCard";
import {
  Banner,
  Button,
  Icon,
  PageHeader,
  Skeleton,
  useToast,
} from "../components/ui";
import {
  useConnectOperator,
  useDisconnectOperator,
  useOperator,
} from "../hooks/useOperators";

interface OperatorPageProps {
  onContinue: () => void;
  onBack?: () => void;
}

export function OperatorPage({ onContinue, onBack }: OperatorPageProps) {
  const { showToast } = useToast();
  const {
    operators,
    selectedOperator,
    isLoading,
    error,
    refetch,
    selectOperator,
  } = useOperator();
  const connectMutation = useConnectOperator();
  const disconnectMutation = useDisconnectOperator();

  const [chosenProvider, setChosenProvider] = useState<OperatorProvider | null>(
    null,
  );
  const [connectingProvider, setConnectingProvider] =
    useState<OperatorProvider | null>(null);
  const [connectError, setConnectError] = useState<string | null>(null);
  const [disconnectError, setDisconnectError] = useState<string | null>(null);
  const [disconnectingProvider, setDisconnectingProvider] =
    useState<OperatorProvider | null>(null);
  const cardRefs = useRef<Array<HTMLDivElement | null>>([]);

  const activeProvider =
    chosenProvider ??
    selectedOperator?.provider ??
    operators[0]?.provider ??
    null;

  const activeOperator =
    operators.find((op) => op.provider === activeProvider) ?? null;

  const activeConnectOperator =
    operators.find((op) => op.provider === connectingProvider) ?? null;

  const handleOpenConnect = (provider: OperatorProvider) => {
    setConnectError(null);
    setDisconnectError(null);
    setConnectingProvider(provider);
  };

  const handleCloseConnect = () => {
    if (connectMutation.isPending) return;
    setConnectingProvider(null);
    setConnectError(null);
  };

  const handleConnectSubmit = async (
    provider: OperatorProvider,
    credential: string,
  ) => {
    setConnectError(null);
    try {
      const updated = await connectMutation.mutateAsync({
        provider,
        credential,
      });
      selectOperator(updated.provider);
      setConnectingProvider(null);
      showToast(`Connected to ${updated.label}.`);
      onContinue();
    } catch (err) {
      setConnectError(
        err instanceof Error
          ? err.message
          : "Unable to connect operator. Try again.",
      );
    }
  };

  const handlePrimaryAction = () => {
    if (!activeOperator) return;
    setDisconnectError(null);
    if (activeOperator.connected) {
      selectOperator(activeOperator.provider);
      onContinue();
    } else {
      handleOpenConnect(activeOperator.provider);
    }
  };

  const handleDisconnect = async (provider: OperatorProvider) => {
    setDisconnectError(null);
    setDisconnectingProvider(provider);
    try {
      await disconnectMutation.mutateAsync(provider);
      showToast("Operator disconnected.");
    } catch (err) {
      setDisconnectError(
        err instanceof Error
          ? err.message
          : "Unable to disconnect operator. Try again.",
      );
    } finally {
      setDisconnectingProvider(null);
    }
  };

  const handleRadioKeyDown = (
    event: KeyboardEvent<HTMLDivElement>,
    index: number,
  ) => {
    if (operators.length === 0) return;
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      nextIndex = (index + 1) % operators.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      nextIndex = (index - 1 + operators.length) % operators.length;
    }
    if (nextIndex === null) return;
    event.preventDefault();
    setChosenProvider(operators[nextIndex].provider);
    cardRefs.current[nextIndex]?.focus();
  };

  return (
    <div className="min-h-screen overflow-x-clip bg-bg text-ink">
      <div className="mx-auto flex max-w-page flex-col gap-8 px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-3 sm:px-8">
        <PageHeader onBack={onBack} backLabel="Back to session" />

        <main className="mx-auto flex w-full max-w-2xl flex-col gap-6">
          <section className="flex flex-col gap-1.5">
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              Choose an operator
            </h1>
            <p className="text-base text-ink-soft">
              Practice ordering with a food delivery platform.
            </p>
          </section>

          {disconnectError && <Banner variant="alert">{disconnectError}</Banner>}

          {isLoading ? (
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <Skeleton label="Loading food apps" className="h-36 rounded-panel" />
              <Skeleton className="h-36 rounded-panel" />
            </div>
          ) : error ? (
            <Banner
              variant="alert"
              action={
                <Button variant="secondary" size="sm" onClick={() => void refetch()}>
                  Retry
                </Button>
              }
            >
              {error instanceof Error
                ? error.message
                : "Unable to load food apps."}
            </Banner>
          ) : (
            <>
              <div
                role="radiogroup"
                aria-label="Choose an operator"
                className="grid grid-cols-1 gap-4 sm:grid-cols-2"
              >
                {operators.map((op, index) => (
                  <OperatorCard
                    key={op.provider}
                    operator={op}
                    isSelected={activeProvider === op.provider}
                    isFocused={activeProvider === op.provider}
                    isDisconnecting={disconnectingProvider === op.provider}
                    onChoose={setChosenProvider}
                    onDisconnect={(provider) => void handleDisconnect(provider)}
                    onKeyDown={(e) => handleRadioKeyDown(e, index)}
                    cardRef={(el) => {
                      cardRefs.current[index] = el;
                    }}
                  />
                ))}
              </div>

              <Banner
                variant="info"
                title="Practice mode"
                icon={
                  <Icon size="sm">
                    <svg viewBox="0 0 20 20" fill="none">
                      <circle
                        cx="10"
                        cy="10"
                        r="7"
                        stroke="currentColor"
                        strokeWidth="1.6"
                      />
                      <path
                        d="M10 9v4.5M10 6.75h.01"
                        stroke="currentColor"
                        strokeWidth="1.75"
                        strokeLinecap="round"
                      />
                    </svg>
                  </Icon>
                }
              >
                You can try the full ordering flow with sample menu and orders.
              </Banner>

              {activeOperator && (
                <Button
                  variant="primary"
                  size="lg"
                  onClick={handlePrimaryAction}
                  disabled={disconnectingProvider === activeOperator.provider}
                  className="w-full"
                >
                  {activeOperator.connected
                    ? `Continue with ${activeOperator.label}`
                    : `Connect to ${activeOperator.label}`}
                </Button>
              )}
            </>
          )}
        </main>

        <ConnectStep
          operator={activeConnectOperator}
          open={activeConnectOperator !== null}
          isLoading={connectMutation.isPending}
          error={connectError}
          onClose={handleCloseConnect}
          onSubmit={handleConnectSubmit}
        />
      </div>
    </div>
  );
}
