export type BrandMarkSize = "sm" | "md" | "lg";

export interface BrandMarkProps {
  size?: BrandMarkSize;
  showWordmark?: boolean;
  animated?: boolean;
  className?: string;
}

const MARK_SIZES: Record<BrandMarkSize, string> = {
  sm: "h-8 w-8",
  md: "h-9 w-9",
  lg: "h-12 w-12",
};

const TEXT_SIZES: Record<BrandMarkSize, string> = {
  sm: "text-base",
  md: "text-lg",
  lg: "text-2xl",
};

export function BrandMark({
  size = "md",
  showWordmark = true,
  animated = false,
  className,
}: BrandMarkProps) {
  const classes = ["inline-flex items-center gap-2.5 select-none", className]
    .filter(Boolean)
    .join(" ");

  return (
    <span className={classes}>
      <svg
        aria-hidden="true"
        viewBox="0 0 96 96"
        fill="none"
        className={[
          MARK_SIZES[size],
          "shrink-0",
          animated ? "motion-safe:animate-dance origin-bottom" : "",
        ]
          .filter(Boolean)
          .join(" ")}
      >
        <circle cx="48" cy="48" r="43" className="fill-go" />
        <path
          d="M31 15v29M41 12v32M51 12v32M61 15v29"
          className="stroke-mark-bars"
          strokeWidth="5.5"
          strokeLinecap="round"
        />
        <path
          d="M26 42v12c0 15 9 25 22 25s22-10 22-25V42"
          className="stroke-mark-u"
          strokeWidth="5.5"
          strokeLinecap="round"
        />
        <path
          d="M48 79v12"
          className="stroke-mark-u"
          strokeWidth="5.5"
          strokeLinecap="round"
        />
      </svg>
      {showWordmark && (
        <span
          className={[
            "font-semibold tracking-tight text-ink",
            TEXT_SIZES[size],
            animated ? "motion-safe:animate-dance" : "",
          ]
            .filter(Boolean)
            .join(" ")}
        >
          Speak2<span className="text-accent">Eat</span>
        </span>
      )}
    </span>
  );
}
