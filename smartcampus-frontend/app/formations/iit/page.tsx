import type { Metadata } from "next";
import ProgrammeListPage from "@/components/home/programme-list-page";

export const metadata: Metadata = { title: "Formations IIT" };

export default function IitProgrammesPage() {
  return <ProgrammeListPage establishment="IIT" />;
}
