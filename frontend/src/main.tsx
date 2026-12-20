import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode, Suspense, lazy } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import { App } from "./App.tsx";
import { RequireAuth } from "./components/RequireAuth.tsx";
import { ToastProvider } from "./components/ui";

const queryClient = new QueryClient();

const KitPage = import.meta.env.DEV
  ? lazy(() =>
      import("./pages/KitPage.tsx").then((m) => ({ default: m.KitPage })),
    )
  : null;

const isKitRoute =
  import.meta.env.DEV && window.location.pathname === "/_kit";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <ToastProvider>
        {isKitRoute && KitPage ? (
          <Suspense fallback={null}>
            <KitPage />
          </Suspense>
        ) : (
          <RequireAuth>
            <App />
          </RequireAuth>
        )}
      </ToastProvider>
    </QueryClientProvider>
  </StrictMode>,
);
