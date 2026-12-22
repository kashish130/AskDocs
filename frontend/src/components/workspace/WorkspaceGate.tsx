"use client";

import { use } from "react";
import { browser } from "react-dom";
import { AuthProvider, useAuth } from "@/lib/auth";
import { Spinner } from "@/components/ui";
import { AuthScreen } from "./AuthScreen";

/**
 * Everything under /workspace depends on the login token stored in this browser,
 * so it renders in the browser only (the server sends the loading fallback).
 */
export function WorkspaceGate({ children }: { children: React.ReactNode }) {
  use(browser("The workspace reads the login token from localStorage."));
  return (
    <AuthProvider>
      <Gate>{children}</Gate>
    </AuthProvider>
  );
}

function Gate({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  if (status === "loading") return <FullScreenLoading />;
  if (status === "anon") return <AuthScreen />;
  return <>{children}</>;
}

export function FullScreenLoading({ label = "Opening the reading room" }: { label?: string }) {
  return (
    <div className="flex min-h-dvh items-center justify-center gap-3 font-mono text-[11px] uppercase tracking-[0.18em] text-paper-dim">
      <Spinner className="text-amber" />
      {label}
    </div>
  );
}
