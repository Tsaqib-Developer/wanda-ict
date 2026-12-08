import type { ReactNode } from "react";

export type BadgeVariant =
  | "success"
  | "warning"
  | "danger"
  | "info"
  | "accent"
  | "neutral";

interface BadgeProps {
  variant?: BadgeVariant;
  className?: string;
  children: ReactNode;
  "data-testid"?: string;
}

const VARIANT_STYLES: Record<BadgeVariant, string> = {
  success:
    "bg-[var(--semantic-success-bg)] text-[var(--semantic-success)] border border-[var(--semantic-success)]/30",
  warning:
    "bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)] border border-[var(--semantic-warning)]/30",
  danger:
    "bg-[var(--semantic-danger-bg)] text-[var(--semantic-danger)] border border-[var(--semantic-danger)]/30",
  info: "bg-[var(--semantic-info-bg)] text-[var(--semantic-info)] border border-[var(--semantic-info)]/30",
  accent:
    "bg-[var(--accent-primary)] text-[var(--text-on-accent)] border border-transparent font-semibold",
  neutral:
    "bg-[var(--bg-user-bubble)] text-[var(--text-secondary)] border border-[var(--border-default)]",
};

export function Badge({
  variant = "neutral",
  className = "",
  children,
  "data-testid": testId,
}: BadgeProps) {
  return (
    <span
      data-testid={testId}
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-medium ${VARIANT_STYLES[variant]} ${className}`}
    >
      {children}
    </span>
  );
}
