import { Suspense } from "react";
import { DocumentsView } from "@/components/workspace/DocumentsView";

// The workspace renders only in the browser (the sign-in token lives in localStorage),
// so Next can't prerender an instant shell for it: opt out of that check.
export const instant = false;

export default function DocumentsPage() {
  // DocumentsView reads ?doc= from the URL, which needs a Suspense boundary.
  return (
    <Suspense>
      <DocumentsView />
    </Suspense>
  );
}
