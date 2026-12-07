import type { ChatMessage } from "@/types";
import type { AssistantReply } from "@/lib/assistant";

export interface ConversationMessage extends ChatMessage {
  reply?: AssistantReply;
}

export interface Conversation {
  id: string;
  title: string;
  messages: ConversationMessage[];
  createdAt: string;
  updatedAt: string;
}

export interface ConversationStore {
  conversations: Conversation[];
  activeConversationId: string | null;
}
