"use client";

import type { ReactNode } from "react";
import { AlertCircle, CheckCircle2, Info, AlertTriangle, X } from "lucide-react";

export type AlertVariant = "info" | "warning" | "danger" | "success";

interface AlertBannerProps {
  variant?: AlertVariant;
  children: ReactNode;
  onDismiss?: () => void;
  action?: ReactNode;
  className?: string;
  "data-testid"?: string;
}

const VARIANT_CLASSES: Record<AlertVariant, string> = {
  info: "bg-[var(--semantic-info-bg)] text-[var(--semantic-info)] border-[var(--semantic-info)]/30",
  warning:
    "bg-[var(--semantic-warning-bg)] text-[var(--semantic-warning)] border-[var(--semantic-warning)]/30",
  danger:
    "bg-[var(--semantic-danger-bg)] text-[var(--semantic-danger)] border-[var(--semantic-danger)]/30",
  success:
    "bg-[var(--semantic-success-bg)] text-[var(--semantic-success)] border-[var(--semantic-success)]/30",
};

const ICONS = {
  info: Info,
  warning: AlertTriangle,
  danger: AlertCircle,
  success: CheckCircle2,
};

export function AlertBanner({
  variant = "info",
  children,
  onDismiss,
  action,
  className = "",
  "data-testid": testId,
}: AlertBannerProps) {
  const Icon = ICONS[variant];
  return (
    <div
      role={variant === "danger" || variant === "warning" ? "alert" : "status"}
      data-testid={testId}
      className={`flex items-start gap-2.5 rounded-xl border px-3.5 py-2.5 text-sm ${VARIANT_CLASSES[variant]} ${className}`}
    >
      <Icon className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
      <div className="flex-1 text-[var(--text-primary)]">{children}</div>
      {action && <div className="shrink-0">{action}</div>}
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          aria-label="Tutup pemberitahuan"
          className="ml-1 inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-[var(--text-secondary)] hover:text-[var(--text-primary)] cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      )}
    </div>
  );
}
