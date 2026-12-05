import { useCallback, useState } from "react";
import { AddressChip } from "./components/AddressChip";
import { AppShell } from "./components/AppShell";
import { UserMenu } from "./components/UserMenu";
import { VoicePanel } from "./components/VoicePanel";
import { Badge, Banner, Skeleton } from "./components/ui";
import {
  useCurrentUser,
  useDeleteAccount,
  useLogout,
} from "./hooks/useAuth";
import { useOperator } from "./hooks/useOperators";
import { useProfile } from "./hooks/useProfile";
import {
  VoiceSessionProvider,
  useVoiceSession,
} from "./hooks/useVoiceSession";
import { OperatorPage } from "./pages/OperatorPage";

function HomeSessionView({
  onSwitchOperator,
}: {
  onSwitchOperator: () => void;
}) {
  const { data: user } = useCurrentUser();
  const { data: profile } = useProfile();
  const { selectedOperator } = useOperator();
  const logoutMutation = useLogout();
  const deleteAccountMutation = useDeleteAccount();
  const { disconnect } = useVoiceSession();

  const handleLogout = useCallback(async () => {
    disconnect();
    await logoutMutation.mutateAsync();
  }, [disconnect, logoutMutation]);

  const handleDeleteAccount = useCallback(
    async (password: string) => {
      await deleteAccountMutation.mutateAsync(password);
      disconnect();
    },
    [deleteAccountMutation, disconnect],
  );

  const practiceBanner = (
    <div className="mx-auto max-w-page px-4 pt-3 sm:px-8">
      <Banner variant="alert">
        Practice mode. Orders are not sent to Swiggy.
      </Banner>
    </div>
  );

  const headerRight =
    user && selectedOperator ? (
      <>
        <Badge variant="neutral">{selectedOperator.label}</Badge>
        <UserMenu
          displayName={profile?.name ?? user.email}
          email={user.email}
          onSwitchOperator={onSwitchOperator}
          onLogout={() => void handleLogout()}
          onDeleteAccount={handleDeleteAccount}
          isDeleting={deleteAccountMutation.isPending}
        />
      </>
    ) : (
      <span className="text-sm text-ink-soft">Voice preview</span>
    );

  return (
    <AppShell
      banner={practiceBanner}
      center={user ? <AddressChip /> : undefined}
      right={headerRight}
    >
      <VoicePanel
        footer={
          <p className="max-w-md text-center text-sm text-ink-soft">
            Privacy notice: hosted speech-to-text sends your voice to OpenAI
            during a session. Speak2Eat stores your account email, preferences,
            and orders until you delete them (transcripts are not stored by
            default). Use &ldquo;Delete my data&rdquo; above to erase all
            stored data at any time.
          </p>
        }
      />
    </AppShell>
  );
}

export function App() {
  useCurrentUser();
  useProfile();
  const { selectedOperator, isLoading: isOperatorLoading } = useOperator();
  const [showOperatorPicker, setShowOperatorPicker] = useState(false);

  if (isOperatorLoading) {
    return (
      <main className="min-h-screen bg-bg text-ink flex items-center justify-center px-4">
        <div className="w-full max-w-md space-y-3">
          <Skeleton label="Loading food apps" className="h-8 w-44" />
          <Skeleton className="h-44 w-full rounded-panel" />
        </div>
      </main>
    );
  }

  if (!selectedOperator || showOperatorPicker) {
    return (
      <OperatorPage
        onContinue={() => setShowOperatorPicker(false)}
        onBack={selectedOperator ? () => setShowOperatorPicker(false) : undefined}
      />
    );
  }

  return (
    <VoiceSessionProvider>
      <HomeSessionView
        onSwitchOperator={() => setShowOperatorPicker(true)}
      />
    </VoiceSessionProvider>
  );
}

export default App;
