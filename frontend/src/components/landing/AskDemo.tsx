"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect, useState } from "react";
import { AnswerText } from "@/components/answer/AnswerText";
import { useReducedMotion } from "@/lib/hooks";

// Two scripted exchanges, shaped exactly like real /ask responses.
// The documents come from the project's own evaluation set (a fictional company).
const SCRIPTS = [
  {
    label: "In the documents",
    question: "How many days of paid annual leave does a full-time employee get?",
    answer: "Every full-time employee receives 24 days of paid annual leave per calendar year [1].",
    found: true,
    source: {
      file: "leave-policy.md",
      chunk: 0,
      before: "## Annual leave ",
      quote: "Every full-time employee receives 24 days of paid annual leave per calendar year.",
      after: " Unused annual leave can be carried over, up to a maximum of 5 days, into the next year.",
    },
  },
  {
    label: "Not in the documents",
    question: "Who won the football world cup in 2018?",
    answer: "I could not find the answer in your organization's documents.",
    found: false,
    source: null,
  },
] as const;

type Phase = "typing" | "thinking" | "answered";

export function AskDemo() {
  const reduced = useReducedMotion();
  const [index, setIndex] = useState(0);
  const [typed, setTyped] = useState(0);
  const [phase, setPhase] = useState<Phase>("typing");
  const [open, setOpen] = useState<number | null>(null);
  const script = SCRIPTS[index];

  // Type the question, "think", then answer. Reduced motion: show it all at once.
  useEffect(() => {
    if (reduced) return;
    if (phase === "typing") {
      if (typed >= script.question.length) {
        const t = window.setTimeout(() => setPhase("thinking"), 250);
        return () => window.clearTimeout(t);
      }
      const t = window.setTimeout(() => setTyped((n) => n + 1), 22 + Math.random() * 30);
      return () => window.clearTimeout(t);
    }
    if (phase === "thinking") {
      const t = window.setTimeout(() => setPhase("answered"), 900);
      return () => window.clearTimeout(t);
    }
  }, [phase, typed, script.question.length, reduced]);

  const shownPhase: Phase = reduced ? "answered" : phase;
  const shownQuestion = reduced ? script.question : script.question.slice(0, typed);

  function choose(i: number) {
    setIndex(i);
    setTyped(0);
    setPhase("typing");
    setOpen(null);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[1.15fr_0.85fr] lg:gap-10">
      <div className="relative min-h-[22rem] border border-line bg-ink-2/80 p-6 backdrop-blur-sm sm:p-10">
        <div className="mb-8 flex flex-wrap gap-2" role="tablist" aria-label="Example questions">
          {SCRIPTS.map((s, i) => (
            <button
              key={s.label}
              role="tab"
              aria-selected={i === index}
              onClick={() => choose(i)}
              className={`rounded-full border px-3.5 py-1.5 font-mono text-[11px] uppercase tracking-[0.14em] transition-colors ${
                i === index
                  ? "border-paper bg-paper text-ink"
                  : "border-line-strong text-paper-dim hover:border-paper hover:text-paper"
              }`}
            >
              {s.label}
            </button>
          ))}
        </div>

        <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper-faint">You asked</p>
        <p className="mt-2 min-h-[3.5em] font-display text-2xl leading-snug sm:text-3xl">
          {shownQuestion}
          {shownPhase === "typing" && (
            <span className="ml-0.5 inline-block h-[0.9em] w-[2px] translate-y-[0.1em] animate-pulse bg-amber" />
          )}
        </p>

        <div className="mt-8 border-t border-line pt-6" aria-live="polite">
          <AnimatePresence mode="wait">
            {shownPhase === "thinking" && (
              <motion.p
                key="thinking"
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                exit={{ opacity: 0 }}
                className="font-mono text-xs uppercase tracking-[0.18em] text-paper-dim"
              >
                Searching 3 documents — by meaning and by exact words…
              </motion.p>
            )}
            {shownPhase === "answered" && (
              <motion.div
                key={`answer-${index}`}
                initial={{ opacity: 0, y: 12 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ duration: 0.6, ease: [0.16, 1, 0.3, 1] }}
              >
                <p
                  className={`font-mono text-[11px] uppercase tracking-[0.18em] ${
                    script.found ? "text-amber" : "text-paper-dim"
                  }`}
                >
                  {script.found ? "Answer · 1 source" : "No answer · and that's the point"}
                </p>
                <AnswerText
                  text={script.answer}
                  available={script.found ? [1] : []}
                  active={open}
                  onCite={(n) => setOpen(open === n ? null : n)}
                  className="mt-3 text-lg leading-relaxed text-paper sm:text-xl"
                />
                {script.found && open === null && (
                  <p className="mt-4 text-sm text-paper-faint">Tap the amber 1 to open the source.</p>
                )}
              </motion.div>
            )}
          </AnimatePresence>
        </div>
      </div>

      {/* The marginalia: where the answer came from */}
      <div className="relative min-h-[14rem]">
        <AnimatePresence mode="wait">
          {shownPhase === "answered" && script.source && open === 1 ? (
            <motion.figure
              key="source"
              initial={{ opacity: 0, x: 24, rotate: 1.5 }}
              animate={{ opacity: 1, x: 0, rotate: -0.6 }}
              exit={{ opacity: 0, x: 24 }}
              transition={{ duration: 0.55, ease: [0.16, 1, 0.3, 1] }}
              className="bg-paper p-7 text-ink shadow-[0_30px_80px_-20px_rgba(0,0,0,0.8)]"
            >
              <figcaption className="flex items-baseline justify-between font-mono text-[11px] uppercase tracking-[0.14em] text-ink/60">
                <span>{script.source.file}</span>
                <span>chunk {script.source.chunk}</span>
              </figcaption>
              <blockquote className="mt-5 text-[15px] leading-relaxed text-ink/70">
                {script.source.before}
                <mark className="bg-amber/80 px-0.5 text-ink">{script.source.quote}</mark>
                {script.source.after}
              </blockquote>
            </motion.figure>
          ) : (
            <motion.div
              key="hint"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
              className="flex h-full min-h-[14rem] items-center border border-dashed border-line-strong p-7"
            >
              <p className="font-display text-2xl italic leading-snug text-paper-dim">
                {script.found
                  ? "Every claim is pinned to the passage it came from."
                  : "When your documents don't say, AskDocs says so — instead of guessing."}
              </p>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}
