import type { ReactNode } from "react";
import { Skeleton } from "./ui";
import { useCurrentUser } from "../hooks/useAuth";
import { LoginPage } from "../pages/LoginPage";

export interface RequireAuthProps {
  children: ReactNode;
}

export function RequireAuth({ children }: RequireAuthProps) {
  const { data: user, isPending } = useCurrentUser();

  if (isPending) {
    return (
      <main className="min-h-screen bg-bg text-ink flex items-center justify-center px-4">
        <div className="w-full max-w-md space-y-3">
          <Skeleton label="Checking session" className="h-8 w-40" />
          <Skeleton className="h-48 w-full rounded-panel" />
        </div>
      </main>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  return <>{children}</>;
}
