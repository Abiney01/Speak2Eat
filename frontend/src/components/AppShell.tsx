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
  wide?: boolean;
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
  wide = false,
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
        wide={wide}
        showInsight={showInsight}
        insightCards={insightCards}
        insightLoading={insightLoading}
        insightError={insightError}
      />
      <main
        className={[
          "mx-auto flex w-full flex-1 flex-col gap-8 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))]",
          wide
            ? "max-w-page px-4 sm:px-8 lg:w-[85%] lg:max-w-none lg:px-0"
            : "max-w-page px-4 sm:px-8",
        ].join(" ")}
      >
        {children}
      </main>
      {footer && (
        <footer
          className={[
            "mx-auto w-full pb-[max(1.5rem,env(safe-area-inset-bottom))]",
            wide
              ? "max-w-page px-4 sm:px-8 lg:w-[85%] lg:max-w-none lg:px-0"
              : "max-w-page px-4 sm:px-8",
          ].join(" ")}
        >
          {footer}
        </footer>
      )}
    </div>
  );
}
