"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  loadConversationStore,
  saveConversationStore,
} from "@/lib/conversations/storage";
import type {
  Conversation,
  ConversationMessage,
} from "@/lib/conversations/types";
import { getAssistantService } from "@/lib/services/assistant";
import type { ConversationHistoryMessage } from "@/lib/services/chat";
import {
  getAccessToken,
  useSession,
  verifySession,
} from "@/lib/admin/auth";

interface ConversationContextValue {
  conversations: Conversation[];
  activeConversation: Conversation | undefined;
  activeConversationId: string | null;
  isHydrated: boolean;
  isSending: boolean;
  storageError: string | null;
  sendError: string | null;
  createConversation: () => string;
  selectConversation: (id: string) => void;
  renameConversation: (id: string, title: string) => void;
  deleteConversation: (id: string) => void;
  sendMessage: (content: string) => Promise<boolean>;
  retryLastMessage: () => Promise<boolean>;
}

interface PendingReply {
  conversationId: string;
  content: string;
  history: ConversationHistoryMessage[];
}

const ConversationContext = createContext<ConversationContextValue | null>(null);

function createMessage(
  role: ConversationMessage["role"],
  content: string,
  reply?: ConversationMessage["reply"],
): ConversationMessage {
  return {
    id: crypto.randomUUID(),
    role,
    content,
    createdAt: new Date().toISOString(),
    ...(reply ? { reply } : {}),
  };
}

function orderByRecent(conversations: Conversation[]): Conversation[] {
  return [...conversations].sort(
    (first, second) =>
      new Date(second.updatedAt).getTime() -
      new Date(first.updatedAt).getTime(),
  );
}

export function ConversationProvider({ children }: { children: ReactNode }) {
  const user = useSession();
  const sessionScope =
    user === undefined
      ? null
      : user === null
        ? "guest"
        : `${user.id}:${getAccessToken() ?? ""}`;
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    null,
  );
  const [stateScope, setStateScope] = useState("guest");
  const [isSending, setIsSending] = useState(false);
  const [storageError, setStorageError] = useState<string | null>(null);
  const [storageAvailable, setStorageAvailable] = useState(true);
  const [pendingReply, setPendingReply] = useState<PendingReply | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const sendingRef = useRef(false);

  const isHydrated =
    sessionScope === "guest" ||
    (sessionScope !== null && stateScope === sessionScope);
  const scopedConversations = useMemo(
    () =>
      sessionScope !== null && stateScope === sessionScope
        ? conversations
        : [],
    [conversations, sessionScope, stateScope],
  );
  const scopedActiveConversationId =
    sessionScope !== null && stateScope === sessionScope
      ? activeConversationId
      : null;

  useEffect(() => {
    if (!user) return;
    let active = true;
    void verifySession().then((verifiedUser) => {
      if (!active || !verifiedUser || verifiedUser.id !== user.id) return;
      try {
        const store = loadConversationStore(verifiedUser.id);
        setConversations(orderByRecent(store.conversations));
        setActiveConversationId(store.activeConversationId);
        setStorageAvailable(true);
        setStorageError(null);
      } catch (error) {
        setConversations([]);
        setActiveConversationId(null);
        setStorageAvailable(false);
        setStorageError(
          error instanceof Error
            ? error.message
            : "L’historique du compte n’a pas pu être lu.",
        );
      }
      setStateScope(sessionScope ?? "");
      setPendingReply(null);
      setSendError(null);
    });
    return () => {
      active = false;
    };
  }, [sessionScope, user]);

  useEffect(() => {
    if (
      !user ||
      sessionScope === null ||
      stateScope !== sessionScope ||
      !storageAvailable
    ) {
      return;
    }
    try {
      saveConversationStore(user.id, { conversations, activeConversationId });
    } catch {
      const timeout = window.setTimeout(() => {
        setStorageAvailable(false);
        setStorageError(
          "Les conversations restent disponibles pendant cette visite, mais le stockage local est inaccessible.",
        );
      }, 0);
      return () => window.clearTimeout(timeout);
    }
  }, [
    activeConversationId,
    conversations,
    sessionScope,
    stateScope,
    storageAvailable,
    user,
  ]);

  const createConversation = useCallback(() => {
    if (!isHydrated || sessionScope === null) return "";
    const now = new Date().toISOString();
    const conversation: Conversation = {
      id: crypto.randomUUID(),
      title: "Nouvelle conversation",
      messages: [],
      createdAt: now,
      updatedAt: now,
    };
    setStateScope(sessionScope);
    setConversations((current) =>
      orderByRecent([
        conversation,
        ...(stateScope === sessionScope ? current : []),
      ]),
    );
    setActiveConversationId(conversation.id);
    setPendingReply(null);
    setSendError(null);
    return conversation.id;
  }, [isHydrated, sessionScope, stateScope]);

  const selectConversation = useCallback((id: string) => {
    if (!scopedConversations.some((conversation) => conversation.id === id)) {
      return;
    }
    setActiveConversationId(id);
    setPendingReply(null);
    setSendError(null);
  }, [scopedConversations]);

  const renameConversation = useCallback((id: string, title: string) => {
    if (!isHydrated || sessionScope === null) return;
    const normalizedTitle = title.trim().slice(0, 80);
    if (!normalizedTitle) return;
    const now = new Date().toISOString();
    setStateScope(sessionScope);
    setConversations((current) =>
      orderByRecent(
        (stateScope === sessionScope ? current : []).map((conversation) =>
          conversation.id === id
            ? { ...conversation, title: normalizedTitle, updatedAt: now }
            : conversation,
        ),
      ),
    );
  }, [isHydrated, sessionScope, stateScope]);

  const deleteConversation = useCallback(
    (id: string) => {
      if (!isHydrated || sessionScope === null) return;
      const remaining = scopedConversations.filter(
        (conversation) => conversation.id !== id,
      );
      setStateScope(sessionScope);
      setConversations(remaining);
      if (activeConversationId === id) {
        setActiveConversationId(remaining[0]?.id ?? null);
      }
      if (pendingReply?.conversationId === id) {
        setPendingReply(null);
        setSendError(null);
      }
    },
    [
      activeConversationId,
      isHydrated,
      pendingReply,
      scopedConversations,
      sessionScope,
    ],
  );

  const requestReply = useCallback(async (pending: PendingReply) => {
    if (sendingRef.current) return false;
    sendingRef.current = true;
    setIsSending(true);
    setPendingReply(null);
    setSendError(null);

    try {
      const response = await getAssistantService().replyTo(
        pending.content,
        pending.history,
      );
      const message = createMessage(
        "assistant",
        response.content,
        response.reply,
      );
      const now = new Date().toISOString();
      setConversations((current) =>
        orderByRecent(
          current.map((conversation) =>
            conversation.id === pending.conversationId
              ? {
                  ...conversation,
                  messages: [...conversation.messages, message],
                  updatedAt: now,
                }
              : conversation,
          ),
        ),
      );
      setPendingReply(null);
      return true;
    } catch (error) {
      setPendingReply(pending);
      setSendError(
        error instanceof Error
          ? error.message
          : "La réponse n’a pas pu être générée. Réessayez dans un instant.",
      );
      return false;
    } finally {
      sendingRef.current = false;
      setIsSending(false);
    }
  }, []);

  const sendMessage = useCallback(
    async (rawContent: string) => {
      const content = rawContent.trim();
      if (
        !content ||
        sendingRef.current ||
        !isHydrated ||
        sessionScope === null
      ) {
        return false;
      }

      const now = new Date().toISOString();
      const conversationId =
        scopedActiveConversationId ?? crypto.randomUUID();
      const history: ConversationHistoryMessage[] = (
        scopedConversations.find(
          (conversation) => conversation.id === conversationId,
        )?.messages ?? []
      )
        .slice(-20)
        .flatMap((message) =>
          message.role === "user" || message.role === "assistant"
            ? [{ role: message.role, content: message.content }]
            : [],
        );
      const userMessage = createMessage("user", content);
      setStateScope(sessionScope);
      setConversations((current) => {
        const currentConversations =
          stateScope === sessionScope ? current : [];
        const existing = currentConversations.find(
          (conversation) => conversation.id === conversationId,
        );
        const conversation: Conversation = existing ?? {
          id: conversationId,
          title: "Nouvelle conversation",
          messages: [],
          createdAt: now,
          updatedAt: now,
        };
        const title =
          conversation.title === "Nouvelle conversation"
            ? content.slice(0, 48)
            : conversation.title;
        const updated = {
          ...conversation,
          title,
          messages: [...conversation.messages, userMessage],
          updatedAt: now,
        };
        return orderByRecent([
          updated,
          ...currentConversations.filter((item) => item.id !== conversationId),
        ]);
      });
      setActiveConversationId(conversationId);
      return requestReply({ conversationId, content, history });
    },
    [
      isHydrated,
      requestReply,
      scopedConversations,
      scopedActiveConversationId,
      sessionScope,
      stateScope,
    ],
  );

  const retryLastMessage = useCallback(() => {
    if (!pendingReply) return Promise.resolve(false);
    return requestReply(pendingReply);
  }, [pendingReply, requestReply]);

  const visibleStorageError =
    user && sessionScope === stateScope ? storageError : null;
  const activeConversation = scopedConversations.find(
    (conversation) => conversation.id === scopedActiveConversationId,
  );
  const visibleSendError =
    pendingReply?.conversationId === activeConversationId ? sendError : null;

  const value = useMemo<ConversationContextValue>(
    () => ({
      conversations: user ? scopedConversations : [],
      activeConversation,
      activeConversationId: scopedActiveConversationId,
      isHydrated,
      isSending,
      storageError: visibleStorageError,
      sendError: visibleSendError,
      createConversation,
      selectConversation,
      renameConversation,
      deleteConversation,
      sendMessage,
      retryLastMessage,
    }),
    [
      activeConversation,
      scopedConversations,
      scopedActiveConversationId,
      createConversation,
      deleteConversation,
      isHydrated,
      isSending,
      renameConversation,
      retryLastMessage,
      selectConversation,
      visibleSendError,
      sendMessage,
      user,
      visibleStorageError,
    ],
  );

  return (
    <ConversationContext.Provider value={value}>
      {children}
    </ConversationContext.Provider>
  );
}

export function useConversations() {
  const context = useContext(ConversationContext);
  if (!context) {
    throw new Error(
      "useConversations doit être utilisé dans ConversationProvider.",
    );
  }
  return context;
}
