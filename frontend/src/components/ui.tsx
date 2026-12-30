"use client";

import type { ButtonHTMLAttributes, InputHTMLAttributes, ReactNode } from "react";
import type { DocumentStatus } from "@/lib/types";

type Variant = "primary" | "ghost" | "danger" | "quiet";

const VARIANTS: Record<Variant, string> = {
  primary: "bg-paper text-ink hover:bg-amber disabled:bg-paper/40",
  ghost: "border border-line-strong text-paper hover:border-paper disabled:opacity-40",
  danger: "border border-rust/50 text-rust hover:bg-rust hover:text-ink disabled:opacity-40",
  quiet: "text-paper-dim hover:text-paper disabled:opacity-40",
};

export function Button({
  variant = "primary",
  busy = false,
  className = "",
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; busy?: boolean }) {
  return (
    <button
      {...props}
      disabled={props.disabled || busy}
      className={`inline-flex items-center justify-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold transition-colors disabled:cursor-not-allowed ${VARIANTS[variant]} ${className}`}
    >
      {busy && <Spinner />}
      {children}
    </button>
  );
}

export function Field({
  label,
  hint,
  className = "",
  ...props
}: InputHTMLAttributes<HTMLInputElement> & { label: string; hint?: string }) {
  return (
    <label className={`block ${className}`}>
      <span className="font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim">{label}</span>
      <input
        {...props}
        className="mt-2 block w-full border-b border-line-strong bg-transparent py-2.5 text-lg text-paper outline-none transition-colors placeholder:text-paper-faint focus:border-amber"
      />
      {hint && <span className="mt-1.5 block text-xs text-paper-faint">{hint}</span>}
    </label>
  );
}

export function Spinner({ className = "" }: { className?: string }) {
  return (
    <span
      aria-hidden
      className={`inline-block h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent ${className}`}
    />
  );
}

export function Eyebrow({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <p className={`font-mono text-[11px] uppercase tracking-[0.18em] text-paper-dim ${className}`}>
      {children}
    </p>
  );
}

export function ErrorNote({ children, onDismiss }: { children: ReactNode; onDismiss?: () => void }) {
  return (
    <div role="alert" className="flex items-start justify-between gap-4 border-l-2 border-rust bg-rust/10 px-4 py-3 text-sm text-paper">
      <span>{children}</span>
      {onDismiss && (
        <button onClick={onDismiss} className="text-paper-dim hover:text-paper" aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

const STATUS_STYLE: Record<DocumentStatus, string> = {
  queued: "text-paper-dim border-line-strong",
  processing: "text-amber border-amber/50",
  ready: "text-moss border-moss/40",
  failed: "text-rust border-rust/50",
};

export function StatusPill({ status }: { status: DocumentStatus }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 font-mono text-[10px] uppercase tracking-[0.14em] ${STATUS_STYLE[status]}`}
    >
      {(status === "processing" || status === "queued") && (
        <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
      )}
      {status}
    </span>
  );
}

export function PageTitle({ eyebrow, title, children }: { eyebrow: string; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-end justify-between gap-6 border-b border-line pb-6">
      <div>
        <Eyebrow>{eyebrow}</Eyebrow>
        <h1 className="mt-2 font-display text-5xl leading-none tracking-tight sm:text-6xl">{title}</h1>
      </div>
      {children}
    </div>
  );
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

export function formatWhen(iso: string): string {
  const d = new Date(iso);
  const diff = (Date.now() - d.getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return d.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
