"use client";

import type { ReactNode } from "react";
import { LanguageProvider } from "@/lib/i18n";
import { ConversationProvider } from "./conversation-provider";
import { ThemeProvider } from "./theme-provider";

export function Providers({ children }: { children: ReactNode }) {
  return (
    <ThemeProvider>
      <LanguageProvider>
        <ConversationProvider>{children}</ConversationProvider>
      </LanguageProvider>
    </ThemeProvider>
  );
}
