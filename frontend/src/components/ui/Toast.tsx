import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { ToastContext, type ToastItem, type ToastVariant } from "./toastContext";
import { AlertCircleIcon, CheckIcon, CloseIcon, InfoCircleIcon } from "./icons";

const AUTO_DISMISS_MS = 3500;
const EXIT_ANIMATION_MS = 220;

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
                  <AlertCircleIcon />
                ) : toast.variant === "success" ? (
                  <CheckIcon />
                ) : (
                  <InfoCircleIcon className="h-3.5 w-3.5" />
                )}
              </span>
              <span className="flex-1">{toast.message}</span>
              <button
                type="button"
                onClick={() => dismissToast(toast.id)}
                aria-label="Dismiss notification"
                className="relative inline-flex h-8 w-8 shrink-0 cursor-pointer items-center justify-center rounded-pill text-ink-soft transition-colors motion-reduce:transition-none before:absolute before:left-1/2 before:top-1/2 before:h-11 before:w-11 before:-translate-1/2 before:content-[''] hover:bg-tint/60 hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-line-strong"
              >
                <CloseIcon strokeWidth="1.6" />
              </button>
            </div>
          ))}
        </div>
      )}
    </ToastContext.Provider>
  );
}
