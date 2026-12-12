export interface AvatarProps {
  name?: string | null;
  email?: string | null;
  className?: string;
}

function getInitials(name?: string | null, email?: string | null): string {
  const trimmed = name?.trim();
  if (trimmed) {
    const parts = trimmed.split(/\s+/).filter(Boolean);
    if (parts.length >= 2) {
      return `${parts[0][0]}${parts[parts.length - 1][0]}`.toUpperCase();
    }
    return parts[0].slice(0, 2).toUpperCase();
  }
  const emailChar = email?.trim()?.[0];
  return emailChar ? emailChar.toUpperCase() : "?";
}

export function Avatar({ name, email, className }: AvatarProps) {
  const initials = getInitials(name, email);

  const classes = [
    "inline-flex items-center justify-center h-11 w-11 min-h-11 min-w-11 rounded-pill",
    "bg-tint text-ink border border-tint-strong text-sm font-semibold select-none shrink-0",
    className,
  ]
    .filter(Boolean)
    .join(" ");

  return (
    <span aria-hidden="true" className={classes}>
      {initials}
    </span>
  );
}
