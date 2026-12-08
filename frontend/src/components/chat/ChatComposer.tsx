"use client";

import type { FormEvent, KeyboardEvent } from "react";
import { Send } from "lucide-react";
import { Button } from "@/components/ui/Button";

export const MAX_CHAT_MESSAGE_LENGTH = 500;

interface ChatComposerProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: (trimmedMessage: string) => void;
  isSending: boolean;
}

export function ChatComposer({
  value,
  onChange,
  onSubmit,
  isSending,
}: ChatComposerProps) {
  const trimmed = value.trim();
  const charCount = value.length;
  const isTooLong = charCount > MAX_CHAT_MESSAGE_LENGTH;
  const canSubmit = trimmed.length > 0 && !isTooLong && !isSending;

  const submitIfValid = () => {
    if (!canSubmit) return;
    onSubmit(trimmed);
  };

  const handleFormSubmit = (e: FormEvent) => {
    e.preventDefault();
    submitIfValid();
  };

  const handleKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      submitIfValid();
    }
  };

  return (
    <form
      onSubmit={handleFormSubmit}
      className="mx-auto w-full max-w-3xl rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3 shadow-sm"
    >
      <div className="flex items-end gap-2.5">
        <label htmlFor="chat-composer-input" className="sr-only">
          Tulis pertanyaan akademik atau administrasi Anda
        </label>
        <textarea
          id="chat-composer-input"
          data-testid="chat-input"
          rows={2}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isSending}
          placeholder="Tulis pertanyaan akademik atau administrasi Anda..."
          className="max-h-40 min-h-[44px] flex-1 resize-y rounded-lg border border-transparent bg-transparent px-2 py-1.5 text-sm md:text-[15px] text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] focus:border-[var(--accent-alt)] focus:outline-none"
        />
        <Button
          type="submit"
          variant="primary"
          disabled={!canSubmit}
          isLoading={isSending}
          data-testid="chat-send-btn"
          aria-label="Kirim pertanyaan"
          className="shrink-0"
        >
          <span>Kirim</span>
          <Send className="h-4 w-4" aria-hidden="true" />
        </Button>
      </div>

      <div className="mt-2 flex flex-wrap items-center justify-between gap-2 px-1 text-xs text-[var(--text-secondary)]">
        <span>Tekan Enter untuk kirim, Shift+Enter untuk baris baru.</span>
        <span
          className={`font-mono ${
            isTooLong ? "font-semibold text-[var(--semantic-danger)]" : ""
          }`}
        >
          {charCount} / {MAX_CHAT_MESSAGE_LENGTH}
        </span>
      </div>
    </form>
  );
}
