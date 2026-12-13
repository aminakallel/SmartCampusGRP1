import {
  buildMockReply,
  type AssistantReply,
  type ReplyIntent,
} from "@/lib/assistant";
import { apiConfig } from "@/lib/config";
import { MOCK_PROGRAMMES } from "@/lib/mock-data";
import {
  type ConversationHistoryMessage,
  sendConversationMessage,
} from "@/lib/services/chat";

export interface AssistantResponse {
  content: string;
  reply: AssistantReply;
}

export interface AssistantService {
  replyTo(
    message: string,
    history?: ConversationHistoryMessage[],
  ): Promise<AssistantResponse>;
}

function normalizeText(value: string): string {
  return value
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
}

function matchMentionedProgrammes(responseText: string, queryText: string) {
  const normalizedResponse = normalizeText(responseText);
  const mentioned = MOCK_PROGRAMMES.filter((programme) =>
    normalizedResponse.includes(normalizeText(programme.nom)),
  );
  let intent: ReplyIntent = "formations";
  const q = normalizeText(queryText);
  if (q.includes("condition") || q.includes("prerequis") || q.includes("admission")) {
    intent = "admission";
  } else if (q.includes("debouche") || q.includes("metier") || q.includes("carriere")) {
    intent = "prospects";
  }
  return { intent, programmes: mentioned };
}

const mockAssistantService: AssistantService = {
  async replyTo(message) {
    await new Promise<void>((resolve) => window.setTimeout(resolve, 60));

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
      content: "Voici les formations qui correspondent à votre question :",
      reply,
    };
  },
};

const apiAssistantService: AssistantService = {
  async replyTo(message, history = []) {
    const result = await sendConversationMessage(message, history);
    const reply = matchMentionedProgrammes(result.response, message);
    return {
      content: result.response,
      reply,
    };
  },
};

export function getAssistantService(): AssistantService {
  return apiConfig.useMock ? mockAssistantService : apiAssistantService;
}
