import type { Conversation, ConversationStore } from "./types";

const STORAGE_KEY_PREFIX = "smartcampus-conversations-v1:";

function storageKey(userId: string): string {
  if (!userId.trim()) {
    throw new Error("Un compte connecté est requis pour accéder à l’historique.");
  }
  return `${STORAGE_KEY_PREFIX}${encodeURIComponent(userId)}`;
}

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

function withoutEmptyConversations(store: ConversationStore): ConversationStore {
  const conversations = store.conversations.filter(
    (conversation) => conversation.messages.length > 0,
  );
  const activeConversationId = conversations.some(
    (conversation) => conversation.id === store.activeConversationId,
  )
    ? store.activeConversationId
    : conversations[0]?.id ?? null;

  return { conversations, activeConversationId };
}

export function loadConversationStore(userId: string): ConversationStore {
  const stored = window.localStorage.getItem(storageKey(userId));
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

  return withoutEmptyConversations({
    conversations: value.conversations,
    activeConversationId: value.activeConversationId,
  });
}

export function saveConversationStore(
  userId: string,
  store: ConversationStore,
): void {
  window.localStorage.setItem(
    storageKey(userId),
    JSON.stringify(withoutEmptyConversations(store)),
  );
}
