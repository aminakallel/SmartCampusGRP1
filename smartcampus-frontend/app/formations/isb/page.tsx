import type { Metadata } from "next";
import ProgrammeListPage from "@/components/home/programme-list-page";

export const metadata: Metadata = { title: "Formations ISB" };

export default function IsbProgrammesPage() {
  return <ProgrammeListPage establishment="ISB" />;
}
