import type { ReactNode } from "react";
import { TopBar } from "./TopBar";

interface AppShellProps {
  center?: ReactNode;
  right?: ReactNode;
  banner?: ReactNode;
  onLogoClick?: () => void;
  children: ReactNode;
}

export function AppShell({
  center,
  right,
  banner,
  onLogoClick,
  children,
}: AppShellProps) {
  return (
    <div className="min-h-screen overflow-x-clip bg-bg text-ink">
      {banner}
      <TopBar center={center} right={right} onLogoClick={onLogoClick} />
      <main className="mx-auto flex max-w-page flex-col gap-8 px-4 py-6 pb-[calc(1.5rem+env(safe-area-inset-bottom))] sm:px-8">
        {children}
      </main>
    </div>
  );
}
