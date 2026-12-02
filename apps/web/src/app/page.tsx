"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { Spinner } from "@/components/ui/primitives";
import { useApp } from "@/lib/store";

export default function Home() {
  const router = useRouter();
  const { hydrated, accessToken, user } = useApp();
  useEffect(() => {
    if (!hydrated) return;
    if (!accessToken) router.replace("/login");
    else if (user?.settings?.preferences?.onboarding_complete === false) router.replace("/onboarding");
    else router.replace("/dashboard");
  }, [hydrated, accessToken, user, router]);
  return (
    <div className="flex h-screen items-center justify-center">
      <Spinner />
    </div>
  );
}
