/**
 * Dual-Theme persistence & resolution helper (Dark Mode default + Light Mode).
 * Persists user preference in localStorage under `juruif_theme` with
 * `prefers-color-scheme` fallback (docs/UI_UX_DESIGN.md Section 3.1).
 */

export type ThemeMode = "dark" | "light";

export const THEME_STORAGE_KEY = "juruif_theme";

export function resolveInitialTheme(
  stored: string | null,
  prefersLight: boolean,
): ThemeMode {
  if (stored === "dark" || stored === "light") {
    return stored;
  }
  return prefersLight ? "light" : "dark";
}

export function getActiveTheme(): ThemeMode {
  if (typeof window === "undefined") {
    return "dark";
  }
  const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
  const prefersLight =
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: light)").matches;
  return resolveInitialTheme(stored, prefersLight);
}

export function applyTheme(theme: ThemeMode, persist = true): void {
  if (typeof document === "undefined") {
    return;
  }
  const root = document.documentElement;
  if (theme === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
  if (persist && typeof window !== "undefined") {
    window.localStorage.setItem(THEME_STORAGE_KEY, theme);
  }
}

export function toggleThemeMode(current: ThemeMode): ThemeMode {
  return current === "dark" ? "light" : "dark";
}
