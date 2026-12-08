/**
 * Client-side authentication state helpers for optional Student NIM auth
 * and Admin Email auth.
 */

import type { UserProfile } from "../types/api";

export const AUTH_STORAGE_KEY = "juruif_auth_session";
export const NIM_REGEX = /^[0-9]{8,15}$/;

export interface StoredAuthSession {
  access_token: string;
  refresh_token: string;
  user: UserProfile;
}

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
    return window.localStorage;
  } catch {
    return null;
  }
}

export function validateNim(nim: string): string | null {
  const trimmed = nim.trim();
  if (!NIM_REGEX.test(trimmed)) {
    return "NIM harus berupa 8–15 digit angka.";
  }
  return null;
}

export function validatePassword(password: string): string | null {
  if (password.length < 8) {
    return "Kata sandi minimal 8 karakter.";
  }
  if (password.length > 128) {
    return "Kata sandi maksimal 128 karakter.";
  }
  return null;
}

export function getStoredAuthSession(
  storage: StorageLike | null = getDefaultStorage(),
): StoredAuthSession | null {
  if (!storage) {
    return null;
  }
  try {
    const raw = storage.getItem(AUTH_STORAGE_KEY);
    if (!raw) {
      return null;
    }
    const parsed: unknown = JSON.parse(raw);
    if (
      typeof parsed === "object" &&
      parsed !== null &&
      typeof (parsed as StoredAuthSession).access_token === "string" &&
      typeof (parsed as StoredAuthSession).user?.id === "string" &&
      ((parsed as StoredAuthSession).user?.role === "student" ||
        (parsed as StoredAuthSession).user?.role === "admin")
    ) {
      return parsed as StoredAuthSession;
    }
    return null;
  } catch {
    return null;
  }
}

export function saveStoredAuthSession(
  session: StoredAuthSession,
  storage: StorageLike | null = getDefaultStorage(),
): void {
  if (!storage) {
    return;
  }
  try {
    storage.setItem(AUTH_STORAGE_KEY, JSON.stringify(session));
  } catch {
    // Ignore storage write errors
  }
}

export function clearStoredAuthSession(
  storage: StorageLike | null = getDefaultStorage(),
): void {
  if (!storage) {
    return;
  }
  try {
    storage.removeItem(AUTH_STORAGE_KEY);
  } catch {
    // Ignore storage removal errors
  }
}
