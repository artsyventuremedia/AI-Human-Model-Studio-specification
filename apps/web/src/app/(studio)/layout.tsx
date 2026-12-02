import { Suspense } from "react";
import { AppShell } from "@/components/shell";

export default function StudioLayout({ children }: { children: React.ReactNode }) {
  return (
    <AppShell>
      <Suspense>{children}</Suspense>
    </AppShell>
  );
}
