"use client";

import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { useRouter } from "next/navigation";
import { ChatProgrammeCards } from "@/components/chat/programme-cards";
import { useConversations } from "@/components/providers/conversation-provider";
import { Badge } from "@/components/ui/badge";
import Button from "@/components/ui/button";
import { Icon } from "@/components/ui/icons";
import { apiConfig } from "@/lib/config";
import { useTranslation } from "@/lib/i18n";
import { ROUTES } from "@/lib/routes";

const suggestedQuestions = [
  "Quelles formations propose l’IIT ?",
  "Quelles formations propose l’ISB ?",
  "Quels sont les tarifs des formations ?",
  "Comment faire ma préinscription ?",
];

export default function ChatPage() {
  const router = useRouter();
  const { t } = useTranslation();
  const {
    activeConversation,
    createConversation,
    isHydrated,
    isSending,
    storageError,
    sendError,
    sendMessage,
    retryLastMessage,
  } = useConversations();
  const [draft, setDraft] = useState("");
  const scrollContainer = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const handledNewConversation = useRef(false);

  useEffect(() => {
    if (!isHydrated || handledNewConversation.current) return;
    if (new URLSearchParams(window.location.search).get("new") !== "1") return;

    handledNewConversation.current = true;
    createConversation();
    router.replace(ROUTES.chat, { scroll: false });
  }, [createConversation, isHydrated, router]);

  useEffect(() => {
    const reducedMotion = window.matchMedia(
      "(prefers-reduced-motion: reduce)",
    ).matches;
    bottomRef.current?.scrollIntoView({
      behavior: reducedMotion ? "auto" : "smooth",
      block: "end",
    });
  }, [activeConversation?.messages, isSending]);

  async function submitMessage(content: string) {
    const sent = await sendMessage(content);
    if (sent) setDraft("");
  }

  function onInputKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      void submitMessage(draft);
    }
  }

  const messages = activeConversation?.messages ?? [];

  return (
    <div className="mx-auto flex h-full max-w-4xl flex-col px-4 sm:px-6">
      <header className="flex shrink-0 items-center justify-between gap-4 border-b border-line py-4">
        <div>
          <h1 className="text-lg font-semibold text-ink">Assistant IA</h1>
          <p className="text-xs text-muted">
            Orientation et formations IIT · ISB
          </p>
        </div>
        <Badge tone={apiConfig.useMock ? "neutral" : "success"}>
          {apiConfig.useMock ? "Données de démonstration" : "Connecté · API & LLM"}
        </Badge>
      </header>

      <div
        ref={scrollContainer}
        aria-live="polite"
        aria-relevant="additions text"
        className="min-h-0 flex-1 overflow-y-auto py-6"
      >
        {storageError ? (
          <p
            role="status"
            className="mx-auto mb-5 max-w-3xl rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-sm text-ink"
          >
            {storageError}
          </p>
        ) : null}

        {!isHydrated ? (
          <div
            aria-label="Chargement des conversations"
            aria-busy="true"
            className="mx-auto max-w-3xl space-y-4"
          >
            <div className="h-16 animate-pulse rounded-xl bg-surface-muted motion-reduce:animate-none" />
            <div className="ml-auto h-12 w-2/3 animate-pulse rounded-xl bg-surface-muted motion-reduce:animate-none" />
          </div>
        ) : messages.length === 0 ? (
          <div className="mx-auto flex min-h-full max-w-2xl flex-col justify-center py-8">
            <span className="mb-5 flex h-12 w-12 items-center justify-center rounded-2xl bg-iit/10 text-iit">
              <Icon name="sparkles" size={24} />
            </span>
            <h2 className="text-2xl font-semibold tracking-tight text-ink sm:text-3xl">
              Bonjour, comment pouvons-nous vous orienter ?
            </h2>
            <p className="mt-3 max-w-xl leading-7 text-muted">
              {apiConfig.useMock
                ? "Posez une question sur les formations de l’IIT ou de l’ISB. L’assistant s’appuie sur des données locales de démonstration, sans connexion au Backend."
                : "Posez votre question en français, tunisien ou Arabizi sur les parcours de l’IIT et de l’ISB."}
            </p>
            <div className="mt-7 grid gap-3 sm:grid-cols-2">
              {suggestedQuestions.map((question) => (
                <button
                  key={question}
                  type="button"
                  disabled={isSending}
                  onClick={() => void submitMessage(question)}
                  className="min-h-14 rounded-xl border border-line bg-surface px-4 py-3 text-left text-sm text-ink transition-colors hover:border-iit/50 hover:bg-surface-muted disabled:opacity-60"
                >
                  {question}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="mx-auto max-w-3xl space-y-7">
            {messages.map((message) =>
              message.role === "user" ? (
                <div key={message.id} className="flex justify-end">
                  <p
                    dir="auto"
                    className="max-w-[88%] rounded-2xl rounded-br-md bg-iit px-4 py-3 text-sm leading-7 whitespace-pre-wrap text-primary-foreground sm:max-w-[80%]"
                  >
                    {message.content}
                  </p>
                </div>
              ) : (
                <article
                  key={message.id}
                  className="flex items-start gap-3 text-sm leading-7 text-ink"
                >
                  <span className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-isb/10 text-isb">
                    <Icon name="sparkles" size={17} />
                  </span>
                    <div className="min-w-0 flex-1">
                      <p dir="auto" className="whitespace-pre-wrap">
                        {message.content}
                      </p>
                      {"reply" in message && message.reply?.programmes.length ? (
                        <div className="mt-4 max-w-2xl">
                          <ChatProgrammeCards
                            intent={message.reply.intent}
                            programmes={message.reply.programmes}
                          />
                        </div>
                      ) : null}
                    </div>
                </article>
              ),
            )}

            {isSending ? (
              <div
                role="status"
                aria-label={t("chat.isTyping")}
                className="flex items-center gap-3 text-sm text-muted"
              >
                <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-isb/10 text-isb">
                  <Icon name="sparkles" size={17} />
                </span>
                <span className="flex items-center gap-2">
                  <span className="flex gap-1">
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:0ms] motion-reduce:animate-none" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:150ms] motion-reduce:animate-none" />
                    <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted [animation-delay:300ms] motion-reduce:animate-none" />
                  </span>
                  <span className="text-xs">L’assistant rédige sa réponse…</span>
                </span>
              </div>
            ) : null}

            {sendError ? (
              <div
                role="alert"
                className="ml-11 flex flex-wrap items-center gap-3 text-sm text-danger"
              >
                <span>{sendError}</span>
                <button
                  type="button"
                  onClick={() => void retryLastMessage()}
                  className="font-semibold underline underline-offset-2"
                >
                  Réessayer
                </button>
              </div>
            ) : null}
            <div ref={bottomRef} />
          </div>
        )}
      </div>

      <form
        onSubmit={(event) => {
          event.preventDefault();
          void submitMessage(draft);
        }}
        className="shrink-0 border-t border-line bg-paper py-4"
      >
        <div className="mx-auto max-w-3xl rounded-2xl border border-line bg-surface p-2 shadow-card focus-within:border-iit/60 focus-within:ring-2 focus-within:ring-iit/15">
          <label htmlFor="assistant-message" className="sr-only">
            {t("chat.messageLabel")}
          </label>
          <textarea
            id="assistant-message"
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={onInputKeyDown}
            placeholder={t("chat.placeholder")}
            rows={2}
            maxLength={4000}
            disabled={!isHydrated || isSending}
            className="max-h-40 min-h-12 w-full resize-y bg-transparent px-3 py-2 text-sm leading-6 text-ink outline-none placeholder:text-muted disabled:opacity-60"
          />
          <div className="flex items-center justify-between gap-3 px-2 pb-1">
            <p className="text-[11px] leading-5 text-muted">
              Entrée pour envoyer · Maj+Entrée pour une nouvelle ligne
            </p>
            <Button
              type="submit"
              size="sm"
              disabled={!isHydrated || isSending || draft.trim().length === 0}
              aria-label={t("chat.sendMessage")}
              loading={isSending}
              className="shrink-0"
            >
              <Icon name="send" size={16} />
              <span className="hidden sm:inline">Envoyer</span>
            </Button>
          </div>
        </div>
        <p className="mx-auto mt-2 max-w-3xl text-center text-[11px] leading-5 text-muted">
          L’historique est enregistré sur cet appareil pour votre compte. Sans
          compte connecté, vos échanges ne sont pas conservés.
        </p>
      </form>
    </div>
  );
}
