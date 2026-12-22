import { OrgShell } from "@/components/workspace/OrgShell";

// The workspace renders only in the browser (the sign-in token lives in localStorage),
// so Next can't prerender an instant shell for it: opt out of that check.
export const instant = false;

export default function OrgLayout({ children }: { children: React.ReactNode }) {
  return <OrgShell>{children}</OrgShell>;
}
