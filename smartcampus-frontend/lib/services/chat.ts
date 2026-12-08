import { apiFetch } from "@/lib/api-client";

const VISITOR_SESSION_PREFIX = "smartcampus.visitor_session_id";

interface GuestSessionResponse {
  session_id: string;
  conversation_id: string;
  created_at: string;
  expires_at: string;
}

export interface ConversationMessageResponse {
  session_id: string;
  response: string;
}

function storageKeyFor(scope: string): string {
  return `${VISITOR_SESSION_PREFIX}.${scope}`;
}

/**
 * Crée ou réutilise une session visiteur anonyme SA-25 pour le chat.
 */
export async function ensureVisitorSession(scope = "default"): Promise<string> {
  const key = storageKeyFor(scope);
  if (typeof window !== "undefined") {
    const existing = window.sessionStorage.getItem(key);
    if (existing) {
      try {
        await apiFetch<GuestSessionResponse>("/api/v1/sessions/visiteur", {
          headers: { "X-Session-ID": existing },
        });
        return existing;
      } catch {
        window.sessionStorage.removeItem(key);
      }
    }
  }

  const created = await apiFetch<GuestSessionResponse>(
    "/api/v1/sessions/visiteur",
    { method: "POST" },
  );
  if (typeof window !== "undefined") {
    window.sessionStorage.setItem(key, created.session_id);
  }
  return created.session_id;
}

/**
 * Envoie un message vers l'endpoint unifié SA-36 (/api/v1/conversation/message).
 */
export async function sendConversationMessage(
  sessionId: string,
  message: string,
): Promise<ConversationMessageResponse> {
  return apiFetch<ConversationMessageResponse>("/api/v1/conversation/message", {
    method: "POST",
    body: JSON.stringify({
      session_id: sessionId,
      message,
    }),
  });
}
