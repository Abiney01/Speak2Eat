import { useEffect, useId, useRef, useState } from "react";
import { Button } from "./ui";

export interface UserMenuProps {
  displayName: string;
  operatorLabel?: string;
  onSwitchOperator: () => void;
  onLogout: () => void;
  onToggleDeleteForm: () => void;
}

export function UserMenu({
  displayName,
  operatorLabel,
  onSwitchOperator,
  onLogout,
  onToggleDeleteForm,
}: UserMenuProps) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setOpen(false);
      }
    }

    function handlePointerDown(event: MouseEvent) {
      if (
        containerRef.current &&
        !containerRef.current.contains(event.target as Node)
      ) {
        setOpen(false);
      }
    }

    document.addEventListener("keydown", handleKeyDown);
    document.addEventListener("mousedown", handlePointerDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      document.removeEventListener("mousedown", handlePointerDown);
    };
  }, [open]);

  return (
    <div ref={containerRef} className="relative">
      <Button
        variant="secondary"
        size="sm"
        aria-expanded={open}
        aria-controls={menuId}
        aria-haspopup="menu"
        onClick={() => setOpen((prev) => !prev)}
      >
        <span className="max-w-44 truncate">{displayName}</span>
        {operatorLabel && (
          <span className="text-ink-soft">({operatorLabel})</span>
        )}
      </Button>

      {open && (
        <div
          id={menuId}
          role="menu"
          className="absolute right-0 z-30 mt-2 flex w-56 flex-col gap-1 rounded-panel border border-line bg-surface p-2"
        >
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onSwitchOperator();
            }}
            className="min-h-11 w-full rounded-field px-3 text-left text-sm font-medium text-ink transition-colors hover:bg-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            Switch operator
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onLogout();
            }}
            className="min-h-11 w-full rounded-field px-3 text-left text-sm font-medium text-ink transition-colors hover:bg-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            Sign out
          </button>
          <button
            type="button"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onToggleDeleteForm();
            }}
            className="min-h-11 w-full rounded-field px-3 text-left text-sm font-medium text-alert transition-colors hover:bg-alert-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
          >
            Delete data
          </button>
        </div>
      )}
    </div>
  );
}
