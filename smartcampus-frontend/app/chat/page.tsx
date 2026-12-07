import type { Metadata } from "next";
import ChatPage from "@/components/chat/chat-page";

export const metadata: Metadata = {
  title: "Assistant IA",
  description:
    "Échangez avec l’assistant SmartCampus AI sur les formations de l’IIT et de l’ISB.",
};

export default function AssistantRoute() {
  return <ChatPage />;
}
