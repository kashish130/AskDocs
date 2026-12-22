"use client";

import { Fragment, type ReactNode } from "react";

const CITATION = /\[(\d+)\]/g;

interface Props {
  text: string;
  /** Citation numbers that really exist for this answer (others render as plain text). */
  available: number[];
  active?: number | null;
  onCite?: (n: number) => void;
  className?: string;
}

/** Renders an answer, turning each [n] marker into a clickable evidence chip. */
export function AnswerText({ text, available, active = null, onCite, className }: Props) {
  const parts: Array<string | number> = [];
  let last = 0;
  for (const match of text.matchAll(CITATION)) {
    const n = Number(match[1]);
    if (!available.includes(n)) continue;
    parts.push(text.slice(last, match.index));
    parts.push(n);
    last = (match.index ?? 0) + match[0].length;
  }
  parts.push(text.slice(last));

  return (
    <p className={className}>
      {parts.map((part, i) =>
        typeof part === "string" ? (
          <Fragment key={i}>{withBold(part)}</Fragment>
        ) : (
          <CitationChip key={i} n={part} active={active === part} onClick={() => onCite?.(part)} />
        ),
      )}
    </p>
  );
}

const BOLD = /\*\*([^*]+)\*\*/g;

/** The LLM sometimes writes Markdown **bold**: show it as bold instead of asterisks.
 *  Only this one rule is supported, and React escapes the text, so no HTML is injected. */
function withBold(text: string) {
  const out: ReactNode[] = [];
  let last = 0;
  for (const match of text.matchAll(BOLD)) {
    out.push(text.slice(last, match.index));
    out.push(
      <strong key={match.index} className="font-semibold text-paper">
        {match[1]}
      </strong>,
    );
    last = (match.index ?? 0) + match[0].length;
  }
  out.push(text.slice(last));
  return out;
}

export function CitationChip({
  n,
  active,
  onClick,
}: {
  n: number;
  active: boolean;
  onClick?: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      aria-label={`Show source ${n}`}
      className={`mx-0.5 inline-flex h-[1.35em] min-w-[1.35em] translate-y-[-0.12em] items-center justify-center rounded-full px-1.5 align-middle font-mono text-[0.62em] font-semibold transition-colors duration-200 ${
        active
          ? "bg-amber text-ink"
          : "bg-amber/15 text-amber ring-1 ring-amber/50 hover:bg-amber hover:text-ink"
      }`}
    >
      {n}
    </button>
  );
}
