"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AnswerText } from "@/components/answer/AnswerText";
import { Button, ErrorNote, Eyebrow, Spinner, formatWhen } from "@/components/ui";
import { api, errorMessage } from "@/lib/api";
import type { Citation, Conversation, Message } from "@/lib/types";
import { useOrg } from "./OrgShell";

type Mode = "thread" | "quick";

interface Turn {
  key: string;
  question: string;
  status: "pending" | "done" | "error";
  answer?: { content: string; found: boolean; citations: Citation[] };
  error?: string;
}

function pairMessages(messages: Message[]): Turn[] {
  const turns: Turn[] = [];
  for (const m of messages) {
    if (m.role === "user") {
      turns.push({ key: m.id, question: m.content, status: "pending" });
    } else {
      const last = turns[turns.length - 1];
      const answer = { content: m.content, found: m.found ?? false, citations: m.citations };
      if (last && last.status === "pending") {
        last.status = "done";
        last.answer = answer;
      }
    }
  }
  // A question without a stored answer can't be pending forever after a reload.
  return turns.map((t) => (t.status === "pending" ? { ...t, status: "error", error: "No answer was saved." } : t));
}

const SUGGESTIONS = [
  "Summarise the main points of our policies.",
  "What are the deadlines mentioned in the documents?",
  "Who needs to approve large expenses?",
];

export function AskView() {
  const { org, touchUsage } = useOrg();
  const [mode, setMode] = useState<Mode>("thread");
  const [conversations, setConversations] = useState<Conversation[] | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [threadTurns, setThreadTurns] = useState<Turn[]>([]);
  const [quickTurns, setQuickTurns] = useState<Turn[]>([]);
  const [loadingThread, setLoadingThread] = useState(false);
  const [readyDocs, setReadyDocs] = useState<number | null>(null);
  const [source, setSource] = useState<Citation | null>(null);
  const [listOpen, setListOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [k, setK] = useState(5);
  const endRef = useRef<HTMLDivElement>(null);

  const turns = mode === "thread" ? threadTurns : quickTurns;
  const busy = turns.some((t) => t.status === "pending");

  // Load threads and know whether there is anything to ask about yet.
  useEffect(() => {
    api.listConversations(org.id).then(setConversations).catch((e) => setError(errorMessage(e)));
    api
      .listDocuments(org.id)
      .then((docs) => setReadyDocs(docs.filter((d) => d.status === "ready").length))
      .catch(() => setReadyDocs(null));
  }, [org.id]);

  const openThread = useCallback(
    async (id: string | null) => {
      setActiveId(id);
      setSource(null);
      setListOpen(false);
      setMode("thread");
      if (!id) {
        setThreadTurns([]);
        return;
      }
      setLoadingThread(true);
      try {
        const detail = await api.getConversation(org.id, id);
        setThreadTurns(pairMessages(detail.messages));
      } catch (e) {
        setError(errorMessage(e));
      } finally {
        setLoadingThread(false);
      }
    },
    [org.id],
  );

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, turns[turns.length - 1]?.status]); // eslint-disable-line react-hooks/exhaustive-deps

  async function ask(question: string, retryKey?: string) {
    const q = question.trim();
    if (!q || busy) return;
    setError(null);
    const key = retryKey ?? crypto.randomUUID();
    const pending: Turn = { key, question: q, status: "pending" };
    const setTurns = mode === "thread" ? setThreadTurns : setQuickTurns;
    setTurns((prev) => (retryKey ? prev.map((t) => (t.key === key ? pending : t)) : [...prev, pending]));
    setDraft("");

    try {
      let answer: Turn["answer"];
      if (mode === "quick") {
        const res = await api.ask(org.id, q, k);
        answer = { content: res.answer, found: res.found, citations: res.citations };
      } else {
        let id = activeId;
        if (!id) {
          const created = await api.createConversation(org.id);
          id = created.id;
          setActiveId(id);
          setConversations((prev) => [created, ...(prev ?? [])]);
        }
        const exchange = await api.sendMessage(org.id, id, q, k);
        answer = {
          content: exchange.answer.content,
          found: exchange.answer.found ?? false,
          citations: exchange.answer.citations,
        };
        // the thread moves to the top, and gets the first question as its title
        setConversations((prev) => {
          const list = prev ?? [];
          const current = list.find((c) => c.id === id);
          if (!current) return list;
          const updated = {
            ...current,
            title: current.title ?? q.slice(0, 80),
            updated_at: exchange.answer.created_at,
          };
          return [updated, ...list.filter((c) => c.id !== id)];
        });
      }
      setTurns((prev) => prev.map((t) => (t.key === key ? { ...t, status: "done", answer } : t)));
      const first = answer?.citations[0];
      if (first && window.matchMedia("(min-width: 1280px)").matches) setSource(first);
      touchUsage();
    } catch (e) {
      setTurns((prev) =>
        prev.map((t) => (t.key === key ? { ...t, status: "error", error: errorMessage(e) } : t)),
      );
    }
  }

  async function removeThread(c: Conversation) {
    if (!window.confirm(`Delete the thread “${c.title ?? "Untitled"}”? This can't be undone.`)) return;
    try {
      await api.deleteConversation(org.id, c.id);
      setConversations((prev) => (prev ?? []).filter((x) => x.id !== c.id));
      if (activeId === c.id) openThread(null);
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  const threadList = (
    <div className="flex h-full flex-col">
      <div className="flex items-center justify-between">
        <Eyebrow>Threads</Eyebrow>
        <button
          onClick={() => openThread(null)}
          className="font-mono text-[11px] uppercase tracking-[0.16em] text-amber hover:text-paper"
        >
          + New
        </button>
      </div>
      <ul className="scroll-quiet -mx-2 mt-4 flex-1 space-y-0.5 overflow-y-auto">
        {conversations === null && (
          <li className="flex items-center gap-2 px-2 py-3 text-sm text-paper-dim">
            <Spinner /> Loading…
          </li>
        )}
        {conversations?.length === 0 && (
          <li className="px-2 py-3 text-sm leading-relaxed text-paper-faint">
            No saved threads yet. Your first question starts one.
          </li>
        )}
        {conversations?.map((c) => (
          <li key={c.id} className="group relative">
            <button
              onClick={() => openThread(c.id)}
              className={`block w-full rounded px-2 py-2.5 pr-8 text-left transition-colors ${
                activeId === c.id && mode === "thread" ? "bg-ink-3 text-paper" : "text-paper-dim hover:bg-ink-2 hover:text-paper"
              }`}
            >
              <span className="line-clamp-2 text-sm leading-snug">{c.title ?? "Untitled thread"}</span>
              <span className="mt-1 block font-mono text-[10px] text-paper-faint">{formatWhen(c.updated_at)}</span>
            </button>
            <button
              onClick={() => removeThread(c)}
              aria-label={`Delete thread ${c.title ?? "Untitled"}`}
              className="absolute right-1 top-2 rounded px-1.5 text-paper-faint opacity-0 transition-opacity hover:text-rust focus:opacity-100 group-hover:opacity-100"
            >
              ×
            </button>
          </li>
        ))}
      </ul>
    </div>
  );

  return (
    <div className="flex min-h-[calc(100dvh-61px)] lg:h-dvh lg:min-h-0">
      {/* threads */}
      <aside className="hidden w-64 shrink-0 border-r border-line px-5 py-8 md:block">{threadList}</aside>

      {/* the reading column */}
      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-5 py-4 sm:px-10">
          <div className="flex items-center gap-1 rounded-full border border-line p-1" role="tablist" aria-label="Mode">
            {(
              [
                ["thread", "Saved thread"],
                ["quick", "Quick ask"],
              ] as const
            ).map(([m, label]) => (
              <button
                key={m}
                role="tab"
                aria-selected={mode === m}
                onClick={() => {
                  setMode(m);
                  setSource(null);
                }}
                className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition-colors ${
                  mode === m ? "bg-paper text-ink" : "text-paper-dim hover:text-paper"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
          <p className="hidden text-xs text-paper-faint sm:block">
            {mode === "quick" ? "One-off answers — nothing is saved." : "Follow-up questions remember the thread."}
          </p>
          <button
            onClick={() => setListOpen((o) => !o)}
            className="font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim md:hidden"
            aria-expanded={listOpen}
          >
            Threads ({conversations?.length ?? 0})
          </button>
        </div>

        {listOpen && <div className="h-72 border-b border-line px-5 py-5 md:hidden">{threadList}</div>}

        <div className="scroll-quiet flex-1 overflow-y-auto px-5 py-10 sm:px-10">
          {error && (
            <div className="mb-8">
              <ErrorNote onDismiss={() => setError(null)}>{error}</ErrorNote>
            </div>
          )}

          {loadingThread ? (
            <div className="flex items-center gap-3 text-paper-dim">
              <Spinner /> Opening thread…
            </div>
          ) : turns.length === 0 ? (
            <EmptyState readyDocs={readyDocs} orgId={org.id} orgName={org.name} onPick={(s) => ask(s)} />
          ) : (
            <ol className="mx-auto max-w-3xl space-y-16">
              {turns.map((t) => (
                <TurnView
                  key={t.key}
                  turn={t}
                  activeSource={source}
                  onSource={setSource}
                  onRetry={() => ask(t.question, t.key)}
                />
              ))}
            </ol>
          )}
          <div ref={endRef} />
        </div>

        <Composer
          value={draft}
          onChange={setDraft}
          onSubmit={() => ask(draft)}
          busy={busy}
          k={k}
          onK={setK}
          placeholder={
            mode === "thread" && activeId ? "Ask a follow-up…" : `Ask ${org.name}'s documents anything…`
          }
        />
      </section>

      {/* marginalia */}
      <AnimatePresence>
        {source && <SourcePanel key={`${source.document_id}-${source.chunk_index}`} citation={source} orgId={org.id} onClose={() => setSource(null)} />}
      </AnimatePresence>
    </div>
  );
}

function TurnView({
  turn,
  activeSource,
  onSource,
  onRetry,
}: {
  turn: Turn;
  activeSource: Citation | null;
  onSource: (c: Citation | null) => void;
  onRetry: () => void;
}) {
  const a = turn.answer;
  const activeN =
    a && activeSource
      ? (a.citations.find(
          (c) => c.document_id === activeSource.document_id && c.chunk_index === activeSource.chunk_index,
        )?.n ?? null)
      : null;

  return (
    <motion.li initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease: [0.16, 1, 0.3, 1] }}>
      <p className="font-display text-3xl leading-tight tracking-tight sm:text-4xl">{turn.question}</p>

      <div className="mt-6 border-l border-line pl-5 sm:pl-7">
        {turn.status === "pending" && (
          <p className="flex items-center gap-3 font-mono text-[11px] uppercase tracking-[0.18em] text-paper-dim">
            <Spinner className="text-amber" /> Reading your pages…
          </p>
        )}

        {turn.status === "error" && (
          <div className="space-y-3">
            <ErrorNote>{turn.error}</ErrorNote>
            <Button variant="ghost" onClick={onRetry} className="py-1.5 text-xs">
              Try again
            </Button>
          </div>
        )}

        {turn.status === "done" && a && (
          <>
            <p className={`font-mono text-[11px] uppercase tracking-[0.18em] ${a.found ? "text-amber" : "text-paper-dim"}`}>
              {a.found
                ? `Answer · ${a.citations.length} source${a.citations.length === 1 ? "" : "s"}`
                : "Not in your documents"}
            </p>
            <AnswerText
              text={a.content}
              available={a.citations.map((c) => c.n)}
              active={activeN}
              onCite={(n) => {
                const c = a.citations.find((x) => x.n === n) ?? null;
                onSource(activeN === n ? null : c);
              }}
              className="mt-3 whitespace-pre-line text-lg leading-relaxed text-paper"
            />
            {a.citations.length > 0 && (
              <ul className="mt-5 flex flex-wrap gap-2">
                {a.citations.map((c) => (
                  <li key={`${c.n}-${c.document_id}-${c.chunk_index}`}>
                    <button
                      onClick={() => onSource(activeN === c.n ? null : c)}
                      className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs transition-colors ${
                        activeN === c.n
                          ? "border-amber bg-amber/10 text-paper"
                          : "border-line-strong text-paper-dim hover:border-paper hover:text-paper"
                      }`}
                    >
                      <span className="font-mono text-amber">{c.n}</span>
                      <span className="max-w-[14rem] truncate">{c.document_filename}</span>
                      <span className="font-mono text-[10px] text-paper-faint">§{c.chunk_index}</span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </motion.li>
  );
}

function Composer({
  value,
  onChange,
  onSubmit,
  busy,
  k,
  onK,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  onSubmit: () => void;
  busy: boolean;
  k: number;
  onK: (k: number) => void;
  placeholder: string;
}) {
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit();
      }}
      className="border-t border-line bg-ink px-5 py-4 sm:px-10"
    >
      <div className="mx-auto flex max-w-3xl items-end gap-3">
        <label className="sr-only" htmlFor="question">
          Your question
        </label>
        <textarea
          id="question"
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              onSubmit();
            }
          }}
          rows={1}
          maxLength={2000}
          placeholder={placeholder}
          className="field-sizing-content max-h-48 min-h-[2.75rem] flex-1 resize-none border-b border-line-strong bg-transparent py-2.5 text-lg outline-none placeholder:text-paper-faint focus:border-amber"
        />
        <label className="hidden items-center gap-2 font-mono text-[10px] uppercase tracking-[0.14em] text-paper-faint sm:flex">
          Sources
          <select
            value={k}
            onChange={(e) => onK(Number(e.target.value))}
            className="border-b border-line-strong bg-transparent py-1 text-paper outline-none"
          >
            {[3, 5, 8, 12].map((n) => (
              <option key={n} value={n} className="bg-ink-2">
                {n}
              </option>
            ))}
          </select>
        </label>
        <Button type="submit" busy={busy} disabled={!value.trim()} aria-label="Ask">
          Ask ↵
        </Button>
      </div>
    </form>
  );
}

function SourcePanel({ citation, orgId, onClose }: { citation: Citation; orgId: string; onClose: () => void }) {
  return (
    <>
      {/* phones/tablets: a sheet over the thread */}
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        className="fixed inset-0 z-40 bg-ink/70 xl:hidden"
        onClick={onClose}
      />
      <motion.aside
        initial={{ opacity: 0, x: 40 }}
        animate={{ opacity: 1, x: 0 }}
        exit={{ opacity: 0, x: 40 }}
        transition={{ duration: 0.45, ease: [0.16, 1, 0.3, 1] }}
        aria-label="Source"
        className="fixed inset-x-3 bottom-3 z-50 max-h-[70dvh] overflow-y-auto xl:static xl:inset-auto xl:z-auto xl:max-h-none xl:w-[26rem] xl:shrink-0 xl:border-l xl:border-line xl:p-8"
      >
        <figure className="bg-paper p-7 text-ink shadow-[0_30px_80px_-20px_rgba(0,0,0,0.8)] xl:-rotate-[0.6deg]">
          <figcaption className="flex items-start justify-between gap-4">
            <div>
              <p className="font-mono text-[10px] uppercase tracking-[0.16em] text-ink/50">Source {citation.n}</p>
              <p className="mt-1 break-all font-semibold">{citation.document_filename}</p>
              <p className="font-mono text-[11px] text-ink/50">passage §{citation.chunk_index}</p>
            </div>
            <button onClick={onClose} aria-label="Close source" className="text-xl leading-none text-ink/50 hover:text-ink">
              ×
            </button>
          </figcaption>
          <blockquote className="mt-5 border-l-4 border-amber pl-4 text-[15px] leading-relaxed text-ink/85">
            {citation.text}
          </blockquote>
          <Link
            href={`/workspace/${orgId}/documents?doc=${citation.document_id}`}
            className="mt-6 inline-block font-mono text-[11px] uppercase tracking-[0.16em] text-amber-deep hover:text-ink"
          >
            Open the document →
          </Link>
        </figure>
      </motion.aside>
    </>
  );
}

function EmptyState({
  readyDocs,
  orgId,
  orgName,
  onPick,
}: {
  readyDocs: number | null;
  orgId: string;
  orgName: string;
  onPick: (q: string) => void;
}) {
  if (readyDocs === 0) {
    return (
      <div className="mx-auto max-w-2xl py-10">
        <Eyebrow>An empty shelf</Eyebrow>
        <p className="mt-4 font-display text-5xl leading-[0.95] tracking-tight">
          Nothing to read yet.
        </p>
        <p className="mt-5 text-lg text-paper-dim">
          Upload a few documents and every answer here will come from them — and only from them.
        </p>
        <Link
          href={`/workspace/${orgId}/documents`}
          className="mt-8 inline-flex rounded-full bg-paper px-6 py-3 text-sm font-semibold text-ink hover:bg-amber"
        >
          Add documents →
        </Link>
      </div>
    );
  }
  return (
    <div className="mx-auto max-w-3xl py-6">
      <Eyebrow>{orgName}</Eyebrow>
      <p className="mt-4 font-display text-[clamp(2.5rem,6vw,5rem)] leading-[0.92] tracking-tight">
        What would you like <span className="italic text-paper-dim">to know?</span>
      </p>
      <ul className="mt-10 divide-y divide-line border-y border-line">
        {SUGGESTIONS.map((s) => (
          <li key={s}>
            <button
              onClick={() => onPick(s)}
              className="group flex w-full items-center justify-between py-4 text-left text-paper-dim transition-colors hover:text-paper"
            >
              {s}
              <span className="text-amber opacity-0 transition-opacity group-hover:opacity-100">→</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
