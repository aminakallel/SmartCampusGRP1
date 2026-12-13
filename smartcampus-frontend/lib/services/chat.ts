import { apiFetch } from "@/lib/api-client";

export interface ConversationHistoryMessage {
  role: "user" | "assistant";
  content: string;
}

export interface ConversationMessageResponse {
  session_id: string | null;
  response: string;
}

/**
 * Sends the active conversation context without creating a persisted guest session.
 */
export async function sendConversationMessage(
  message: string,
  history: ConversationHistoryMessage[] = [],
): Promise<ConversationMessageResponse> {
  return apiFetch<ConversationMessageResponse>("/api/v1/conversation/message", {
    method: "POST",
    body: JSON.stringify({
      message,
      history,
    }),
  });
}
