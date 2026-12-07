import type { Metadata } from "next";
import HomeContent from "./home-content";

export const metadata: Metadata = {
  title: "Bienvenue sur SmartCampus AI",
  description:
    "Découvrez les formations de l’IIT et de l’ISB à Sfax et échangez avec l’assistant SmartCampus AI.",
};

export default function Home() {
  return <HomeContent />;
}
