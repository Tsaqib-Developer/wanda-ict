import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

import { resolveInitialTheme, toggleThemeMode } from "../src/lib/theme.ts";
import {
  clearGuestMessages,
  GUEST_MESSAGES_STORAGE_KEY,
  loadGuestMessages,
  saveGuestMessages,
  type StorageLike,
} from "../src/lib/guest-storage.ts";
import {
  clearStoredAuthSession,
  getStoredAuthSession,
  saveStoredAuthSession,
  validateNim,
  validatePassword,
} from "../src/lib/auth.ts";
import { mapApiErrorToIndonesian } from "../src/lib/api-client.ts";

function createMemoryStorage(): StorageLike {
  const store = new Map<string, string>();
  return {
    getItem: (key) => store.get(key) ?? null,
    setItem: (key, value) => {
      store.set(key, value);
    },
    removeItem: (key) => {
      store.delete(key);
    },
  };
}

function collectSourceFiles(dir: string): string[] {
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...collectSourceFiles(full));
    } else if (entry.name.endsWith(".ts") || entry.name.endsWith(".tsx")) {
      results.push(full);
    }
  }
  return results;
}

test("Dual-Theme resolution defaults to dark and respects stored/system preference", () => {
  assert.equal(resolveInitialTheme(null, false), "dark");
  assert.equal(resolveInitialTheme(null, true), "light");
  assert.equal(resolveInitialTheme("dark", true), "dark");
  assert.equal(resolveInitialTheme("light", false), "light");
  assert.equal(resolveInitialTheme("invalid", false), "dark");
  assert.equal(toggleThemeMode("dark"), "light");
  assert.equal(toggleThemeMode("light"), "dark");
});

test("Guest chat storage isolates messages in sessionStorage-like store and handles invalid JSON", () => {
  const storage = createMemoryStorage();
  assert.deepEqual(loadGuestMessages(storage), []);

  const sample = [
    {
      id: "m1",
      sender: "user" as const,
      content: "Syarat pengajuan judul skripsi?",
      predicted_intent_code: null,
      confidence: null,
      is_in_scope: null,
      created_at: "2026-11-24T00:00:00Z",
    },
  ];
  saveGuestMessages(sample, storage);
  assert.equal(loadGuestMessages(storage).length, 1);
  assert.equal(loadGuestMessages(storage)[0].content, sample[0].content);

  storage.setItem(GUEST_MESSAGES_STORAGE_KEY, "{not-valid-json");
  assert.deepEqual(loadGuestMessages(storage), []);

  clearGuestMessages(storage);
  assert.deepEqual(loadGuestMessages(storage), []);
});

test("NIM and password validators enforce approved security bounds", () => {
  assert.equal(validateNim("12345678"), null);
  assert.equal(validateNim("123456789012345"), null);
  assert.ok(validateNim("1234567"));
  assert.ok(validateNim("1234567890123456"));
  assert.ok(validateNim("1234abcd"));

  assert.equal(validatePassword("StrongPass123"), null);
  assert.ok(validatePassword("short"));
  assert.ok(validatePassword("a".repeat(129)));
});

test("Stored auth session saves, reads, and clears cleanly", () => {
  const storage = createMemoryStorage();
  assert.equal(getStoredAuthSession(storage), null);

  const session = {
    access_token: "jwt-token",
    refresh_token: "refresh-token",
    user: { id: "u-1", role: "student" as const, nim: "1234567890", full_name: "Budi" },
  };
  saveStoredAuthSession(session, storage);
  assert.deepEqual(getStoredAuthSession(storage), session);

  clearStoredAuthSession(storage);
  assert.equal(getStoredAuthSession(storage), null);
});

test("API error mapper returns Bahasa Indonesia messages for all documented HTTP codes", () => {
  assert.match(mapApiErrorToIndonesian(400, "INVALID_CSV"), /CSV/i);
  assert.match(mapApiErrorToIndonesian(401, "INVALID_CREDENTIALS"), /kata sandi/i);
  assert.match(mapApiErrorToIndonesian(401, "UNAUTHORIZED"), /Sesi Anda telah berakhir/i);
  assert.match(mapApiErrorToIndonesian(403, "FORBIDDEN"), /izin/i);
  assert.match(mapApiErrorToIndonesian(404, "SESSION_NOT_FOUND"), /tidak ditemukan/i);
  assert.match(mapApiErrorToIndonesian(409, "NIM_ALREADY_REGISTERED"), /NIM ini sudah terdaftar/i);
  assert.match(mapApiErrorToIndonesian(409, "TRAINING_JOB_ALREADY_RUNNING"), /retraining/i);
  assert.match(mapApiErrorToIndonesian(413), /5 MB/i);
  assert.match(mapApiErrorToIndonesian(429), /Terlalu banyak permintaan/i);
  assert.match(mapApiErrorToIndonesian(503, "ML_SERVICE_UNAVAILABLE"), /tidak tersedia/i);
});

test("Frontend source obeys security guardrails and exposes required Student data-testid hooks", () => {
  const srcRoot = path.resolve(process.cwd(), "src");
  const files = collectSourceFiles(srcRoot);
  assert.ok(files.length > 0);

  let combined = "";
  for (const file of files) {
    const content = fs.readFileSync(file, "utf-8");
    assert.equal(
      content.includes("dangerouslySetInnerHTML"),
      false,
      `Forbidden dangerouslySetInnerHTML found in ${file}`,
    );
    assert.equal(
      content.includes("SUPABASE_SERVICE_ROLE_KEY"),
      false,
      `Forbidden SUPABASE_SERVICE_ROLE_KEY found in ${file}`,
    );
    assert.equal(
      content.includes("INTERNAL_ML_API_KEY"),
      false,
      `Forbidden INTERNAL_ML_API_KEY found in ${file}`,
    );
    combined += `\n${content}`;
  }

  const requiredStudentTestIds = [
    "chat-input",
    "chat-send-btn",
    "chat-message-user",
    "chat-message-assistant",
    "chat-oos-badge",
    "guest-mode-banner",
    "new-chat-btn",
    "theme-toggle-btn",
    "open-auth-modal-btn",
    "auth-nim-input",
    "auth-password-input",
    "auth-submit-btn",
    "history-sidebar",
    "history-session-item",
    "delete-session-btn",
    "confirm-delete-btn",
  ];

  for (const id of requiredStudentTestIds) {
    assert.ok(
      combined.includes(id),
      `Missing required Student data-testid: ${id}`,
    );
  }
});
