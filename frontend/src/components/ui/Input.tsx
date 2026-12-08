import type {
  InputHTMLAttributes,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from "react";

interface BaseFieldProps {
  label: string;
  id: string;
  error?: string | null;
  helperText?: string;
}

interface InputProps
  extends BaseFieldProps,
    Omit<InputHTMLAttributes<HTMLInputElement>, "id"> {}

export function Input({
  label,
  id,
  error,
  helperText,
  className = "",
  ...rest
}: InputProps) {
  return (
    <div className="space-y-1.5">
      <label
        htmlFor={id}
        className="block text-sm font-medium text-[var(--text-primary)]"
      >
        {label}
      </label>
      <input
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : helperText ? `${id}-help` : undefined}
        className={`w-full rounded-lg border bg-[var(--bg-main)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] transition-colors disabled:opacity-60 ${
          error
            ? "border-[var(--semantic-danger)]"
            : "border-[var(--border-default)] focus:border-[var(--accent-alt)]"
        } ${className}`}
        {...rest}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs text-[var(--semantic-danger)]">
          {error}
        </p>
      )}
      {!error && helperText && (
        <p id={`${id}-help`} className="text-xs text-[var(--text-secondary)]">
          {helperText}
        </p>
      )}
    </div>
  );
}

interface TextareaProps
  extends BaseFieldProps,
    Omit<TextareaHTMLAttributes<HTMLTextAreaElement>, "id"> {
  charCount?: number;
  maxChars?: number;
}

export function Textarea({
  label,
  id,
  error,
  helperText,
  charCount,
  maxChars,
  className = "",
  ...rest
}: TextareaProps) {
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between gap-2">
        <label
          htmlFor={id}
          className="block text-sm font-medium text-[var(--text-primary)]"
        >
          {label}
        </label>
        {charCount !== undefined && maxChars !== undefined && (
          <span
            className={`font-mono text-xs ${
              charCount > maxChars
                ? "text-[var(--semantic-danger)]"
                : "text-[var(--text-secondary)]"
            }`}
          >
            {charCount.toLocaleString("id-ID")} / {maxChars.toLocaleString("id-ID")}
          </span>
        )}
      </div>
      <textarea
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : helperText ? `${id}-help` : undefined}
        className={`w-full rounded-lg border bg-[var(--bg-main)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] transition-colors disabled:opacity-60 ${
          error
            ? "border-[var(--semantic-danger)]"
            : "border-[var(--border-default)] focus:border-[var(--accent-alt)]"
        } ${className}`}
        {...rest}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs text-[var(--semantic-danger)]">
          {error}
        </p>
      )}
      {!error && helperText && (
        <p id={`${id}-help`} className="text-xs text-[var(--text-secondary)]">
          {helperText}
        </p>
      )}
    </div>
  );
}

interface SelectProps
  extends BaseFieldProps,
    Omit<SelectHTMLAttributes<HTMLSelectElement>, "id"> {}

export function Select({
  label,
  id,
  error,
  helperText,
  className = "",
  children,
  ...rest
}: SelectProps) {
  return (
    <div className="space-y-1.5">
      <label
        htmlFor={id}
        className="block text-sm font-medium text-[var(--text-primary)]"
      >
        {label}
      </label>
      <select
        id={id}
        aria-invalid={Boolean(error)}
        aria-describedby={error ? `${id}-error` : helperText ? `${id}-help` : undefined}
        className={`w-full rounded-lg border bg-[var(--bg-main)] px-3 py-2 text-sm text-[var(--text-primary)] transition-colors disabled:opacity-60 ${
          error
            ? "border-[var(--semantic-danger)]"
            : "border-[var(--border-default)] focus:border-[var(--accent-alt)]"
        } ${className}`}
        {...rest}
      >
        {children}
      </select>
      {error && (
        <p id={`${id}-error`} role="alert" className="text-xs text-[var(--semantic-danger)]">
          {error}
        </p>
      )}
      {!error && helperText && (
        <p id={`${id}-help`} className="text-xs text-[var(--text-secondary)]">
          {helperText}
        </p>
      )}
    </div>
  );
}
