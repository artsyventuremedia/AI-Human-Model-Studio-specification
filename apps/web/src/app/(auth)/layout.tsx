import { Suspense } from "react";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden px-4 py-10">
      <div className="pointer-events-none absolute -left-40 -top-40 size-[36rem] rounded-full bg-fuchsia-600/20 blur-3xl" />
      <div className="pointer-events-none absolute -bottom-40 -right-40 size-[36rem] rounded-full bg-violet-600/20 blur-3xl" />
      <div className="relative w-full max-w-md">
        <Suspense>{children}</Suspense>
      </div>
    </div>
  );
}
