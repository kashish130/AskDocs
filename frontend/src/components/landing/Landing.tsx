"use client";

import { useGSAP } from "@gsap/react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import Lenis from "lenis";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { useReducedMotion } from "@/lib/hooks";
import { sceneStore } from "@/lib/sceneStore";
import { ApiStatus } from "./ApiStatus";
import { AskDemo } from "./AskDemo";
import { SceneMount } from "./SceneMount";

gsap.registerPlugin(useGSAP, ScrollTrigger);

const FORMATS = ["PDF", "DOCX", "Markdown", "Plain text"];

const CHAPTERS = [
  { id: "shelve", n: "01", label: "Shelve" },
  { id: "ask", n: "02", label: "Ask" },
  { id: "walls", n: "03", label: "Walls" },
  { id: "measure", n: "04", label: "Measure" },
];

export function Landing() {
  const root = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();

  // Smooth scrolling, driven by the same clock as GSAP (so ScrollTrigger never lags).
  useEffect(() => {
    if (reduced) return;
    const lenis = new Lenis({ lerp: 0.09 });
    lenis.on("scroll", ScrollTrigger.update);
    const tick = (time: number) => lenis.raf(time * 1000);
    gsap.ticker.add(tick);
    gsap.ticker.lagSmoothing(0);
    return () => {
      gsap.ticker.remove(tick);
      lenis.destroy();
    };
  }, [reduced]);

  // Pointer -> scene (normalised device coordinates).
  useEffect(() => {
    const move = (e: PointerEvent) => {
      sceneStore.pointer.x = (e.clientX / window.innerWidth) * 2 - 1;
      sceneStore.pointer.y = -((e.clientY / window.innerHeight) * 2 - 1);
    };
    window.addEventListener("pointermove", move, { passive: true });
    return () => window.removeEventListener("pointermove", move);
  }, []);

  useGSAP(
    () => {
      // The first two screens drive the scene: gather the pages, then bring the cited ones forward.
      ScrollTrigger.create({
        trigger: "#journey",
        start: "top top",
        end: "bottom bottom",
        onUpdate: (self) => {
          sceneStore.progress = self.progress;
        },
      });

      // After the journey, the room dims so the reading sections stay readable.
      gsap.to("#scene", {
        opacity: 0.16,
        ease: "none",
        scrollTrigger: {
          trigger: "#ask",
          start: "top bottom",
          end: "top 30%",
          scrub: true,
        },
      });

      if (reduced) return;

      // Hero type: lines rise out of their masks.
      gsap.from("[data-hero-line]", {
        yPercent: 110,
        duration: 1.4,
        ease: "expo.out",
        stagger: 0.12,
        delay: 0.2,
      });
      gsap.from("[data-hero-fade]", {
        opacity: 0,
        y: 16,
        duration: 1.2,
        delay: 0.9,
        stagger: 0.1,
      });

      // Reading sections: each block arrives as you reach it.
      gsap.utils.toArray<HTMLElement>("[data-reveal]").forEach((el) => {
        gsap.from(el, {
          opacity: 0,
          y: 48,
          duration: 1.1,
          ease: "expo.out",
          scrollTrigger: { trigger: el, start: "top 85%" },
        });
      });

      // The cited-pages caption appears exactly when the pages arrive.
      gsap.fromTo(
        "#cited-caption",
        { opacity: 0, y: 30 },
        {
          opacity: 1,
          y: 0,
          ease: "none",
          scrollTrigger: {
            trigger: "#shelve",
            start: "40% center",
            end: "75% center",
            scrub: true,
          },
        },
      );

      // The two tenants slide apart as the wall rises between them.
      gsap.fromTo(
        "[data-wall]",
        { scaleY: 0 },
        {
          scaleY: 1,
          ease: "none",
          scrollTrigger: {
            trigger: "#walls",
            start: "top 70%",
            end: "top 20%",
            scrub: true,
          },
        },
      );
    },
    { scope: root, dependencies: [reduced] },
  );

  return (
    <div ref={root} className="relative">
      {/* The room: a fixed WebGL scene behind everything */}
      <div id="scene" className="pointer-events-none fixed inset-0 z-0">
        <SceneMount />
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_center,transparent_35%,rgba(11,11,12,0.75)_100%)]" />
      </div>

      {/* Navigation: a wordmark and a chapter index, nothing more */}
      <header className="fixed inset-x-0 top-0 z-40 flex items-center justify-between px-5 py-5 mix-blend-difference sm:px-10">
        <Link href="/" className="font-display text-2xl tracking-tight text-paper">
          AskDocs
        </Link>
        <nav aria-label="Chapters" className="hidden items-center gap-7 md:flex">
          {CHAPTERS.map((c) => (
            <a
              key={c.id}
              href={`#${c.id}`}
              className="group font-mono text-[11px] uppercase tracking-[0.18em] text-paper"
            >
              <span className="text-paper/50 group-hover:text-paper">{c.n}</span> {c.label}
            </a>
          ))}
        </nav>
        <Link
          href="/workspace"
          className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper underline-offset-4 hover:underline"
        >
          Sign in →
        </Link>
      </header>

      <main className="relative z-10">
        <div id="journey">
          {/* HERO */}
          <section className="relative flex min-h-dvh flex-col justify-end px-5 pb-10 sm:px-10 sm:pb-14">
            <h1 className="font-display text-mega leading-[0.86] tracking-[-0.035em]">
              <span className="block overflow-hidden">
                <span data-hero-line className="block">
                  Ask your
                </span>
              </span>
              <span className="block overflow-hidden">
                <span data-hero-line className="block">
                  documents<span className="text-amber">.</span>
                </span>
              </span>
            </h1>
            <div className="mt-8 grid grid-cols-[minmax(0,1fr)] gap-8 sm:mt-10 md:grid-cols-[minmax(0,1fr)_auto] md:items-end">
              <p data-hero-fade className="max-w-xl text-lg leading-relaxed text-paper-dim sm:text-xl">
                Upload your organisation&apos;s files. Ask in plain words. Get answers that come{" "}
                <em className="font-display text-[1.15em] not-italic text-paper">only</em> from your own pages
                — each one traced to the passage it came from.
              </p>
              <div data-hero-fade className="flex flex-wrap items-center gap-4">
                <Link
                  href="/workspace"
                  className="group inline-flex items-center gap-3 rounded-full bg-paper px-6 py-3.5 text-sm font-semibold text-ink transition-colors hover:bg-amber"
                >
                  Open the reading room
                  <span className="transition-transform duration-300 group-hover:translate-x-1">→</span>
                </Link>
                <a
                  href="#shelve"
                  className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper-dim hover:text-paper"
                >
                  How it works ↓
                </a>
              </div>
            </div>
            <p
              data-hero-fade
              className="mt-10 hidden font-mono text-[10px] uppercase tracking-[0.3em] text-paper-faint sm:block"
            >
              Scroll — the pages are listening
            </p>
          </section>

          {/* 01 SHELVE — the scene does the talking; the text stays at the edge */}
          <section id="shelve" className="relative min-h-[170vh] px-5 sm:px-10">
            <div className="sticky top-0 flex min-h-dvh flex-col justify-between py-28">
              <div data-reveal className="max-w-md">
                <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-amber">01 — Shelve</p>
                <h2 className="mt-4 font-display text-giant leading-[0.95] tracking-tight">
                  Bring the whole library.
                </h2>
                {/* the sheets swirl right behind this column: a frosted backing keeps the copy readable */}
                <div className="-mx-4 mt-6 bg-ink/75 p-4 backdrop-blur-md">
                  <p className="leading-relaxed text-paper">
                    Drop in policies, contracts, handbooks, research. AskDocs reads every page, splits it into
                    overlapping passages and indexes each one twice: by meaning, and by its exact words — so
                    names, codes and numbers are never lost.
                  </p>
                  <ul className="mt-6 flex flex-wrap gap-2">
                    {FORMATS.map((f) => (
                      <li
                        key={f}
                        className="rounded-full border border-line-strong bg-ink/60 px-3 py-1 font-mono text-[11px] uppercase tracking-[0.12em] text-paper-dim"
                      >
                        {f}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
              <p
                id="cited-caption"
                className="ml-auto max-w-sm bg-ink/75 p-4 text-right font-display text-3xl italic leading-tight backdrop-blur-md sm:text-4xl"
              >
                Seven pages hold your answer.{" "}
                <span className="text-amber not-italic">AskDocs reads only those.</span>
              </p>
            </div>
          </section>
        </div>

        {/* 02 ASK + TRACE */}
        <section id="ask" className="relative px-5 py-32 sm:px-10 sm:py-44">
          <div data-reveal className="mb-14 grid gap-6 md:grid-cols-[auto_1fr] md:gap-16">
            <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-amber">
              02 — Ask &amp; trace
            </p>
            <h2 className="max-w-4xl font-display text-giant leading-[0.95] tracking-tight">
              Answers with their receipts — <em className="text-paper-dim">or an honest “not found”.</em>
            </h2>
          </div>
          <div data-reveal>
            <AskDemo />
          </div>
        </section>

        {/* 03 WALLS — tenant isolation */}
        <section id="walls" className="relative px-5 py-32 sm:px-10 sm:py-44">
          <div data-reveal className="max-w-3xl">
            <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-amber">03 — Walls</p>
            <h2 className="mt-4 font-display text-giant leading-[0.95] tracking-tight">
              Your pages never meet theirs.
            </h2>
          </div>
          <div className="mt-16 grid grid-cols-[1fr_auto_1fr] items-stretch gap-6 sm:gap-12">
            {[
              {
                name: "Lumen Robotics",
                files: ["leave-policy.md", "expense-policy.md", "it-security.md"],
              },
              {
                name: "Globex Studio",
                files: ["brand-book.pdf", "contracts-2026.docx", "onboarding.md"],
              },
            ].map((tenant, i) => (
              <div key={tenant.name} className={i === 1 ? "order-3" : "order-1"} data-reveal>
                <p className="font-display text-3xl sm:text-4xl">{tenant.name}</p>
                <ul className="mt-6 space-y-2">
                  {tenant.files.map((f) => (
                    <li
                      key={f}
                      className="border-b border-line py-2 font-mono text-xs text-paper-dim sm:text-sm"
                    >
                      {f}
                    </li>
                  ))}
                </ul>
              </div>
            ))}
            <div className="order-2 flex justify-center">
              <div data-wall className="w-[3px] origin-top bg-amber" />
            </div>
          </div>
          <div className="mt-20 grid gap-10 md:grid-cols-2">
            <div data-reveal className="border-t border-line-strong pt-6">
              <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper-faint">Lock one</p>
              <p className="mt-3 text-xl leading-relaxed">
                Every query names its organisation. Search, documents, chunks, conversations — all filtered by{" "}
                <code className="font-mono text-amber">organization_id</code>.
              </p>
            </div>
            <div data-reveal className="border-t border-line-strong pt-6">
              <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-paper-faint">Lock two</p>
              <p className="mt-3 text-xl leading-relaxed">
                Postgres row-level security, forced on every tenant table, for a database role that can&apos;t
                bypass it. Either lock alone keeps tenants apart.
              </p>
            </div>
          </div>
        </section>

        {/* 04 MEASURE */}
        <section id="measure" className="relative px-5 py-32 sm:px-10 sm:py-44">
          <div className="grid gap-14 md:grid-cols-[0.9fr_1.1fr]">
            <div data-reveal>
              <p className="font-mono text-[11px] uppercase tracking-[0.18em] text-amber">04 — Measure</p>
              <h2 className="mt-4 font-display text-giant leading-[0.95] tracking-tight">
                Accuracy you can audit.
              </h2>
              <p className="mt-6 max-w-md leading-relaxed text-paper-dim">
                A golden set of questions — including ones that <em>should</em> be refused — is scored on
                every change. Quality isn&apos;t a feeling; it&apos;s a report.
              </p>
            </div>
            <ol data-reveal className="divide-y divide-line border-y border-line">
              {[
                ["Retrieval hit rate", "Was the right document cited?"],
                ["Answer accuracy", "Does the answer contain the expected facts?"],
                ["Refusal accuracy", "Did it say “not found” when the answer isn't there?"],
                ["False refusals", "Did it give up on questions it could answer?"],
                ["Latency p50 / p95", "How long did people wait?"],
              ].map(([metric, question], i) => (
                <li
                  key={metric}
                  className="grid grid-cols-[2.5rem_1fr] gap-4 py-5 sm:grid-cols-[3rem_1fr_1fr]"
                >
                  <span className="font-mono text-xs text-paper-faint">{String(i + 1).padStart(2, "0")}</span>
                  <span className="font-display text-2xl">{metric}</span>
                  <span className="col-start-2 text-sm text-paper-dim sm:col-start-3">{question}</span>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* ENDING */}
        <footer className="relative px-5 pb-10 pt-24 sm:px-10">
          <Link
            href="/workspace"
            className="group block border-t border-line-strong pt-10 font-display text-mega leading-[0.9] tracking-[-0.03em]"
          >
            Open the reading room{" "}
            <span className="inline-block text-amber transition-transform duration-500 group-hover:translate-x-4">
              →
            </span>
          </Link>
          <div className="mt-16 flex flex-wrap items-center justify-between gap-4">
            <ApiStatus />
            <p className="font-mono text-[11px] uppercase tracking-[0.16em] text-paper-faint">
              AskDocs · multi-tenant document Q&amp;A
            </p>
          </div>
        </footer>
      </main>
    </div>
  );
}
