"use client";

import { useState } from "react";
import { AlertCircle, Bot, Check, Copy, Trash2 } from "lucide-react";
import type { ChatMessageItem } from "@/types/api";
import { Badge } from "@/components/ui/Badge";

interface ChatBubbleProps {
  message: ChatMessageItem;
  canDelete?: boolean;
  onRequestDelete?: (messageId: string) => void;
}

function formatTimeWib(iso: string): string {
  try {
    const date = new Date(iso);
    return new Intl.DateTimeFormat("id-ID", {
      hour: "2-digit",
      minute: "2-digit",
      timeZone: "Asia/Jakarta",
    }).format(date);
  } catch {
    return "";
  }
}

export function ChatBubble({
  message,
  canDelete = false,
  onRequestDelete,
}: ChatBubbleProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      setTimeout(() => setCopied(false), 1800);
    } catch {
      // Clipboard unavailable
    }
  };

  if (message.sender === "user") {
    return (
      <div className="flex justify-end" data-testid="chat-message-user">
        <div className="max-w-[85%] md:max-w-[65ch] rounded-xl border border-[var(--border-default)] bg-[var(--bg-user-bubble)] px-4 py-3 text-sm md:text-[15px] leading-relaxed text-[var(--text-primary)]">
          <p className="whitespace-pre-wrap break-words">{message.content}</p>
          <div className="mt-1.5 flex items-center justify-end gap-2 text-xs text-[var(--text-secondary)]">
            {canDelete && onRequestDelete && (
              <button
                type="button"
                onClick={() => onRequestDelete(message.id)}
                aria-label="Hapus pesan ini"
                className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs text-[var(--text-secondary)] hover:text-[var(--semantic-danger)] cursor-pointer"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Hapus</span>
              </button>
            )}
            <span>{formatTimeWib(message.created_at)} WIB</span>
          </div>
        </div>
      </div>
    );
  }

  const isOutOfScope = message.is_in_scope === false;

  return (
    <div className="flex justify-start" data-testid="chat-message-assistant">
      <div
        className={`w-full max-w-[92%] md:max-w-[65ch] rounded-xl border px-4 py-3.5 ${
          isOutOfScope
            ? "border-[var(--semantic-warning)]/50 bg-[var(--semantic-warning-bg)]"
            : "border-[var(--border-default)] bg-[var(--bg-surface)]"
        }`}
      >
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            {isOutOfScope ? (
              <AlertCircle
                className="h-4 w-4 text-[var(--semantic-warning)] shrink-0"
                aria-hidden="true"
              />
            ) : (
              <Bot
                className="h-4 w-4 text-[var(--accent-text-accessible)] shrink-0"
                aria-hidden="true"
              />
            )}
            <span className="text-xs font-semibold text-[var(--text-primary)]">
              JuruIF
            </span>
            {isOutOfScope && (
              <Badge variant="warning" data-testid="chat-oos-badge">
                Di Luar Cakupan
              </Badge>
            )}
          </div>

          <div className="flex items-center gap-1.5">
            <button
              type="button"
              onClick={handleCopy}
              aria-label="Salin jawaban"
              className="inline-flex min-h-7 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--accent-muted)] hover:text-[var(--text-primary)] cursor-pointer"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-[var(--semantic-success)]" aria-hidden="true" />
                  <span>Tersalin</span>
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" aria-hidden="true" />
                  <span>Salin</span>
                </>
              )}
            </button>
            {canDelete && onRequestDelete && (
              <button
                type="button"
                onClick={() => onRequestDelete(message.id)}
                aria-label="Hapus pesan ini"
                className="inline-flex min-h-7 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-[var(--text-secondary)] hover:bg-[var(--semantic-danger-bg)] hover:text-[var(--semantic-danger)] cursor-pointer"
              >
                <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                <span>Hapus</span>
              </button>
            )}
          </div>
        </div>

        {/* Strict plain-text rendering only (never raw HTML injection) */}
        <p className="whitespace-pre-wrap break-words text-sm md:text-[15px] leading-relaxed text-[var(--text-primary)]">
          {message.content}
        </p>

        <div className="mt-2 text-right text-xs text-[var(--text-secondary)]">
          {formatTimeWib(message.created_at)} WIB
        </div>
      </div>
    </div>
  );
}
