"use client";

import { useEffect, useState } from "react";
import { Moon, Sun } from "lucide-react";
import {
  applyTheme,
  getActiveTheme,
  toggleThemeMode,
  type ThemeMode,
} from "@/lib/theme";

export function ThemeInitializer() {
  useEffect(() => {
    applyTheme(getActiveTheme(), false);
  }, []);
  return null;
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<ThemeMode>("dark");

  useEffect(() => {
    setTheme(getActiveTheme());
  }, []);

  const handleToggle = () => {
    const next = toggleThemeMode(theme);
    setTheme(next);
    applyTheme(next);
  };

  const label =
    theme === "dark" ? "Ubah ke Mode Terang" : "Ubah ke Mode Gelap";

  return (
    <button
      type="button"
      onClick={handleToggle}
      data-testid="theme-toggle-btn"
      aria-label={label}
      title={label}
      className="inline-flex min-h-10 min-w-10 items-center justify-center gap-1.5 rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] px-2.5 text-xs font-medium text-[var(--text-primary)] transition-colors hover:border-[var(--accent-alt)] hover:bg-[var(--accent-muted)] cursor-pointer"
    >
      {theme === "dark" ? (
        <Sun className="h-4 w-4 text-[var(--accent-primary)]" aria-hidden="true" />
      ) : (
        <Moon className="h-4 w-4 text-[var(--text-primary)]" aria-hidden="true" />
      )}
      <span className="hidden sm:inline">
        {theme === "dark" ? "Mode Terang" : "Mode Gelap"}
      </span>
    </button>
  );
}
