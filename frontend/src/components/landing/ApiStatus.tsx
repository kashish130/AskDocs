"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

type State = "checking" | "up" | "down";

/** Live GET /health: a small dot that tells you whether the backend is reachable. */
export function ApiStatus() {
  const [state, setState] = useState<State>("checking");

  useEffect(() => {
    let alive = true;
    const check = () =>
      api
        .health()
        .then((h) => alive && setState(h.status === "ok" ? "up" : "down"))
        .catch(() => alive && setState("down"));
    check();
    const id = window.setInterval(check, 30_000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  const label = { checking: "Checking API…", up: "API online", down: "API offline" }[state];
  const dot = { checking: "bg-paper-faint", up: "bg-moss", down: "bg-rust" }[state];

  return (
    <span className="inline-flex items-center gap-2 font-mono text-[11px] uppercase tracking-[0.16em] text-paper-dim">
      <span className={`relative h-1.5 w-1.5 rounded-full ${dot}`}>
        {state === "up" && (
          <span className="absolute inset-0 animate-ping rounded-full bg-moss opacity-60" />
        )}
      </span>
      {label}
    </span>
  );
}
