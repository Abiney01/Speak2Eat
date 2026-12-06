import { AppShell } from "../components/AppShell";
import { OrderHistoryList } from "../components/OrderHistoryList";
import { PracticeBanner } from "../components/PracticeBanner";
import { Button } from "../components/ui";

interface HistoryPageProps {
  headerRight?: React.ReactNode;
  onBackToVoice: () => void;
}

export function HistoryPage({ headerRight, onBackToVoice }: HistoryPageProps) {
  return (
    <AppShell banner={<PracticeBanner />} right={headerRight}>
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-6">
        <div className="flex items-center justify-between gap-4">
          <h1 className="text-3xl font-semibold tracking-tight text-ink">
            Order history
          </h1>
          <Button
            variant="secondary"
            size="sm"
            onClick={onBackToVoice}
            className="min-h-11"
          >
            Back to voice
          </Button>
        </div>
        <OrderHistoryList onNavigateHome={onBackToVoice} showHeading={false} />
      </div>
    </AppShell>
  );
}
