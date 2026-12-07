"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useSession } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

export default function AdminEntryPage() {
  const router = useRouter();
  const user = useSession();

  useEffect(() => {
    if (user === undefined) return;
    if (user?.role === "admin") {
      router.replace(ROUTES.dashboard);
    } else if (user?.role === "candidat") {
      router.replace(ROUTES.home);
    } else {
      router.replace(ROUTES.connexion);
    }
  }, [user, router]);

  return <div className="min-h-screen bg-paper" aria-busy="true" />;
}

