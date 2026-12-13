"use client";

import { usePathname } from "next/navigation";
import type { ReactNode } from "react";

/** N'affiche son contenu que sur le site public (pas sur /dashboard, /connexion, /inscription ni /admin). */
export default function PublicOnly({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  if (
    pathname.startsWith("/dashboard") ||
    pathname.startsWith("/connexion") ||
    pathname.startsWith("/inscription") ||
    pathname.startsWith("/mot-de-passe-oublie") ||
    pathname.startsWith("/reinitialiser-mot-de-passe") ||
    pathname.startsWith("/admin")
  ) {
    return null;
  }
  return <>{children}</>;
}