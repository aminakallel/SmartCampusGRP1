"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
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
}

const ConversationContext = createContext<ConversationContextValue | null>(null);

function subscribeToHydration() {
  return () => {};
}

function getClientHydrationSnapshot() {
  return true;
}

function getServerHydrationSnapshot() {
  return false;
}

function getInitialConversationState() {
  if (typeof window === "undefined") {
    return {
      conversations: [] as Conversation[],
      activeConversationId: null as string | null,
      storageError: null as string | null,
      storageAvailable: true,
    };
  }

  try {
    const store = loadConversationStore();
    return {
      conversations: orderByRecent(store.conversations),
      activeConversationId: store.activeConversationId,
      storageError: null,
      storageAvailable: true,
    };
  } catch (error) {
    return {
      conversations: [] as Conversation[],
      activeConversationId: null,
      storageError:
        error instanceof Error
          ? error.message
          : "L’historique local n’a pas pu être lu.",
      storageAvailable: false,
    };
  }
}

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
  const [initialState] = useState(getInitialConversationState);
  const [conversations, setConversations] = useState<Conversation[]>(
    initialState.conversations,
  );
  const [activeConversationId, setActiveConversationId] = useState<string | null>(
    initialState.activeConversationId,
  );
  const isHydrated = useSyncExternalStore(
    subscribeToHydration,
    getClientHydrationSnapshot,
    getServerHydrationSnapshot,
  );
  const [isSending, setIsSending] = useState(false);
  const [storageError, setStorageError] = useState<string | null>(
    initialState.storageError,
  );
  const [storageAvailable, setStorageAvailable] = useState(
    initialState.storageAvailable,
  );
  const [pendingReply, setPendingReply] = useState<PendingReply | null>(null);
  const [sendError, setSendError] = useState<string | null>(null);
  const sendingRef = useRef(false);

  useEffect(() => {
    if (!isHydrated || !storageAvailable) return;
    try {
      saveConversationStore({ conversations, activeConversationId });
    } catch {
      const timeout = window.setTimeout(() => {
        setStorageAvailable(false);
        setStorageError(
          "Les conversations restent disponibles pendant cette visite, mais le stockage local est inaccessible.",
        );
      }, 0);
      return () => window.clearTimeout(timeout);
    }
  }, [activeConversationId, conversations, isHydrated, storageAvailable]);

  const createConversation = useCallback(() => {
    const now = new Date().toISOString();
    const conversation: Conversation = {
      id: crypto.randomUUID(),
      title: "Nouvelle conversation",
      messages: [],
      createdAt: now,
      updatedAt: now,
    };
    setConversations((current) => orderByRecent([conversation, ...current]));
    setActiveConversationId(conversation.id);
    setPendingReply(null);
    setSendError(null);
    return conversation.id;
  }, []);

  const selectConversation = useCallback((id: string) => {
    setActiveConversationId(id);
    setPendingReply(null);
    setSendError(null);
  }, []);

  const renameConversation = useCallback((id: string, title: string) => {
    const normalizedTitle = title.trim().slice(0, 80);
    if (!normalizedTitle) return;
    const now = new Date().toISOString();
    setConversations((current) =>
      orderByRecent(
        current.map((conversation) =>
          conversation.id === id
            ? { ...conversation, title: normalizedTitle, updatedAt: now }
            : conversation,
        ),
      ),
    );
  }, []);

  const deleteConversation = useCallback(
    (id: string) => {
      const remaining = conversations.filter(
        (conversation) => conversation.id !== id,
      );
      setConversations(remaining);
      if (activeConversationId === id) {
        setActiveConversationId(remaining[0]?.id ?? null);
      }
      if (pendingReply?.conversationId === id) {
        setPendingReply(null);
        setSendError(null);
      }
    },
    [activeConversationId, conversations, pendingReply],
  );

  const requestReply = useCallback(async (pending: PendingReply) => {
    if (sendingRef.current) return false;
    sendingRef.current = true;
    setIsSending(true);
    setPendingReply(null);
    setSendError(null);

    try {
      const response = await getAssistantService().replyTo(pending.content);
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
      if (!content || sendingRef.current) return false;

      const now = new Date().toISOString();
      const conversationId = activeConversationId ?? crypto.randomUUID();
      const userMessage = createMessage("user", content);
      setConversations((current) => {
        const existing = current.find(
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
          ...current.filter((item) => item.id !== conversationId),
        ]);
      });
      setActiveConversationId(conversationId);
      return requestReply({ conversationId, content });
    },
    [activeConversationId, requestReply],
  );

  const retryLastMessage = useCallback(() => {
    if (!pendingReply) return Promise.resolve(false);
    return requestReply(pendingReply);
  }, [pendingReply, requestReply]);

  const activeConversation = conversations.find(
    (conversation) => conversation.id === activeConversationId,
  );
  const visibleSendError =
    pendingReply?.conversationId === activeConversationId ? sendError : null;

  const value = useMemo<ConversationContextValue>(
    () => ({
      conversations,
      activeConversation,
      activeConversationId,
      isHydrated,
      isSending,
      storageError,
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
      activeConversationId,
      conversations,
      createConversation,
      deleteConversation,
      isHydrated,
      isSending,
      renameConversation,
      retryLastMessage,
      selectConversation,
      visibleSendError,
      sendMessage,
      storageError,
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
