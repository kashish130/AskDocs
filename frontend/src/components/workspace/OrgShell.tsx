"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { createContext, use, useCallback, useEffect, useState } from "react";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import type { Org } from "@/lib/types";
import { Spinner } from "@/components/ui";

interface OrgValue {
  org: Org;
  isOwner: boolean;
  /** Bumped after actions that change usage (asking, uploading), so meters refresh. */
  usageVersion: number;
  touchUsage: () => void;
}

const OrgContext = createContext<OrgValue | null>(null);

export function useOrg(): OrgValue {
  const ctx = use(OrgContext);
  if (!ctx) throw new Error("useOrg must be used inside <OrgShell>");
  return ctx;
}

const NAV = [
  { href: "", label: "Ask", hint: "Questions & threads" },
  { href: "/documents", label: "Documents", hint: "The library" },
  { href: "/members", label: "Members", hint: "Who has a key" },
  { href: "/usage", label: "Usage", hint: "Plan & limits" },
];

export function OrgShell({ children }: { children: React.ReactNode }) {
  const { orgId } = useParams<{ orgId: string }>();
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  // Results are tagged with the orgId they belong to, so switching rooms shows
  // "loading" straight away without resetting state inside the effect.
  const [loaded, setLoaded] = useState<{ id: string; org: Org } | null>(null);
  const [orgs, setOrgs] = useState<Org[]>([]);
  const [failed, setFailed] = useState<{ id: string; status: number; message: string } | null>(null);
  // The menu remembers which page it was opened on, so it closes itself after navigating.
  const [menuPath, setMenuPath] = useState<string | null>(null);
  const menuOpen = menuPath === pathname;
  const org = loaded?.id === orgId ? loaded.org : null;
  const error = failed?.id === orgId ? failed : null;
  const [usageVersion, setUsageVersion] = useState(0);
  const touchUsage = useCallback(() => setUsageVersion((v) => v + 1), []);

  useEffect(() => {
    let alive = true;
    api
      .getOrg(orgId)
      .then((o) => alive && setLoaded({ id: orgId, org: o }))
      .catch((e) => alive && setFailed({ id: orgId, status: e instanceof ApiError ? e.status : 0, message: errorMessage(e) }));
    api
      .listOrgs()
      .then((list) => alive && setOrgs(list))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [orgId]);

  if (error) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-6 px-6 text-center">
        <p className="font-display text-5xl">
          {error.status === 404 || error.status === 422 ? "No such room." : "Couldn't open this room."}
        </p>
        <p className="max-w-md text-paper-dim">
          {error.status === 404 || error.status === 422
            ? "It doesn't exist, or you're not a member of it."
            : error.message}
        </p>
        <Link href="/workspace" className="font-mono text-xs uppercase tracking-[0.16em] text-amber">
          ← Back to your organisations
        </Link>
      </div>
    );
  }

  if (!org) {
    return (
      <div className="flex min-h-dvh items-center justify-center gap-3 text-paper-dim">
        <Spinner className="text-amber" /> Opening room…
      </div>
    );
  }

  const base = `/workspace/${org.id}`;
  const value: OrgValue = { org, isOwner: org.role === "owner", usageVersion, touchUsage };

  const rail = (
    <div className="flex h-full flex-col">
      <Link href="/" className="font-display text-2xl">
        AskDocs
      </Link>

      <div className="mt-10">
        <label className="font-mono text-[10px] uppercase tracking-[0.18em] text-paper-faint" htmlFor="org-switch">
          Room
        </label>
        <div className="relative mt-2">
          <select
            id="org-switch"
            value={org.id}
            onChange={(e) => {
              router.push(e.target.value === "__all" ? "/workspace" : `/workspace/${e.target.value}`);
            }}
            className="w-full appearance-none border-b border-line-strong bg-transparent py-2 pr-6 font-display text-2xl outline-none focus:border-amber"
          >
            {(orgs.length ? orgs : [org]).map((o) => (
              <option key={o.id} value={o.id} className="bg-ink-2 font-sans text-base">
                {o.name}
              </option>
            ))}
            <option value="__all" className="bg-ink-2 font-sans text-base">
              All organisations / new…
            </option>
          </select>
          <span aria-hidden className="pointer-events-none absolute right-0 top-3 text-paper-dim">
            ↓
          </span>
        </div>
        <p className="mt-2 font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">
          You are {org.role === "owner" ? "an owner" : "a member"}
        </p>
      </div>

      <nav aria-label="Sections" className="mt-10 space-y-1">
        {NAV.map((item, i) => {
          const href = `${base}${item.href}`;
          const active = item.href ? pathname.startsWith(href) : pathname === base;
          return (
            <Link
              key={item.label}
              href={href}
              aria-current={active ? "page" : undefined}
              className={`group flex items-baseline gap-3 border-l-2 py-2.5 pl-4 transition-colors ${
                active ? "border-amber text-paper" : "border-transparent text-paper-dim hover:text-paper"
              }`}
            >
              <span className="font-mono text-[10px] text-paper-faint">0{i + 1}</span>
              <span className="text-lg font-medium">{item.label}</span>
              <span className="ml-auto hidden text-xs text-paper-faint xl:inline">{item.hint}</span>
            </Link>
          );
        })}
      </nav>

      <div className="mt-auto border-t border-line pt-5">
        <p className="truncate font-mono text-xs text-paper-dim" title={user?.email}>
          {user?.email}
        </p>
        <button onClick={logout} className="mt-2 text-sm text-paper-faint hover:text-paper">
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <OrgContext value={value}>
      <div className="min-h-dvh lg:grid lg:grid-cols-[17rem_1fr]">
        {/* desktop rail */}
        <aside className="sticky top-0 hidden h-dvh border-r border-line px-7 py-8 lg:block">{rail}</aside>

        {/* mobile bar */}
        <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-ink/95 px-5 py-4 backdrop-blur lg:hidden">
          <Link href="/" className="font-display text-xl">
            AskDocs
          </Link>
          <span className="truncate px-3 font-display text-lg text-paper-dim">{org.name}</span>
          <button
            onClick={() => setMenuPath(menuOpen ? null : pathname)}
            aria-expanded={menuOpen}
            aria-controls="mobile-rail"
            className="font-mono text-[11px] uppercase tracking-[0.16em]"
          >
            {menuOpen ? "Close" : "Menu"}
          </button>
        </div>
        {menuOpen && (
          <div id="mobile-rail" className="fixed inset-0 top-[61px] z-20 bg-ink px-6 py-8 lg:hidden">
            {rail}
          </div>
        )}

        <main className="min-w-0">{children}</main>
      </div>
    </OrgContext>
  );
}
