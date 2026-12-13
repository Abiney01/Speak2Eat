import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type ToastVariant = "info" | "alert";

export interface ToastItem {
  id: number;
  message: string;
  variant: ToastVariant;
  exiting?: boolean;
}

interface ToastContextValue {
  showToast: (message: string, variant?: ToastVariant) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const AUTO_DISMISS_MS = 3500;
const EXIT_ANIMATION_MS = 220;

export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    return { showToast: () => {} };
  }
  return ctx;
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextIdRef = useRef(1);
  const timersRef = useRef<Map<number, number>>(new Map());

  const removeToast = useCallback((id: number) => {
    const timer = timersRef.current.get(id);
    if (timer !== undefined) {
      window.clearTimeout(timer);
      timersRef.current.delete(id);
    }
    setToasts((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const dismissToast = useCallback(
    (id: number) => {
      const timer = timersRef.current.get(id);
      if (timer !== undefined) {
        window.clearTimeout(timer);
      }
      setToasts((prev) =>
        prev.map((item) => (item.id === id ? { ...item, exiting: true } : item)),
      );
      const exitTimer = window.setTimeout(() => {
        removeToast(id);
      }, EXIT_ANIMATION_MS);
      timersRef.current.set(id, exitTimer);
    },
    [removeToast],
  );

  const showToast = useCallback(
    (message: string, variant: ToastVariant = "info") => {
      const id = nextIdRef.current++;
      setToasts((prev) => [...prev.slice(-2), { id, message, variant }]);
      const timer = window.setTimeout(() => {
        dismissToast(id);
      }, AUTO_DISMISS_MS);
      timersRef.current.set(id, timer);
    },
    [dismissToast],
  );

  useEffect(() => {
    const timers = timersRef.current;
    return () => {
      for (const timer of timers.values()) {
        window.clearTimeout(timer);
      }
      timers.clear();
    };
  }, []);

  const contextValue = useMemo(() => ({ showToast }), [showToast]);

  return (
    <ToastContext.Provider value={contextValue}>
      {children}
      {toasts.length > 0 && (
        <div
          aria-live="polite"
          aria-atomic="false"
          className="pointer-events-none fixed top-[max(1.25rem,env(safe-area-inset-top))] right-4 z-[var(--z-sheet)] flex max-w-sm flex-col gap-2 sm:right-6"
        >
          {toasts.map((toast) => (
            <div
              key={toast.id}
              role={toast.variant === "alert" ? "alert" : "status"}
              className={[
                "pointer-events-auto flex items-center gap-3 rounded-panel border px-3.5 py-2.5 text-sm font-medium shadow-card",
                toast.exiting ? "motion-safe:animate-toast-out" : "motion-safe:animate-toast-in",
                toast.variant === "alert"
                  ? "border-alert bg-alert-soft text-alert"
                  : "border-tint-strong bg-surface text-ink",
              ].join(" ")}
            >
              <span
                aria-hidden="true"
                className={[
                  "inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-pill",
                  toast.variant === "alert"
                    ? "bg-alert/10 text-alert"
                    : "bg-tint text-accent",
                ].join(" ")}
              >
                {toast.variant === "alert" ? (
                  <svg viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5">
                    <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.5" />
                    <path
                      d="M8 5v3.5M8 11h.01"
                      stroke="currentColor"
                      strokeWidth="1.6"
                      strokeLinecap="round"
                    />
                  </svg>
                ) : (
                  <svg viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5">
                    <path
                      d="m3.5 8.5 3 3 6-6.5"
                      stroke="currentColor"
                      strokeWidth="1.7"
                      strokeLinecap="round"
                      strokeLinejoin="round"
                    />
                  </svg>
                )}
              </span>
              <span className="flex-1">{toast.message}</span>
              <button
                type="button"
                onClick={() => dismissToast(toast.id)}
                aria-label="Dismiss notification"
                className="inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-pill text-ink-soft transition-colors hover:bg-tint/60 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-line-strong"
              >
                <svg aria-hidden="true" viewBox="0 0 16 16" fill="none" className="h-3.5 w-3.5">
                  <path
                    d="M4 4l8 8M12 4l-8 8"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    strokeLinecap="round"
                  />
                </svg>
              </button>
            </div>
          ))}
        </div>
      )}
    </ToastContext.Provider>
  );
}
