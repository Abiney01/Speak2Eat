interface SvgIconProps {
  className?: string;
  strokeWidth?: string | number;
  "aria-hidden"?: boolean;
}

export function CloseIcon({
  className = "h-3.5 w-3.5",
  strokeWidth = "1.75",
  "aria-hidden": ariaHidden = true,
}: SvgIconProps) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 16 16"
      fill="none"
      className={className}
    >
      <path
        d="M4 4l8 8M12 4L4 12"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
      />
    </svg>
  );
}

export function ChevronDownIcon({
  className = "h-4 w-4",
  strokeWidth = "1.75",
  "aria-hidden": ariaHidden = true,
}: SvgIconProps) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M5.5 7.5L10 12l4.5-4.5"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function ChevronLeftIcon({
  className = "h-5 w-5",
  strokeWidth = "1.75",
  "aria-hidden": ariaHidden = true,
}: SvgIconProps) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M12.5 5l-5 5 5 5"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function AlertCircleIcon({
  className = "h-3.5 w-3.5",
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 16 16"
      fill="none"
      className={className}
    >
      <circle cx="8" cy="8" r="6" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="M8 5v3.5M8 11h.01"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function CheckIcon({
  className = "h-3.5 w-3.5",
  strokeWidth = "1.7",
  "aria-hidden": ariaHidden = true,
}: SvgIconProps) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 16 16"
      fill="none"
      className={className}
    >
      <path
        d="m3.5 8.5 3 3 6-6.5"
        stroke="currentColor"
        strokeWidth={strokeWidth}
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function CartIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M3 3.5h2l1.6 8.2a1 1 0 0 0 1 .8h7.3a1 1 0 0 0 1-.8l1.1-5.2H6.1"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <circle cx="8" cy="15.75" r="1.25" fill="currentColor" />
      <circle cx="14.5" cy="15.75" r="1.25" fill="currentColor" />
    </svg>
  );
}

export function MapPinIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="currentColor"
      className={className}
    >
      <path
        fillRule="evenodd"
        clipRule="evenodd"
        d="M10 2a6 6 0 0 0-6 6c0 4.25 6 10 6 10s6-5.75 6-10a6 6 0 0 0-6-6Zm0 8.25a2.25 2.25 0 1 0 0-4.5 2.25 2.25 0 0 0 0 4.5Z"
      />
    </svg>
  );
}

export function ClockIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <circle cx="10" cy="10" r="7" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M10 6.25V10l2.5 1.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function FlaskIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M7.5 3.5h5M8.5 3.5v4.2l-3.7 6.2A1.5 1.5 0 0 0 6.1 16h7.8a1.5 1.5 0 0 0 1.3-2.1l-3.7-6.2V3.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M6.4 12.2h7.2"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function MapPinOutlineIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M10 17.5s5-4.5 5-8.75a5 5 0 1 0-10 0C5 13 10 17.5 10 17.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinejoin="round"
      />
      <circle cx="10" cy="8.75" r="1.75" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  );
}

export function CardIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <rect
        x="2.5"
        y="4.5"
        width="15"
        height="11"
        rx="2"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <path d="M2.5 8.5h15" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  );
}

export function BoltIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M11.5 3 5.5 11h4l-1 6 6-8h-4l1-6Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function InfoCircleIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <circle cx="10" cy="10" r="7" stroke="currentColor" strokeWidth="1.6" />
      <path
        d="M10 9v4.5M10 6.75h.01"
        stroke="currentColor"
        strokeWidth="1.75"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function MailIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <rect
        x="2.5"
        y="4.5"
        width="15"
        height="11"
        rx="2"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <path
        d="m3.5 6 6.5 4.5L16.5 6"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function LockIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <rect
        x="4"
        y="9"
        width="12"
        height="8"
        rx="2"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <path
        d="M6.5 9V6.5a3.5 3.5 0 1 1 7 0V9"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function EyeIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M2.5 10c1.4-2.6 4.2-5 7.5-5s6.1 2.4 7.5 5c-1.4 2.6-4.2 5-7.5 5s-6.1-2.4-7.5-5Z"
        stroke="currentColor"
        strokeWidth="1.6"
      />
      <circle cx="10" cy="10" r="2.2" stroke="currentColor" strokeWidth="1.6" />
    </svg>
  );
}

export function EyeOffIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M3 3l14 14M8.5 8.6a2 2 0 0 0 2.9 2.9M6.2 6.3C4.4 7.4 3.2 9 2.5 10c1.4 2.4 4.2 5 7.5 5 1.3 0 2.6-.4 3.7-1M10 5c3.3 0 6.1 2.6 7.5 5-.5.9-1.2 1.8-2 2.5"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function ChatBubbleIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 24 24"
      fill="none"
      className={className}
    >
      <path
        d="M4 6.5A2.5 2.5 0 0 1 6.5 4h11A2.5 2.5 0 0 1 20 6.5v7A2.5 2.5 0 0 1 17.5 16H9l-4 3.5V16.5A2.5 2.5 0 0 1 4 14V6.5Z"
        stroke="currentColor"
        strokeWidth="1.8"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function StopSquareIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 16 16"
      fill="currentColor"
      className={className}
    >
      <rect x="3" y="3" width="10" height="10" rx="2" />
    </svg>
  );
}

export function LeafIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M16 4C10.5 4 6.5 7.5 6.5 13c0 1.2.2 2.2.7 3.2 1 .4 2 .7 3.2.7 5.5 0 9.6-4.2 9.6-9.7 0-1.1-.3-2.2-.7-3.2Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function AlertTriangleIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M10 3.5 17 16H3L10 3.5Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
      <path
        d="M10 8.5v3.5M10 14h.01"
        stroke="currentColor"
        strokeWidth="1.6"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function FlameIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M10 3c2 3 4.5 5 4.5 8.5a4.5 4.5 0 1 1-9 0C5.5 9 7 7 8 5.5c.5 1.5 1.5 2 2 2.5 0-2 0-3.5 0-5Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function RupeeCircleIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <circle cx="10" cy="10" r="7" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="M10 6v8M7.5 8.5c0-1 1.1-1.5 2.5-1.5s2.5.5 2.5 1.5-1.1 1.5-2.5 1.5-2.5.5-2.5 1.5 1.1 1.5 2.5 1.5 2.5-.5 2.5-1.5"
        stroke="currentColor"
        strokeWidth="1.4"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function BowlIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M4 11h12a6 6 0 0 1-12 0ZM3 11h14"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function BanCircleIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <circle cx="10" cy="10" r="7" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="m6.5 6.5 7 7"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function HeartIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M10 16.5s-6-3.7-6-8a3.5 3.5 0 0 1 6-2.4A3.5 3.5 0 0 1 16 8.5c0 4.3-6 8-6 8Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function TrashIcon({
  className,
  "aria-hidden": ariaHidden = true,
}: Omit<SvgIconProps, "strokeWidth">) {
  return (
    <svg
      aria-hidden={ariaHidden}
      viewBox="0 0 20 20"
      fill="none"
      className={className}
    >
      <path
        d="M4.5 6h11M8 6V4.5a1 1 0 0 1 1-1h2a1 1 0 0 1 1 1V6m-6 0 .8 9.5a1 1 0 0 0 1 .9h4.4a1 1 0 0 0 1-.9L14 6"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
