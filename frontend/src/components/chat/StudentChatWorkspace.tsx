"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import Image from "next/image";
import {
  LogIn,
  LogOut,
  Menu,
  Plus,
  RefreshCw,
  Shield,
  Sparkles,
} from "lucide-react";
import type { ChatMessageItem, ChatSessionSummary } from "@/types/api";
import { ApiError, apiClient } from "@/lib/api-client";
import {
  clearStoredAuthSession,
  getStoredAuthSession,
  type StoredAuthSession,
} from "@/lib/auth";
import {
  clearGuestMessages,
  loadGuestMessages,
  saveGuestMessages,
} from "@/lib/guest-storage";
import { Button } from "@/components/ui/Button";
import { Badge } from "@/components/ui/Badge";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { ConfirmDialog } from "@/components/ui/Modal";
import { ChatBubble } from "./ChatBubble";
import { ChatComposer } from "./ChatComposer";
import { AuthModal } from "./AuthModal";
import { HistorySidebar } from "./HistorySidebar";

const STARTER_PROMPTS = [
  "Syarat pengajuan judul skripsi",
  "Alur sidang proposal",
  "Prosedur kerja praktik",
] as const;

const SESSIONS_PAGE_SIZE = 20;

export function StudentChatWorkspace() {
  const [authSession, setAuthSession] = useState<StoredAuthSession | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [authModalOpen, setAuthModalOpen] = useState(false);

  const [messages, setMessages] = useState<ChatMessageItem[]>([]);
  const [recommendedQuestions, setRecommendedQuestions] = useState<string[]>([]);
  const [inputValue, setInputValue] = useState("");
  const [isSending, setIsSending] = useState(false);
  const [lastFailedPrompt, setLastFailedPrompt] = useState<string | null>(null);

  const [guestBannerDismissed, setGuestBannerDismissed] = useState(false);
  const [bannerError, setBannerError] = useState<{
    variant: "warning" | "danger" | "info";
    message: string;
    retryable?: boolean;
  } | null>(null);

  // Authenticated student history state
  const [sessions, setSessions] = useState<ChatSessionSummary[]>([]);
  const [sessionsPage, setSessionsPage] = useState(1);
  const [sessionsTotal, setSessionsTotal] = useState(0);
  const [isLoadingSessions, setIsLoadingSessions] = useState(false);
  const [isLoadingMoreSessions, setIsLoadingMoreSessions] = useState(false);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [activeSessionTitle, setActiveSessionTitle] = useState<string | null>(null);
  const [mobileSidebarOpen, setMobileSidebarOpen] = useState(false);

  // Delete confirmation state
  const [deleteTarget, setDeleteTarget] = useState<
    | { type: "session"; session: ChatSessionSummary }
    | { type: "message"; messageId: string }
    | null
  >(null);
  const [isDeleting, setIsDeleting] = useState(false);

  const threadEndRef = useRef<HTMLDivElement | null>(null);

  const isAuthenticated = authSession !== null;
  const isStudent = authSession?.user.role === "student";

  const scrollToBottom = useCallback(() => {
    threadEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, []);

  useEffect(() => {
    scrollToBottom();
  }, [messages.length, isSending, scrollToBottom]);

  const handleSessionExpired = useCallback(() => {
    clearStoredAuthSession();
    setAuthSession(null);
    setSessions([]);
    setActiveSessionId(null);
    setActiveSessionTitle(null);
    setRecommendedQuestions([]);
    setMessages(loadGuestMessages());
    setBannerError({
      variant: "info",
      message: "Sesi Anda telah berakhir. Silakan masuk kembali.",
    });
  }, []);

  const fetchSessions = useCallback(
    async (token: string, page = 1, append = false) => {
      if (append) {
        setIsLoadingMoreSessions(true);
      } else {
        setIsLoadingSessions(true);
      }
      try {
        const res = await apiClient.listChatSessions(token, page, SESSIONS_PAGE_SIZE);
        setSessions((prev) => (append ? [...prev, ...res.items] : res.items));
        setSessionsTotal(res.total);
        setSessionsPage(res.page);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          handleSessionExpired();
        }
      } finally {
        setIsLoadingSessions(false);
        setIsLoadingMoreSessions(false);
      }
    },
    [handleSessionExpired],
  );

  // Initial hydration: check stored session or load ephemeral guest messages
  useEffect(() => {
    let active = true;
    const init = async () => {
      const stored = getStoredAuthSession();
      if (stored) {
        try {
          const profile = await apiClient.getMe(stored.access_token);
          if (!active) return;
          const verified: StoredAuthSession = {
            ...stored,
            user: profile,
          };
          setAuthSession(verified);
          if (profile.role === "student") {
            await fetchSessions(verified.access_token, 1, false);
          }
        } catch (err) {
          if (!active) return;
          if (err instanceof ApiError && err.status === 401) {
            clearStoredAuthSession();
          }
          setMessages(loadGuestMessages());
        }
      } else {
        setMessages(loadGuestMessages());
      }
      if (active) setAuthChecked(true);
    };
    void init();
    return () => {
      active = false;
    };
  }, [fetchSessions]);

  // Persist guest messages strictly in sessionStorage
  useEffect(() => {
    if (!authChecked || isAuthenticated) return;
    saveGuestMessages(messages);
  }, [messages, isAuthenticated, authChecked]);

  const handleAuthenticated = async (session: StoredAuthSession) => {
    setAuthSession(session);
    setBannerError(null);
    setActiveSessionId(null);
    setActiveSessionTitle(null);
    setRecommendedQuestions([]);
    setMessages([]);
    if (session.user.role === "student") {
      await fetchSessions(session.access_token, 1, false);
    }
  };

  const handleLogout = async () => {
    if (authSession) {
      try {
        await apiClient.logout(authSession.access_token);
      } catch {
        // Proceed with client logout even if server revoke fails
      }
    }
    clearStoredAuthSession();
    setAuthSession(null);
    setSessions([]);
    setActiveSessionId(null);
    setActiveSessionTitle(null);
    setRecommendedQuestions([]);
    setMessages(loadGuestMessages());
    setBannerError(null);
  };

  const handleNewChat = () => {
    setBannerError(null);
    setLastFailedPrompt(null);
    setActiveSessionId(null);
    setActiveSessionTitle(null);
    setRecommendedQuestions([]);
    setMessages([]);
    if (!isAuthenticated) {
      clearGuestMessages();
    }
  };

  const handleSelectSession = async (sessionId: string) => {
    if (!authSession) return;
    setBannerError(null);
    try {
      const detail = await apiClient.getChatSession(authSession.access_token, sessionId);
      setActiveSessionId(detail.id);
      setActiveSessionTitle(detail.title);
      setRecommendedQuestions([]);
      setMessages(detail.messages);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          handleSessionExpired();
          return;
        }
        setBannerError({ variant: "danger", message: err.message });
      }
    }
  };

  const handleSendMessage = async (trimmedMessage: string) => {
    if (isSending) return;
    setBannerError(null);
    setLastFailedPrompt(null);
    setIsSending(true);

    const optimisticUserId = `temp-user-${Date.now()}`;
    const optimisticUserMessage: ChatMessageItem = {
      id: optimisticUserId,
      sender: "user",
      content: trimmedMessage,
      predicted_intent_code: null,
      confidence: null,
      is_in_scope: null,
      created_at: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, optimisticUserMessage]);
    setInputValue("");

    try {
      const response = await apiClient.sendChat(
        {
          message: trimmedMessage,
          session_id: isStudent ? activeSessionId : null,
        },
        isAuthenticated ? authSession.access_token : null,
      );

      const finalUserMsg: ChatMessageItem = {
        ...optimisticUserMessage,
        id: response.user_message_id ?? optimisticUserId,
      };
      const assistantMsg: ChatMessageItem = {
        id: response.assistant_message_id ?? `guest-bot-${Date.now()}`,
        sender: "assistant",
        content: response.answer,
        predicted_intent_code: response.predicted_intent_code,
        confidence: response.confidence,
        is_in_scope: response.is_in_scope,
        created_at: response.created_at,
      };

      setMessages((prev) =>
        prev
          .filter((m) => m.id !== optimisticUserId)
          .concat([finalUserMsg, assistantMsg]),
      );
      setRecommendedQuestions(response.recommended_questions ?? []);

      if (isStudent && authSession && response.session_id) {
        const isNewSession = activeSessionId !== response.session_id;
        setActiveSessionId(response.session_id);
        if (isNewSession) {
          setActiveSessionTitle(trimmedMessage.slice(0, 80));
        }
        void fetchSessions(authSession.access_token, 1, false);
      }
    } catch (err) {
      // Roll back optimistic user bubble and keep unsent text in input on failure
      setMessages((prev) => prev.filter((m) => m.id !== optimisticUserId));
      setInputValue(trimmedMessage);
      setLastFailedPrompt(trimmedMessage);

      if (err instanceof ApiError) {
        if (err.status === 401) {
          handleSessionExpired();
        } else if (err.status === 429) {
          setBannerError({
            variant: "warning",
            message:
              "Terlalu banyak permintaan dalam waktu singkat. Silakan tunggu beberapa saat sebelum mengirim pertanyaan lagi.",
          });
        } else if (err.status === 503) {
          setBannerError({
            variant: "danger",
            message:
              "Layanan chatbot sedang tidak tersedia sementara. Silakan coba beberapa saat lagi.",
            retryable: true,
          });
        } else {
          setBannerError({ variant: "danger", message: err.message });
        }
      } else {
        setBannerError({
          variant: "danger",
          message:
            "Layanan chatbot sedang tidak tersedia sementara. Silakan coba beberapa saat lagi.",
          retryable: true,
        });
      }
    } finally {
      setIsSending(false);
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget || !authSession) return;
    setIsDeleting(true);
    try {
      if (deleteTarget.type === "session") {
        await apiClient.deleteChatSession(
          authSession.access_token,
          deleteTarget.session.id,
        );
        setSessions((prev) =>
          prev.filter((s) => s.id !== deleteTarget.session.id),
        );
        setSessionsTotal((prev) => Math.max(0, prev - 1));
        if (activeSessionId === deleteTarget.session.id) {
          setActiveSessionId(null);
          setActiveSessionTitle(null);
          setRecommendedQuestions([]);
          setMessages([]);
        }
      } else {
        await apiClient.deleteChatMessage(
          authSession.access_token,
          deleteTarget.messageId,
        );
        setMessages((prev) =>
          prev.filter((m) => m.id !== deleteTarget.messageId),
        );
      }
      setDeleteTarget(null);
    } catch (err) {
      if (err instanceof ApiError) {
        if (err.status === 401) {
          setDeleteTarget(null);
          handleSessionExpired();
          return;
        }
        setBannerError({ variant: "danger", message: err.message });
      }
    } finally {
      setIsDeleting(false);
    }
  };

  return (
    <div className="flex h-dvh w-full overflow-hidden bg-[var(--bg-main)] text-[var(--text-primary)]">
      {isStudent && (
        <HistorySidebar
          sessions={sessions}
          activeSessionId={activeSessionId}
          isLoading={isLoadingSessions}
          hasMore={sessions.length < sessionsTotal}
          isLoadingMore={isLoadingMoreSessions}
          mobileOpen={mobileSidebarOpen}
          onCloseMobile={() => setMobileSidebarOpen(false)}
          onNewChat={handleNewChat}
          onSelectSession={handleSelectSession}
          onRequestDeleteSession={(session) =>
            setDeleteTarget({ type: "session", session })
          }
          onLoadMore={() => {
            if (authSession) {
              void fetchSessions(authSession.access_token, sessionsPage + 1, true);
            }
          }}
        />
      )}

      <div className="flex min-w-0 flex-1 flex-col h-full">
        {/* Sticky Top Header */}
        <header className="sticky top-0 z-20 flex items-center justify-between gap-2 border-b border-[var(--border-default)] bg-[var(--bg-surface)] px-3.5 py-2.5 md:px-5">
          <div className="flex min-w-0 items-center gap-2.5">
            {isStudent && (
              <button
                type="button"
                onClick={() => setMobileSidebarOpen(true)}
                aria-label="Buka riwayat percakapan"
                className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-[var(--border-default)] text-[var(--text-primary)] hover:bg-[var(--accent-muted)] lg:hidden cursor-pointer"
              >
                <Menu className="h-5 w-5" aria-hidden="true" />
              </button>
            )}
            <div className="flex h-8 w-8 shrink-0 items-center justify-center overflow-hidden rounded-full">
              <Image
                src="/logo-if.png"
                alt="Logo Teknik Informatika UIN SGD Bandung"
                width={32}
                height={32}
                className="h-8 w-8 object-contain"
                priority
              />
            </div>
            <div className="min-w-0">
              <h1 className="truncate text-sm md:text-base font-semibold tracking-tight text-[var(--text-primary)]">
                {isStudent && activeSessionTitle
                  ? activeSessionTitle
                  : "JuruIF"}
              </h1>
              <p className="hidden sm:block truncate text-xs text-[var(--text-secondary)]">
                Asisten Akademik Teknik Informatika UIN SGD Bandung
              </p>
            </div>
          </div>

          <div className="flex shrink-0 items-center gap-2">
            <ThemeToggle />

            {!isAuthenticated ? (
              <>
                {messages.length > 0 && (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={handleNewChat}
                    data-testid="new-chat-btn"
                  >
                    <Plus className="h-4 w-4" aria-hidden="true" />
                    <span className="hidden sm:inline">Percakapan Baru</span>
                  </Button>
                )}
                <Badge variant="info" className="hidden md:inline-flex">
                  Mode Tamu
                </Badge>
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => setAuthModalOpen(true)}
                  data-testid="open-auth-modal-btn"
                >
                  <LogIn className="h-4 w-4" aria-hidden="true" />
                  <span>Masuk NIM</span>
                </Button>
              </>
            ) : (
              <>
                {authSession.user.role === "admin" && (
                  <Link
                    href="/admin"
                    className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] px-3 py-1.5 text-xs font-medium text-[var(--text-primary)] hover:border-[var(--accent-alt)] hover:bg-[var(--accent-muted)]"
                  >
                    <Shield className="h-3.5 w-3.5" aria-hidden="true" />
                    <span>Dashboard Admin</span>
                  </Link>
                )}
                <Badge variant="neutral" className="hidden sm:inline-flex font-mono">
                  {authSession.user.nim
                    ? `NIM: ${authSession.user.nim}`
                    : authSession.user.full_name || "Admin"}
                </Badge>
                <Button variant="secondary" size="sm" onClick={handleLogout}>
                  <LogOut className="h-4 w-4" aria-hidden="true" />
                  <span className="hidden sm:inline">Keluar</span>
                </Button>
              </>
            )}
          </div>
        </header>

        {/* Guest Mode Privacy Notice Banner */}
        {!isAuthenticated && !guestBannerDismissed && (
          <div className="border-b border-[var(--border-default)] bg-[var(--bg-main)] px-3.5 py-2 md:px-5">
            <div className="mx-auto max-w-3xl">
              <AlertBanner
                variant="info"
                data-testid="guest-mode-banner"
                onDismiss={() => setGuestBannerDismissed(true)}
              >
                <span className="text-xs md:text-sm">
                  <strong>Mode Tamu:</strong> Percakapan ini hanya tersimpan
                  sementara di browser Anda dan tidak disimpan ke server. Masuk
                  dengan NIM untuk menyimpan riwayat chat.
                </span>
              </AlertBanner>
            </div>
          </div>
        )}

        {/* Main Scrollable Chat Area */}
        <main className="flex-1 overflow-y-auto px-3.5 py-5 md:px-6">
          <div
            role="log"
            aria-live="polite"
            aria-label="Riwayat pesan percakapan"
            className="mx-auto flex w-full max-w-3xl flex-col gap-4"
          >
            {messages.length === 0 ? (
              <div className="my-auto flex flex-col items-center justify-center py-10 md:py-16 text-center">
                <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-2xl bg-[var(--accent-primary)] text-[var(--text-on-accent)]">
                  <Sparkles className="h-6 w-6" aria-hidden="true" />
                </div>
                <h2 className="text-xl md:text-2xl font-semibold tracking-tight text-[var(--text-primary)]">
                  Halo! Ada yang bisa JuruIF bantu hari ini?
                </h2>
                <p className="mt-2 max-w-xl text-sm leading-relaxed text-[var(--text-secondary)]">
                  Tanyakan informasi akademik dan administrasi Jurusan Teknik
                  Informatika UIN Sunan Gunung Djati Bandung.
                </p>

                <div className="mt-7 flex flex-wrap items-center justify-center gap-2.5">
                  {STARTER_PROMPTS.map((prompt) => (
                    <button
                      key={prompt}
                      type="button"
                      disabled={isSending}
                      onClick={() => void handleSendMessage(prompt)}
                      className="min-h-10 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] px-4 py-2 text-sm font-medium text-[var(--text-primary)] transition-colors hover:border-[var(--accent-primary)] hover:bg-[var(--accent-muted)] disabled:opacity-50 cursor-pointer"
                    >
                      {prompt}
                    </button>
                  ))}
                </div>
              </div>
            ) : (
              messages.map((msg) => (
                <ChatBubble
                  key={msg.id}
                  message={msg}
                  canDelete={isStudent && !msg.id.startsWith("temp-")}
                  onRequestDelete={(messageId) =>
                    setDeleteTarget({ type: "message", messageId })
                  }
                />
              ))
            )}

            {isSending && (
              <div className="flex justify-start" aria-live="polite">
                <div className="inline-flex items-center gap-2.5 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] px-4 py-3 text-sm text-[var(--text-secondary)]">
                  <span className="inline-flex gap-1" aria-hidden="true">
                    <span className="h-2 w-2 rounded-full bg-[var(--accent-alt)] animate-bounce [animation-delay:-0.2s]" />
                    <span className="h-2 w-2 rounded-full bg-[var(--accent-alt)] animate-bounce [animation-delay:-0.1s]" />
                    <span className="h-2 w-2 rounded-full bg-[var(--accent-alt)] animate-bounce" />
                  </span>
                  <span>JuruIF sedang mencari jawaban...</span>
                </div>
              </div>
            )}

            <div ref={threadEndRef} />
          </div>
        </main>

        {/* Sticky Footer Composer + Error Banner */}
        <footer className="sticky bottom-0 z-20 border-t border-[var(--border-default)] bg-[var(--bg-main)]/95 px-3.5 py-3 backdrop-blur-sm md:px-6">
          {bannerError && (
            <div className="mx-auto mb-2.5 max-w-3xl">
              <AlertBanner
                variant={bannerError.variant}
                onDismiss={() => setBannerError(null)}
                action={
                  bannerError.retryable && lastFailedPrompt ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => void handleSendMessage(lastFailedPrompt)}
                    >
                      <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
                      <span>Coba Lagi</span>
                    </Button>
                  ) : undefined
                }
              >
                {bannerError.message}
              </AlertBanner>
            </div>
          )}

          {recommendedQuestions.length > 0 && (
            <div
              data-testid="followup-recommendations"
              aria-label="Rekomendasi pertanyaan lanjutan"
              className="mx-auto mb-2.5 w-full max-w-3xl"
            >
              <div
                data-testid="followup-scroll-container"
                className="no-scrollbar flex flex-nowrap items-center gap-2 overflow-x-auto"
              >
                {recommendedQuestions.map((question) => (
                  <button
                    key={question}
                    type="button"
                    disabled={isSending}
                    title={question}
                    data-testid="followup-chip"
                    onClick={() => void handleSendMessage(question)}
                    className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)] px-3.5 py-1.5 text-left text-xs md:text-[13px] font-medium text-[var(--text-primary)] transition-colors hover:border-[var(--accent-primary)] hover:bg-[var(--accent-muted)] disabled:cursor-not-allowed disabled:opacity-50 cursor-pointer"
                  >
                    <Sparkles
                      className="h-3.5 w-3.5 shrink-0 text-[var(--accent-alt)]"
                      aria-hidden="true"
                    />
                    <span>{question}</span>
                  </button>
                ))}
              </div>
            </div>
          )}

          <ChatComposer
            value={inputValue}
            onChange={setInputValue}
            onSubmit={(trimmed) => void handleSendMessage(trimmed)}
            isSending={isSending}
          />
        </footer>
      </div>

      <AuthModal
        open={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onAuthenticated={(session) => void handleAuthenticated(session)}
      />

      <ConfirmDialog
        open={deleteTarget !== null}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => void handleConfirmDelete()}
        isLoading={isDeleting}
        title={
          deleteTarget?.type === "session"
            ? "Hapus Percakapan"
            : "Hapus Pesan"
        }
        message={
          deleteTarget?.type === "session"
            ? "Hapus percakapan ini? Riwayat yang dihapus tidak dapat dikembalikan."
            : "Hapus pesan ini? Pesan yang dihapus tidak dapat dikembalikan."
        }
      />
    </div>
  );
}
