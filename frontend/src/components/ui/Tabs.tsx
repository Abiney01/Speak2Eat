import { useRef, type KeyboardEvent, type ReactNode } from "react";

export interface TabItem {
  id: string;
  label: string;
  badge?: ReactNode;
  disabled?: boolean;
}

export interface TabsProps {
  items: TabItem[];
  value: string;
  onValueChange: (id: string) => void;
  "aria-label": string;
  fullWidth?: boolean;
  className?: string;
}

export function Tabs({
  items,
  value,
  onValueChange,
  "aria-label": ariaLabel,
  fullWidth = false,
  className,
}: TabsProps) {
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  function moveFocus(startIndex: number, step: 1 | -1) {
    if (items.length === 0) return;
    let index = startIndex;
    for (let i = 0; i < items.length; i += 1) {
      index = (index + step + items.length) % items.length;
      if (!items[index].disabled) {
        onValueChange(items[index].id);
        tabRefs.current[index]?.focus();
        return;
      }
    }
  }

  function moveEdge(fromEnd: boolean) {
    const indices = items.map((_, idx) => idx);
    const ordered = fromEnd ? indices.reverse() : indices;
    const targetIndex = ordered.find((idx) => !items[idx].disabled);
    if (targetIndex !== undefined) {
      onValueChange(items[targetIndex].id);
      tabRefs.current[targetIndex]?.focus();
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number) {
    if (event.key === "ArrowRight") {
      event.preventDefault();
      moveFocus(index, 1);
    } else if (event.key === "ArrowLeft") {
      event.preventDefault();
      moveFocus(index, -1);
    } else if (event.key === "Home") {
      event.preventDefault();
      moveEdge(false);
    } else if (event.key === "End") {
      event.preventDefault();
      moveEdge(true);
    }
  }

  const selectedIndex = items.findIndex((item) => item.id === value);
  const useSlidingPill = fullWidth && items.length === 2 && selectedIndex >= 0;

  const listClasses = [
    useSlidingPill
      ? "relative grid w-full grid-cols-2"
      : fullWidth
        ? "flex w-full gap-1"
        : "inline-flex gap-1",
    "items-center rounded-pill bg-tint p-1 border border-line",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <div role="tablist" aria-label={ariaLabel} className={listClasses}>
      {useSlidingPill && (
        <span
          aria-hidden="true"
          className={[
            "pointer-events-none absolute top-1 bottom-1 left-1 w-[calc(50%-0.25rem)] rounded-pill bg-accent shadow-card",
            "transition-transform duration-(--dur-base) ease-out motion-reduce:transition-none",
            selectedIndex === 1 ? "translate-x-full" : "translate-x-0",
          ].join(" ")}
        />
      )}
      {items.map((item, index) => {
        const selected = item.id === value;
        return (
          <button
            key={item.id}
            ref={(el) => {
              tabRefs.current[index] = el;
            }}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            disabled={item.disabled}
            onClick={() => onValueChange(item.id)}
            onKeyDown={(e) => handleKeyDown(e, index)}
            className={[
              fullWidth && !useSlidingPill ? "flex-1" : "",
              "relative z-(--z-tab) inline-flex items-center justify-center gap-2 min-h-11 px-4 rounded-pill text-sm font-medium",
              "transition-colors duration-(--dur-base) ease-out motion-reduce:transition-none cursor-pointer",
              "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
              "disabled:opacity-50 disabled:cursor-not-allowed",
              selected
                ? useSlidingPill
                  ? "text-accent-ink"
                  : "bg-accent text-accent-ink shadow-card"
                : "text-ink-soft hover:text-ink",
            ]
              .filter(Boolean)
              .join(" ")}
          >
            <span>{item.label}</span>
            {item.badge}
          </button>
        );
      })}
    </div>
  );
}
