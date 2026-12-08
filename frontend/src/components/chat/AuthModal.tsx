"use client";

import { useState, type FormEvent } from "react";
import { Modal } from "@/components/ui/Modal";
import { Input } from "@/components/ui/Input";
import { Button } from "@/components/ui/Button";
import { AlertBanner } from "@/components/ui/AlertBanner";
import { ApiError, apiClient } from "@/lib/api-client";
import {
  saveStoredAuthSession,
  validateNim,
  validatePassword,
  type StoredAuthSession,
} from "@/lib/auth";

interface AuthModalProps {
  open: boolean;
  onClose: () => void;
  onAuthenticated: (session: StoredAuthSession) => void;
}

type AuthTab = "login" | "register";

export function AuthModal({ open, onClose, onAuthenticated }: AuthModalProps) {
  const [tab, setTab] = useState<AuthTab>("login");
  const [nim, setNim] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [nimError, setNimError] = useState<string | null>(null);
  const [passwordError, setPasswordError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const resetErrors = () => {
    setNimError(null);
    setPasswordError(null);
    setFormError(null);
  };

  const handleTabChange = (nextTab: AuthTab) => {
    setTab(nextTab);
    resetErrors();
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    resetErrors();

    const nimValidation = validateNim(nim);
    const pwValidation = validatePassword(password);
    if (nimValidation) setNimError(nimValidation);
    if (pwValidation) setPasswordError(pwValidation);
    if (nimValidation || pwValidation) return;

    setIsSubmitting(true);
    try {
      const response =
        tab === "login"
          ? await apiClient.login({
              identifier: nim.trim(),
              password,
            })
          : await apiClient.registerStudent({
              nim: nim.trim(),
              password,
              full_name: fullName.trim() || null,
            });

      const session: StoredAuthSession = {
        access_token: response.access_token,
        refresh_token: response.refresh_token,
        user: response.user,
      };
      saveStoredAuthSession(session);
      setNim("");
      setFullName("");
      setPassword("");
      onAuthenticated(session);
      onClose();
    } catch (err) {
      if (err instanceof ApiError) {
        setFormError(err.message);
      } else {
        setFormError("Terjadi kesalahan saat memproses autentikasi.");
      }
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <Modal
      open={open}
      onClose={onClose}
      title={tab === "login" ? "Masuk dengan NIM" : "Daftar Akun Mahasiswa"}
      description="Masuk dengan NIM untuk menyimpan dan mengelola riwayat percakapan Anda secara pribadi."
      maxWidthClass="max-w-md"
    >
      <div
        role="tablist"
        aria-label="Pilih mode autentikasi"
        className="mb-4 grid grid-cols-2 gap-1 rounded-lg border border-[var(--border-default)] bg-[var(--bg-main)] p-1"
      >
        <button
          type="button"
          role="tab"
          aria-selected={tab === "login"}
          onClick={() => handleTabChange("login")}
          className={`min-h-9 rounded-md text-sm font-medium transition-colors cursor-pointer ${
            tab === "login"
              ? "bg-[var(--accent-primary)] text-[var(--text-on-accent)] font-semibold"
              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          Masuk
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "register"}
          onClick={() => handleTabChange("register")}
          className={`min-h-9 rounded-md text-sm font-medium transition-colors cursor-pointer ${
            tab === "register"
              ? "bg-[var(--accent-primary)] text-[var(--text-on-accent)] font-semibold"
              : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
          }`}
        >
          Daftar
        </button>
      </div>

      {formError && (
        <AlertBanner variant="danger" className="mb-4">
          {formError}
        </AlertBanner>
      )}

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        <Input
          id="auth-nim-input"
          data-testid="auth-nim-input"
          label="NIM"
          inputMode="numeric"
          autoComplete="username"
          placeholder="Contoh: 1234567890"
          value={nim}
          onChange={(e) => setNim(e.target.value)}
          error={nimError}
          helperText="Masukkan 8–15 digit angka NIM Anda."
          required
        />

        {tab === "register" && (
          <Input
            id="auth-fullname-input"
            label="Nama Lengkap (Opsional)"
            autoComplete="name"
            placeholder="Contoh: Ahmad Fauzi"
            maxLength={120}
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
          />
        )}

        <Input
          id="auth-password-input"
          data-testid="auth-password-input"
          type="password"
          label="Kata Sandi"
          autoComplete={tab === "login" ? "current-password" : "new-password"}
          placeholder="Minimal 8 karakter"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          error={passwordError}
          required
        />

        <div className="flex items-center justify-end gap-2 pt-2">
          <Button variant="secondary" onClick={onClose} disabled={isSubmitting}>
            Batal
          </Button>
          <Button
            type="submit"
            variant="primary"
            isLoading={isSubmitting}
            data-testid="auth-submit-btn"
          >
            {tab === "login" ? "Masuk" : "Daftar"}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
