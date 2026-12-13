"use client";

import Link from "next/link";
import type { MouseEventHandler } from "react";
import {
  buttonStyles,
  type ButtonSize,
  type ButtonVariant,
} from "@/components/ui/button";
import { useSession } from "@/lib/admin/auth";
import { ROUTES } from "@/lib/routes";

interface CreateAccountLinkProps {
  className?: string;
  size?: ButtonSize;
  variant?: ButtonVariant;
  onClick?: MouseEventHandler<HTMLAnchorElement>;
}

export function CreateAccountLink({
  className,
  size = "md",
  variant = "secondary",
  onClick,
}: CreateAccountLinkProps) {
  const user = useSession();
  if (user !== null) return null;

  return (
    <Link
      href={ROUTES.inscription}
      onClick={onClick}
      className={buttonStyles(variant, size, className)}
    >
      Créer un compte
    </Link>
  );
}
