/**
 * Ephemeral Guest Chat storage strictly using browser sessionStorage
 * (docs/UI_UX_DESIGN.md Section 4.4, FR-AUTH-02).
 * Never persists to localStorage or Supabase.
 */

import type { ChatMessageItem } from "../types/api";

export const GUEST_MESSAGES_STORAGE_KEY = "juruif_guest_messages";

export interface StorageLike {
  getItem(key: string): string | null;
  setItem(key: string, value: string): void;
  removeItem(key: string): void;
}

function getDefaultStorage(): StorageLike | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return window.sessionStorage;
  } catch {
    return null;
  }
}

export function loadGuestMessages(
  storage: StorageLike | null = getDefaultStorage(),
): ChatMessageItem[] {
  if (!storage) {
    return [];
  }
  try {
    const raw = storage.getItem(GUEST_MESSAGES_STORAGE_KEY);
    if (!raw) {
      return [];
    }
    const parsed: unknown = JSON.parse(raw);
    if (!Array.isArray(parsed)) {
      return [];
    }
    return parsed.filter(
      (item): item is ChatMessageItem =>
        typeof item === "object" &&
        item !== null &&
        typeof (item as ChatMessageItem).id === "string" &&
        ((item as ChatMessageItem).sender === "user" ||
          (item as ChatMessageItem).sender === "assistant") &&
        typeof (item as ChatMessageItem).content === "string",
    );
  } catch {
    return [];
  }
}

export function saveGuestMessages(
  messages: ChatMessageItem[],
  storage: StorageLike | null = getDefaultStorage(),
): void {
  if (!storage) {
    return;
  }
  try {
    storage.setItem(GUEST_MESSAGES_STORAGE_KEY, JSON.stringify(messages));
  } catch {
    // Ignore quota errors on ephemeral guest storage
  }
}

export function clearGuestMessages(
  storage: StorageLike | null = getDefaultStorage(),
): void {
  if (!storage) {
    return;
  }
  try {
    storage.removeItem(GUEST_MESSAGES_STORAGE_KEY);
  } catch {
    // Ignore storage removal errors
  }
}
