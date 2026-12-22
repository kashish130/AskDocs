"use client";

import { motion } from "motion/react";
import { useEffect, useState } from "react";
import { ErrorNote, PageTitle, Spinner } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { Usage } from "@/lib/types";
import { useOrg } from "./OrgShell";

export function UsageView() {
  const { org, usageVersion } = useOrg();
  const [usage, setUsage] = useState<Usage | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api
      .usage(org.id)
      .then((u) => alive && setUsage(u))
      .catch((e) => alive && setError(errorMessage(e)));
    return () => {
      alive = false;
    };
  }, [org.id, usageVersion]);

  const resets = usage ? nextMonth(usage.period_start) : null;

  return (
    <div className="min-h-dvh px-5 py-10 sm:px-10">
      <PageTitle eyebrow={`${org.name} · this month`} title="Usage" />

      {error && (
        <div className="mt-6">
          <ErrorNote>{error}</ErrorNote>
        </div>
      )}

      {!usage && !error && (
        <p className="mt-10 flex items-center gap-3 text-paper-dim">
          <Spinner /> Counting…
        </p>
      )}

      {usage && (
        <>
          <div className="mt-6 flex flex-wrap items-baseline gap-x-8 gap-y-2 font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim">
            <span>
              Plan <span className="text-amber">{usage.plan}</span>
            </span>
            <span>Since {new Date(usage.period_start).toLocaleDateString(undefined, { day: "numeric", month: "short" })}</span>
            {resets && <span>Resets {resets}</span>}
          </div>

          <div className="mt-12 grid gap-12 md:grid-cols-2">
            <Meter label="Questions asked" used={usage.questions_used} limit={usage.questions_limit} />
            <Meter label="Documents stored" used={usage.documents_used} limit={usage.documents_limit} />
          </div>

          <div className="mt-16 grid gap-px border border-line bg-line sm:grid-cols-3">
            <Stat label="Prompt tokens" value={usage.prompt_tokens} />
            <Stat label="Answer tokens" value={usage.completion_tokens} />
            <Stat label="Total tokens" value={usage.prompt_tokens + usage.completion_tokens} />
          </div>

          <p className="mt-8 max-w-xl text-sm text-paper-faint">
            Questions that find nothing in your documents never reach the language model, so they cost no tokens.
            Each person can also ask a limited number of questions per minute.
          </p>
        </>
      )}
    </div>
  );
}

function Meter({ label, used, limit }: { label: string; used: number; limit: number }) {
  const share = limit > 0 ? Math.min(1, used / limit) : 0;
  const tone = share >= 1 ? "bg-rust" : share >= 0.8 ? "bg-amber" : "bg-paper";
  return (
    <section>
      <h2 className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper-dim">{label}</h2>
      <p className="mt-3 font-display text-7xl leading-none tracking-tight">
        {used.toLocaleString()}
        <span className="text-3xl text-paper-faint"> / {limit.toLocaleString()}</span>
      </p>
      <div
        className="mt-5 h-1.5 w-full bg-line"
        role="meter"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuenow={used}
      >
        <motion.div
          className={`h-full origin-left ${tone}`}
          initial={{ scaleX: 0 }}
          animate={{ scaleX: share }}
          transition={{ duration: 1.1, ease: [0.16, 1, 0.3, 1] }}
        />
      </div>
      <p className="mt-2 text-sm text-paper-faint">
        {share >= 1 ? "Limit reached for this period." : `${(limit - used).toLocaleString()} left`}
      </p>
    </section>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="bg-ink px-6 py-6">
      <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-paper-faint">{label}</p>
      <p className="mt-2 font-display text-4xl tracking-tight">{value.toLocaleString()}</p>
    </div>
  );
}

function nextMonth(periodStart: string): string {
  const d = new Date(periodStart);
  const next = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 1));
  return next.toLocaleDateString(undefined, { day: "numeric", month: "short" });
}
