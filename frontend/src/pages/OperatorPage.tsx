import { useState } from "react";
import type { OperatorProvider } from "../api";
import { ConnectStep } from "../components/ConnectStep";
import { OperatorCard } from "../components/OperatorCard";
import { Banner, Button, Skeleton } from "../components/ui";
import {
  useConnectOperator,
  useDisconnectOperator,
  useOperator,
} from "../hooks/useOperators";

export interface OperatorPageProps {
  onContinue: () => void;
  onBack?: () => void;
}

export function OperatorPage({ onContinue, onBack }: OperatorPageProps) {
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

  const [connectingProvider, setConnectingProvider] =
    useState<OperatorProvider | null>(null);
  const [connectError, setConnectError] = useState<string | null>(null);
  const [disconnectError, setDisconnectError] = useState<string | null>(null);
  const [disconnectingProvider, setDisconnectingProvider] =
    useState<OperatorProvider | null>(null);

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
      onContinue();
    } catch (err) {
      setConnectError(
        err instanceof Error
          ? err.message
          : "Unable to connect operator. Try again.",
      );
    }
  };

  const handleSelectConnected = (provider: OperatorProvider) => {
    setDisconnectError(null);
    selectOperator(provider);
    onContinue();
  };

  const handleDisconnect = async (provider: OperatorProvider) => {
    setDisconnectError(null);
    setDisconnectingProvider(provider);
    try {
      await disconnectMutation.mutateAsync(provider);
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

  return (
    <div className="min-h-screen bg-bg text-ink">
      <div className="bg-alert-soft px-4 py-2 text-center text-sm text-alert">
        Practice mode. Orders are not sent to Swiggy.
      </div>

      <main className="mx-auto flex max-w-[1120px] flex-col gap-8 px-4 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8">
        <header className="flex items-baseline justify-between gap-4">
          <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Speak2Eat
          </h1>
          {onBack && (
            <Button variant="ghost" size="sm" onClick={onBack}>
              Back to session
            </Button>
          )}
        </header>

        <section className="flex flex-col gap-2">
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">
            Choose your food app
          </h2>
          <p className="max-w-xl text-base text-ink-soft">
            Connect an app to browse menus and build your cart in practice mode.
          </p>
        </section>

        {disconnectError && <Banner variant="alert">{disconnectError}</Banner>}

        {isLoading ? (
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Skeleton label="Loading food apps" className="h-40 rounded-panel" />
            <Skeleton className="h-40 rounded-panel" />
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
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            {operators.map((op) => (
              <OperatorCard
                key={op.provider}
                operator={op}
                isSelected={selectedOperator?.provider === op.provider}
                isDisconnecting={disconnectingProvider === op.provider}
                onConnect={handleOpenConnect}
                onDisconnect={(provider) => void handleDisconnect(provider)}
                onSelect={handleSelectConnected}
              />
            ))}
          </div>
        )}

        <ConnectStep
          operator={activeConnectOperator}
          open={activeConnectOperator !== null}
          isLoading={connectMutation.isPending}
          error={connectError}
          onClose={handleCloseConnect}
          onSubmit={handleConnectSubmit}
        />
      </main>
    </div>
  );
}
