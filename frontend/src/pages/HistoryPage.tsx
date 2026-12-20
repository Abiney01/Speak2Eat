import type { ReactNode } from "react";
import { OrderHistoryList } from "../components/OrderHistoryList";
import { PracticeBanner } from "../components/PracticeBanner";
import { PageHeader, Panel } from "../components/ui";

interface HistoryPageProps {
  right?: ReactNode;
  onBack: () => void;
  highlightNewest?: boolean;
  previousTopOrderId?: number | null;
  wasEmptyBefore?: boolean;
  onClearHighlight?: () => void;
}

export function HistoryPage({
  right,
  onBack,
  highlightNewest,
  previousTopOrderId,
  wasEmptyBefore,
  onClearHighlight,
}: HistoryPageProps) {
  return (
    <div className="min-h-screen overflow-x-clip bg-bg text-ink">
      <PracticeBanner />

        <div className="mx-auto flex max-w-page flex-col gap-6 px-4 pb-[calc(2rem+env(safe-area-inset-bottom))] pt-3 sm:px-8">
          <PageHeader
            onBack={onBack}
            backLabel="Back to home"
            right={right}
          />

          <main className="mx-auto flex w-full max-w-2xl flex-col gap-6">
            <div className="space-y-1">
              <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
                Order history
              </h1>
              <p className="text-sm text-ink-soft">
                Your past orders, including practice orders.
              </p>
            </div>

            <Panel>
              <OrderHistoryList
                hideHeader
                onNavigateHome={onBack}
                highlightNewest={highlightNewest}
                previousTopOrderId={previousTopOrderId}
                wasEmptyBefore={wasEmptyBefore}
                onClearHighlight={onClearHighlight}
              />
            </Panel>
          </main>
        </div>
    </div>
  );
}
