import {
  buildMockReply,
  type AssistantReply,
} from "@/lib/assistant";
import { apiConfig } from "@/lib/config";
import {
  ensureVisitorSession,
  sendConversationMessage,
} from "@/lib/services/chat";

export interface AssistantResponse {
  content: string;
  reply: AssistantReply;
}

export interface AssistantService {
  replyTo(message: string, sessionScope?: string): Promise<AssistantResponse>;
}

const mockAssistantService: AssistantService = {
  async replyTo(message) {
    await new Promise<void>((resolve) => window.setTimeout(resolve, 450));

    const reply = buildMockReply(message);
    if (reply.intent === "none") {
      return {
        content:
          "Je n’ai pas trouvé de formation correspondante dans le catalogue local. Vous pouvez essayer une autre question sur les formations de l’IIT ou de l’ISB.",
        reply,
      };
    }

    if (reply.intent === "admission") {
      const admissionDetails = reply.programmes.some(
        (programme) => programme.prerequis.length > 0,
      )
        ? "Les prérequis disponibles sont indiqués sous chaque formation."
        : "Les conditions précises d’admission ne sont pas renseignées dans les données locales de démonstration. Consultez le site officiel de l’établissement pour obtenir les informations à jour.";

      return {
        content: `Voici les formations concernées.\n\n${admissionDetails}`,
        reply,
      };
    }

    if (reply.intent === "prospects") {
      const careerDetails = reply.programmes.some(
        (programme) => programme.debouches.length > 0,
      )
        ? "Les débouchés disponibles sont indiqués sous chaque formation."
        : "Les débouchés détaillés ne sont pas encore renseignés dans les données locales de démonstration. Consultez le site officiel de chaque formation.";

      return {
        content: `Voici les formations associées à votre question.\n\n${careerDetails}`,
        reply,
      };
    }

    return {
      content:
        "Voici les formations qui correspondent à votre question. Ces informations proviennent du catalogue local de démonstration et ne sont pas synchronisées avec le Backend.",
      reply,
    };
  },
};

const apiAssistantService: AssistantService = {
  async replyTo(message, sessionScope = "chat") {
    const sessionId = await ensureVisitorSession(sessionScope);
    const result = await sendConversationMessage(sessionId, message);
    return {
      content: result.response,
      reply: {
        intent: "general",
        programmes: [],
      },
    };
  },
};

export function getAssistantService(): AssistantService {
  return apiConfig.useMock ? mockAssistantService : apiAssistantService;
}
