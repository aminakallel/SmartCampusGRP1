import type { Conversation, ConversationStore } from "./types";

const STORAGE_KEY = "smartcampus-conversations-v1";

function isConversation(value: unknown): value is Conversation {
  if (!value || typeof value !== "object") return false;
  const conversation = value as Record<string, unknown>;
  return (
    typeof conversation.id === "string" &&
    typeof conversation.title === "string" &&
    Array.isArray(conversation.messages) &&
    typeof conversation.createdAt === "string" &&
    typeof conversation.updatedAt === "string"
  );
}

export function loadConversationStore(): ConversationStore {
  const stored = window.localStorage.getItem(STORAGE_KEY);
  if (!stored) return { conversations: [], activeConversationId: null };

  const parsed: unknown = JSON.parse(stored);
  if (!parsed || typeof parsed !== "object") {
    throw new Error("Le format de l’historique local est invalide.");
  }

  const value = parsed as Record<string, unknown>;
  if (
    !Array.isArray(value.conversations) ||
    !value.conversations.every(isConversation) ||
    (value.activeConversationId !== null &&
      typeof value.activeConversationId !== "string")
  ) {
    throw new Error("Le format de l’historique local est invalide.");
  }

  return {
    conversations: value.conversations,
    activeConversationId: value.activeConversationId,
  };
}

export function saveConversationStore(store: ConversationStore): void {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(store));
}
