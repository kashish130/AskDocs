"use client";

import dynamic from "next/dynamic";
import { Component, useSyncExternalStore, type ReactNode } from "react";
import { hasWebGL, useCoarsePointer, useReducedMotion } from "@/lib/hooks";
import { Poster } from "./Poster";

// three.js touches `window` on import: load the scene only in the browser, in its own chunk.
const PaperField = dynamic(() => import("./PaperField"), {
  ssr: false,
  loading: () => <Poster />,
});

/** If the shader or WebGL context fails, keep the poster instead of a blank screen. */
class SceneBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  render() {
    return this.state.failed ? <Poster /> : this.props.children;
  }
}

const noop = () => () => {};

export function SceneMount() {
  const reduced = useReducedMotion();
  const coarse = useCoarsePointer();
  // false on the server and in the first client render, then the real answer
  const webgl = useSyncExternalStore(noop, hasWebGL, () => false);

  return (
    <div className="absolute inset-0">
      {webgl ? (
        <SceneBoundary>
          {/* phones and tablets get fewer pages: same picture, a third of the work */}
          <PaperField count={coarse ? 160 : 420} still={reduced} />
        </SceneBoundary>
      ) : (
        <Poster />
      )}
    </div>
  );
}
