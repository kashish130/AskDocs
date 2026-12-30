import { UsageView } from "@/components/workspace/UsageView";

// The workspace renders only in the browser (the sign-in token lives in localStorage),
// so Next can't prerender an instant shell for it: opt out of that check.
export const instant = false;

export default function UsagePage() {
  return <UsageView />;
}
