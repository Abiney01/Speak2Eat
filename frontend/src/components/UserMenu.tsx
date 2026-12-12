import { useEffect, useId, useRef, useState, type FormEvent, type KeyboardEvent as ReactKeyboardEvent } from "react";
import { Banner, Button, Field, Sheet, TextInput } from "./ui";

interface UserMenuProps {
  displayName: string;
  email: string;
  onProfile?: () => void;
  onHistory?: () => void;
  onSwitchOperator: () => void;
  onLogout: () => void;
  onDeleteAccount: (password: string) => Promise<void>;
  isDeleting?: boolean;
}

export function UserMenu({
  displayName,
  email,
  onProfile,
  onHistory,
  onSwitchOperator,
  onLogout,
  onDeleteAccount,
  isDeleting = false,
}: UserMenuProps) {
  const [open, setOpen] = useState(false);
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deletePassword, setDeletePassword] = useState("");
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const menuId = useId();
  const containerRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;

    const items = menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]');
    items?.[0]?.focus();

    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        setOpen(false);
        triggerRef.current?.focus();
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

  const handleMenuKeyDown = (event: ReactKeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(
      menuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [],
    );
    if (items.length === 0) return;

    const currentIndex = items.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "ArrowDown") {
      event.preventDefault();
      items[(currentIndex + 1) % items.length].focus();
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      items[(currentIndex - 1 + items.length) % items.length].focus();
    } else if (event.key === "Home") {
      event.preventDefault();
      items[0].focus();
    } else if (event.key === "End") {
      event.preventDefault();
      items[items.length - 1].focus();
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  };

  const handleOpenDeleteDialog = () => {
    setOpen(false);
    setDeletePassword("");
    setDeleteError(null);
    setDeleteDialogOpen(true);
  };

  const handleCloseDeleteDialog = () => {
    if (isDeleting) return;
    setDeleteDialogOpen(false);
    setDeletePassword("");
    setDeleteError(null);
  };

  const handleDeleteSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isDeleting) return;
    setDeleteError(null);
    try {
      await onDeleteAccount(deletePassword);
      setDeleteDialogOpen(false);
      setDeletePassword("");
    } catch (err) {
      setDeleteError(
        err instanceof Error ? err.message : "Unable to delete account data.",
      );
    }
  };

  return (
    <>
      <div ref={containerRef} className="relative">
        <Button
          ref={triggerRef}
          variant="secondary"
          size="sm"
          aria-expanded={open}
          aria-controls={menuId}
          aria-haspopup="menu"
          onClick={() => setOpen((prev) => !prev)}
        >
          <span className="max-w-32 truncate sm:max-w-44">{displayName}</span>
        </Button>

        {open && (
          <div
            ref={menuRef}
            id={menuId}
            role="menu"
            onKeyDown={handleMenuKeyDown}
            className="absolute right-0 z-30 mt-2 flex w-60 flex-col gap-1 rounded-panel border border-line bg-surface p-2"
          >
            <div className="border-b border-line px-3 py-2 text-xs text-ink-soft truncate">
              {email}
            </div>
            {onProfile && (
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  onProfile();
                }}
                className="min-h-11 w-full rounded-field px-3 text-left text-sm font-medium text-ink transition-colors hover:bg-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
              >
                Taste profile
              </button>
            )}
            {onHistory && (
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  onHistory();
                }}
                className="min-h-11 w-full rounded-field px-3 text-left text-sm font-medium text-ink transition-colors hover:bg-bg focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
              >
                History
              </button>
            )}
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
              onClick={handleOpenDeleteDialog}
              className="min-h-11 w-full rounded-field px-3 text-left text-sm font-medium text-alert transition-colors hover:bg-alert-soft focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
            >
              Delete my data
            </button>
          </div>
        )}
      </div>

      <Sheet
        open={deleteDialogOpen}
        onClose={handleCloseDeleteDialog}
        title="Delete my data"
      >
        <form
          onSubmit={(e) => void handleDeleteSubmit(e)}
          className="flex flex-col gap-4"
        >
          <p className="text-sm text-ink-soft">
            Enter your password to permanently delete your account, preferences,
            order history, and tokens.
          </p>

          {deleteError && <Banner variant="alert">{deleteError}</Banner>}

          <Field label="Current password">
            <TextInput
              type="password"
              required
              autoComplete="current-password"
              placeholder="Current password"
              value={deletePassword}
              onChange={(e) => setDeletePassword(e.target.value)}
            />
          </Field>

          <div className="flex flex-wrap items-center justify-end gap-2">
            <Button
              variant="secondary"
              size="md"
              disabled={isDeleting}
              onClick={handleCloseDeleteDialog}
            >
              Cancel
            </Button>
            <Button type="submit" variant="danger" loading={isDeleting}>
              Confirm delete
            </Button>
          </div>
        </form>
      </Sheet>
    </>
  );
}
