import type { ReactNode } from "react";
import type { HeaderInsightCardData } from "../api";
import { TopBar } from "./TopBar";

interface AppShellProps {
  center?: ReactNode;
  right?: ReactNode;
  banner?: ReactNode;
  footer?: ReactNode;
  userName?: string | null;
  onLogoClick?: () => void;
  showInsight?: boolean;
  insightCards?: HeaderInsightCardData[];
  insightLoading?: boolean;
  insightError?: boolean;
  children: ReactNode;
}

export function AppShell({
  center,
  right,
  banner,
  footer,
  userName,
  onLogoClick,
  showInsight = false,
  insightCards,
  insightLoading = false,
  insightError = false,
  children,
}: AppShellProps) {
  return (
    <div className="flex min-h-screen flex-col overflow-x-clip bg-bg text-ink">
      {banner}
      <TopBar
        center={center}
        right={right}
        userName={userName}
        onLogoClick={onLogoClick}
        showInsight={showInsight}
        insightCards={insightCards}
        insightLoading={insightLoading}
        insightError={insightError}
      />
      <main className="mx-auto flex w-full max-w-page flex-1 flex-col gap-8 px-4 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8">
        {children}
      </main>
      {footer && (
        <footer className="mx-auto w-full max-w-page px-4 pb-[max(1.5rem,env(safe-area-inset-bottom))] sm:px-8">
          {footer}
        </footer>
      )}
    </div>
  );
}
