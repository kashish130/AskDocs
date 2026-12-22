import type { Metadata } from "next";
import { Suspense } from "react";
import { FullScreenLoading, WorkspaceGate } from "@/components/workspace/WorkspaceGate";

// The workspace renders only in the browser (the sign-in token lives in localStorage),
// so Next can't prerender an instant shell for it: opt out of that check.
export const instant = false;

export const metadata: Metadata = {
  title: "Reading room · AskDocs",
};

export default function WorkspaceLayout({ children }: { children: React.ReactNode }) {
  return (
    <Suspense fallback={<FullScreenLoading />}>
      <WorkspaceGate>{children}</WorkspaceGate>
    </Suspense>
  );
}
