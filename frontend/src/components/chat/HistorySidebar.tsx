"use client";

import { MessageSquare, Plus, Trash2, X } from "lucide-react";
import type { ChatSessionSummary } from "@/types/api";
import { Button } from "@/components/ui/Button";
import { Skeleton } from "@/components/ui/Skeleton";

interface HistorySidebarProps {
  sessions: ChatSessionSummary[];
  activeSessionId: string | null;
  isLoading: boolean;
  hasMore: boolean;
  isLoadingMore: boolean;
  mobileOpen: boolean;
  onCloseMobile: () => void;
  onNewChat: () => void;
  onSelectSession: (sessionId: string) => void;
  onRequestDeleteSession: (session: ChatSessionSummary) => void;
  onLoadMore: () => void;
}

function formatSessionDate(iso: string): string {
  try {
    return new Intl.DateTimeFormat("id-ID", {
      day: "numeric",
      month: "short",
      hour: "2-digit",
      minute: "2-digit",
    }).format(new Date(iso));
  } catch {
    return "";
  }
}

export function HistorySidebar({
  sessions,
  activeSessionId,
  isLoading,
  hasMore,
  isLoadingMore,
  mobileOpen,
  onCloseMobile,
  onNewChat,
  onSelectSession,
  onRequestDeleteSession,
  onLoadMore,
}: HistorySidebarProps) {
  const sidebarBody = (
    <div className="flex h-full flex-col bg-[var(--bg-surface)] border-r border-[var(--border-default)]">
      <div className="flex items-center justify-between gap-2 border-b border-[var(--border-default)] p-3.5">
        <span className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
          Riwayat Percakapan
        </span>
        <button
          type="button"
          onClick={onCloseMobile}
          aria-label="Tutup riwayat percakapan"
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] hover:bg-[var(--accent-muted)] lg:hidden cursor-pointer"
        >
          <X className="h-4 w-4" aria-hidden="true" />
        </button>
      </div>

      <div className="p-3">
        <Button
          variant="primary"
          className="w-full"
          onClick={() => {
            onNewChat();
            onCloseMobile();
          }}
          data-testid="new-chat-btn"
        >
          <Plus className="h-4 w-4" aria-hidden="true" />
          <span>Percakapan Baru</span>
        </Button>
      </div>

      <nav
        aria-label="Daftar riwayat percakapan"
        className="flex-1 overflow-y-auto px-2 pb-4 space-y-1"
      >
        {isLoading ? (
          <div className="space-y-2 px-1">
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
            <Skeleton className="h-12 w-full" />
          </div>
        ) : sessions.length === 0 ? (
          <p className="px-3 py-6 text-center text-xs text-[var(--text-secondary)]">
            Belum ada riwayat percakapan tersimpan.
          </p>
        ) : (
          sessions.map((session) => {
            const isActive = session.id === activeSessionId;
            return (
              <div
                key={session.id}
                data-testid="history-session-item"
                className={`group flex items-center gap-1 rounded-lg border transition-colors ${
                  isActive
                    ? "border-[var(--accent-alt)] bg-[var(--accent-muted)]"
                    : "border-transparent hover:bg-[var(--bg-user-bubble)]"
                }`}
              >
                <button
                  type="button"
                  onClick={() => {
                    onSelectSession(session.id);
                    onCloseMobile();
                  }}
                  className="flex min-w-0 flex-1 items-start gap-2 px-2.5 py-2 text-left cursor-pointer"
                >
                  <MessageSquare
                    className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--text-secondary)]"
                    aria-hidden="true"
                  />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-xs font-medium text-[var(--text-primary)]">
                      {session.title}
                    </p>
                    <p className="mt-0.5 text-[11px] text-[var(--text-secondary)]">
                      {formatSessionDate(session.updated_at)}
                    </p>
                  </div>
                </button>
                <button
                  type="button"
                  data-testid="delete-session-btn"
                  aria-label={`Hapus percakapan ${session.title}`}
                  onClick={() => onRequestDeleteSession(session)}
                  className="mr-1.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-md text-[var(--text-secondary)] hover:bg-[var(--semantic-danger-bg)] hover:text-[var(--semantic-danger)] cursor-pointer"
                >
                  <Trash2 className="h-3.5 w-3.5" aria-hidden="true" />
                </button>
              </div>
            );
          })
        )}

        {hasMore && (
          <div className="pt-2 px-1">
            <Button
              variant="secondary"
              size="sm"
              className="w-full"
              isLoading={isLoadingMore}
              onClick={onLoadMore}
            >
              Muat lebih banyak...
            </Button>
          </div>
        )}
      </nav>
    </div>
  );

  return (
    <>
      {/* Desktop persistent sidebar (>= 1024px) */}
      <aside
        data-testid="history-sidebar"
        className="hidden lg:block lg:w-[280px] lg:shrink-0 h-full"
      >
        {sidebarBody}
      </aside>

      {/* Mobile / Tablet slide-over drawer (< 1024px) */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 flex lg:hidden bg-black/50"
          onMouseDown={(e) => {
            if (e.target === e.currentTarget) onCloseMobile();
          }}
        >
          <aside className="w-[280px] max-w-[85vw] h-full shadow-lg">
            {sidebarBody}
          </aside>
        </div>
      )}
    </>
  );
}
