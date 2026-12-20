from datetime import datetime, timedelta, timezone
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

from app.catalogue_consultation.schemas import Programme
from app.conversation.schemas import (
    ConversationDocumentSource,
    ConversationHistoryMessage,
    ConversationResponse,
    ConversationWebSource,
)
from app.conversation_memory.service import TemporaryMemoryService
from app.catalogue_consultation.repository import CatalogueRepository
from app.core.errors import AppError
from app.llm.service import LLMService
from app.rag.rag_chain import RAGChain
from app.rag.schemas import RAGPassage


_GREETING_MESSAGES = {"bonjour", "salut", "bonsoir", "hello", "aslema", "salam", "marhba"}
_THANKS_MESSAGES = {"merci", "merci beaucoup", "chokran", "shokran", "thanks", "thank you", "yaatik essaha", "aaychek", "3aychek"}
_CHECK_IN_MESSAGES = {
    "cv",
    "ça va",
    "ca va",
    "comment ça va",
    "comment ca va",
    "labes",
    "labess",
}
_TARIFF_TERMS = {
    "tarif",
    "tarifs",
    "prix",
    "frais",
    "scolarite",
    "cout",
    "mensualite",
    "mensualites",
    "echeance",
    "echeances",
    "remise",
    "paiement",
    "payer",
    "flous",
    "tkallef",
    "dt",
    "tnd",
    "eur",
}
_PREINSCRIPTION_TERMS = {
    "preinscription",
    "preinscrire",
    "inscrire",
    "postuler",
    "candidater",
}
_SYNONYM_TOKENS = {
    "cyber": "cybersecurite",
    "dev": "developpement",
    "compta": "comptabilite",
    "rh": "ressources humaines",
    "elec": "electrique",
    "meca": "mecanique",
    "indus": "industriel",
    "econ": "economiques",
    "eco": "economiques",
}
_TARIFS_DIR = Path(__file__).resolve().parent.parent / "catalogue_consultation" / "data"
_CATALOGUE_STOP_WORDS = {
    "a",
    "aller",
    "an",
    "annee",
    "au",
    "aux",
    "avec",
    "bac",
    "comment",
    "combien",
    "conditions",
    "choisir",
    "domaine",
    "d",
    "dans",
    "de",
    "des",
    "debouche",
    "debouches",
    "du",
    "elle",
    "en",
    "et",
    "faire",
    "etudes",
    "formation",
    "formations",
    "filiere",
    "filieres",
    "inscription",
    "iit",
    "isb",
    "je",
    "la",
    "le",
    "les",
    "l",
    "ma",
    "moyenne",
    "mon",
    "niveau",
    "mais",
    "parcours",
    "pour",
    "propose",
    "proposes",
    "peux",
    "quelles",
    "quels",
    "quelle",
    "quel",
    "recherche",
    "cherche",
    "sais",
    "si",
    "ou",
    "ne",
    "salut",
    "etude",
    "etudes",
    "sont",
    "sur",
    "une",
    "un",
    "vos",
    "votre",
    "veux",
    "continuer",
    "etudier",
    "sfax",
    "existe",
}
_ADMISSION_TERMS = {
    "admission",
    "admettre",
    "conditions",
    "pre",
    "prerequis",
    "requis",
}
_CAREER_TERMS = {"carriere", "debouche", "debouches", "emploi", "metier", "metiers"}
_COMPLETED_LICENCE_TERMS = {
    "diplome",
    "diplomee",
    "diplomes",
    "ai",
    "eu",
    "obtenu",
    "obtenue",
    "obtenir",
    "obtention",
    "termine",
    "terminee",
    "valide",
    "validee",
}
_ADVICE_TERMS = {
    "choisir",
    "conseille",
    "conseiller",
    "conseil",
    "conseillez",
    "orientation",
    "orienter",
    "recommande",
    "recommander",
    "recommandez",
    "etudier",
}
_COURSE_TERMS = {
    "catalogue",
    "etude",
    "etudes",
    "etudier",
    "formation",
    "formations",
    "filiere",
    "filieres",
    "parcours",
    "programme",
    "programmes",
}
_DURATION_TERMS = {
    "annee",
    "annees",
    "an",
    "ans",
    "combien",
    "duree",
    "semestre",
    "semestres",
}
_ARABIZI_WORDS = {
    "3am": "annee",
    "3andi": "ai",
    "a9ra": "etudier",
    "ama": "mais",
    "aslema": "salut",
    "7aja": "chose",
    "9adeh": "combien",
    "bch": "veux",
    "ba3d": "apres",
    "baad": "apres",
    "b3d": "apres",
    "bech": "veux",
    "chneya": "quelle",
    "chniya": "quelle",
    "chnoa": "quelle",
    "chnoua": "quelle",
    "chnowa": "quelle",
    "ena": "je",
    "f": "dans",
    "famma": "existe",
    "fama": "existe",
    "fel": "dans",
    "fi": "dans",
    "fih": "dans",
    "kadeh": "combien",
    "9adeh": "combien",
    "kifech": "comment",
    "kifesh": "comment",
    "labes": "ca va",
    "labess": "ca va",
    "marhba": "bonjour",
    "men": "de",
    "moyenni": "moyenne",
    "mte3ha": "formation",
    "na3rafch": "sais",
    "na3refch": "sais",
    "na3mel": "faire",
    "naamel": "faire",
    "naarech": "sais",
    "na9ra": "etudier",
    "najem": "peux",
    "najm": "peux",
    "nemchi": "choisir",
    "nheb": "veux",
    "n7eb": "veux",
    "n7ib": "veux",
    "n9ra": "etudier",
    "slm": "salut",
    "tansa7ni": "conseiller",
    "tnas7ni": "conseiller",
    "info": "informatique",
    "ia": "intelligence artificielle",
    "ken": "si",
    "nkammel": "continuer",
    "wala": "ou",
    "w": "et",
    "flous": "tarif",
    "tkallef": "tarif",
    "chokran": "merci",
    "shokran": "merci",
}


@lru_cache
def _load_tariffs_index() -> tuple[dict[str, str], dict[str, str]]:
    """Build cached human-readable tariff summaries indexed by programme slug."""
    iit_by_slug: dict[str, str] = {}
    isb_by_slug: dict[str, str] = {}

    iit_path = _TARIFS_DIR / "tarifs_iit.json"
    if iit_path.exists():
        data = json.loads(iit_path.read_text(encoding="utf-8-sig"))
        for grille in data.get("grilles", []):
            if grille.get("categorie") != "national":
                continue
            devise = grille.get("devise", "DT")
            annees = grille.get("annees", [])
            if not annees:
                continue
            a1 = annees[0]
            langue = grille.get("langue")
            lang_label = f" ({langue})" if langue else ""
            mensuel = a1.get("modes_paiement", {}).get("mensuel")
            mensuel_text = (
                f", soit {mensuel['premiere_echeance']} {devise} puis {mensuel['nombre_echeances_suivantes']}×{mensuel['echeances_suivantes']} {devise}/mois"
                if isinstance(mensuel, dict)
                else ""
            )
            summary = (
                f"Année {a1.get('annee', 1)}{lang_label} : "
                f"{a1.get('total')} {devise}/an "
                f"(inscription {a1.get('droit_inscription')} {devise} + scolarité {a1.get('scolarite')} {devise}"
                f"{mensuel_text})"
            )
            for slug in grille.get("programmes", []):
                if slug not in iit_by_slug:
                    iit_by_slug[slug] = summary
                elif summary not in iit_by_slug[slug]:
                    iit_by_slug[slug] += f" | {summary}"

    isb_path = _TARIFS_DIR / "tarifs_isb.json"
    if isb_path.exists():
        data = json.loads(isb_path.read_text(encoding="utf-8-sig"))
        devise = data.get("devise", "DT")
        remise = data.get("paiement_comptant", {}).get("remise_pourcentage")
        remise_text = f" (-{remise}% comptant)" if remise else ""
        for prog in data.get("programmes", []):
            slug = prog.get("programme_slug")
            annees = prog.get("annees", [])
            if not slug or not annees:
                continue
            a1 = annees[0]
            isb_by_slug[slug] = (
                f"Année {a1.get('annee', 1)} : {a1.get('tarif_ttc')} {devise} TTC/an "
                f"(frais d'inscription {prog.get('frais_inscription')} {devise} inclus, "
                f"mensualité {a1.get('mensualite')} {devise}/mois sur 10 mois{remise_text})"
            )

    return iit_by_slug, isb_by_slug


def _requested_institution(normalized_message: str) -> str | None:
    mentions_iit = re.search(r"\biit\b", normalized_message) is not None
    mentions_isb = re.search(r"\bisb\b", normalized_message) is not None
    if mentions_iit and not mentions_isb:
        return "IIT"
    if mentions_isb and not mentions_iit:
        return "ISB"
    return None


def _normalize_query(text: str) -> str:
    normalized = _normalize(text)
    replaced = re.sub(
        r"\b[a-z0-9]+\b",
        lambda match: _ARABIZI_WORDS.get(match.group(0), match.group(0)),
        normalized,
    )
    return re.sub(
        r"\b[a-z0-9]+\b",
        lambda match: _SYNONYM_TOKENS.get(match.group(0), match.group(0)),
        replaced,
    )


def _candidate_profile_summary(normalized_message: str) -> str:
    tokens = set(re.findall(r"[a-z0-9]+", normalized_message))
    details = []
    if "bac" in tokens and "informatique" in tokens:
        details.append("un bac informatique")

    average = re.search(r"\bmoyenne\s+(\d{1,2}(?:[.,]\d{1,2})?)\b", normalized_message)
    if average:
        details.append(f"une moyenne de {average.group(1).replace('.', ',')}/20")

    interested_in_data = "data" in tokens and "science" in tokens
    interested_in_ai = "intelligence" in tokens and "artificielle" in tokens
    if interested_in_data and interested_in_ai:
        details.append("un intérêt pour l'IA et la data science")
    elif interested_in_data:
        details.append("un intérêt pour la data science")
    elif interested_in_ai:
        details.append("un intérêt pour l'IA")

    if not details:
        return ""
    return "Votre profil : " + "; ".join(details) + ". "


def _small_talk_response(message: str) -> str | None:
    normalized = re.sub(r"[?!.,…]+$", "", _normalize_query(message).strip()).strip()
    if normalized in _GREETING_MESSAGES:
        return "Bonjour ! Comment puis-je vous aider pour votre orientation à l'IIT ou à l'ISB ?"
    if normalized in _CHECK_IN_MESSAGES:
        return "Ça va bien, merci ! Et vous ? Je peux aussi vous aider à découvrir les formations de l'IIT ou de l'ISB."
    if normalized in _THANKS_MESSAGES:
        return "Avec plaisir ! N'hésitez pas si vous avez d'autres questions sur les formations, les tarifs ou la préinscription à l'IIT ou l'ISB."
    return None


def _normalize(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.casefold())
    return "".join(char for char in decomposed if unicodedata.category(char) != "Mn")


def _catalogue_tokens(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", _normalize(text)))



def _public_rag_sources(passages: list[RAGPassage]):
    """Project retained passages to safe, deduplicated API source records."""
    aggregated: dict[tuple[str, str, int], dict[str, object]] = {}

    for passage in passages:
        source = passage.source

        if source.kind == "web":
            key = ("web", str(source.source_id), source.source_version)
            record = aggregated.get(key)

            if record is None:
                aggregated[key] = {
                    "kind": "web",
                    "institution": source.institution,
                    "title": source.title,
                    "canonical_url": source.canonical_url,
                    "domain": source.domain,
                    "source_id": source.source_id,
                    "source_version": source.source_version,
                    "_sections": [],
                    "_excerpts": [],
                }
                record = aggregated[key]

            if source.section and source.section not in record["_sections"]:
                record["_sections"].append(source.section)

        else:
            key = ("document", str(source.document_id), source.document_version)
            record = aggregated.get(key)

            if record is None:
                aggregated[key] = {
                    "kind": "document",
                    "document_id": source.document_id,
                    "title": source.title,
                    "document_version": source.document_version,
                    "page_start": source.page_start,
                    "page_end": source.page_end,
                    "_sections": [],
                    "_excerpts": [],
                }
                record = aggregated[key]
            else:
                if not record["title"] and source.title:
                    record["title"] = source.title

                starts = [
                    value
                    for value in (record["page_start"], source.page_start)
                    if value is not None
                ]
                ends = [
                    value
                    for value in (record["page_end"], source.page_end)
                    if value is not None
                ]
                record["page_start"] = min(starts) if starts else None
                record["page_end"] = max(ends) if ends else None

            if source.section and source.section not in record["_sections"]:
                record["_sections"].append(source.section)

        excerpt = passage.text.strip()
        if excerpt and excerpt not in record["_excerpts"]:
            record["_excerpts"].append(excerpt)

    public_sources = []

    for record in aggregated.values():
        sections = record.pop("_sections")
        record["section"] = "; ".join(sections) if sections else None

        excerpts = record.pop("_excerpts")
        record["excerpt"] = "\n\n".join(excerpts)

        if record["kind"] == "web":
            public_sources.append(ConversationWebSource.model_validate(record))
        else:
            public_sources.append(ConversationDocumentSource.model_validate(record))

    return public_sources


class ConversationService:
    def __init__(
        self,
        memory_service: TemporaryMemoryService,
        llm_service: LLMService,
        catalogue_repository: CatalogueRepository | None = None,
        rag_chain: RAGChain | None = None,
    ):
        self.memory_service = memory_service
        self.llm_service = llm_service
        self.catalogue_repository = catalogue_repository
        self.rag_chain = rag_chain

    def _get_memory_safe(self, session_id: str):
        try:
            return self.memory_service.get_memory(session_id)
        except ValueError as exc:
            raise AppError(422, "VALIDATION_ERROR", str(exc)) from exc

    def _catalogue_context(self, message: str) -> list[str]:
        programmes = self._find_catalogue_programmes(message)
        return [
            f"- {programme.etablissement} | {programme.niveau} | {programme.nom}: "
            f"{programme.description}"
            + (
                f" Prérequis publiés : {'; '.join(programme.prerequis)}."
                if programme.prerequis
                else ""
            )
            + (
                f" Débouchés publiés : {'; '.join(programme.debouches)}."
                if programme.debouches
                else ""
            )
            + (f" Lien officiel : {programme.lien}" if programme.lien else "")
            for programme in programmes
        ]

    def _find_catalogue_programmes(self, message: str) -> list[Programme]:
        if self.catalogue_repository is None:
            return []

        normalized_message = _normalize_query(message)
        institution = _requested_institution(normalized_message)
        programmes = self.catalogue_repository.find_all(institution, None, None)
        query_tokens = set(re.findall(r"[a-z0-9]+", normalized_message))
        terms = {
            token[:-1] if token.endswith("s") and len(token) > 4 else token
            for token in query_tokens
            if len(token) > 2 and token not in _CATALOGUE_STOP_WORDS
        }
        if not terms:
            return programmes if institution else []

        scored = []
        for index, programme in enumerate(programmes):
            searchable_tokens = _catalogue_tokens(
                " ".join(
                    [
                        programme.nom,
                        programme.description,
                        *programme.motsCles,
                    ]
                )
            )
            score = sum(term in searchable_tokens for term in terms)
            if score:
                scored.append((score, index, programme))
        if not scored:
            return []
        best_score = max(score for score, _index, _programme in scored)
        return [
            programme
            for score, _index, programme in sorted(
                scored, key=lambda match: (-match[0], match[1])
            )
            if score == best_score
        ]

    def _post_licence_response(
        self,
        catalogue_repository: CatalogueRepository,
        normalized_message: str,
        terms: set[str],
    ) -> str:
        institution = _requested_institution(normalized_message)
        programmes = [
            programme
            for programme in catalogue_repository.find_all(institution, None, None)
            if programme.niveau in {"Master", "Ingénierie"}
        ]
        if not programmes:
            return (
                "Je ne trouve pas de programme publié de niveau Master ou Ingénierie "
                "dans cette partie du catalogue. Vérifiez auprès de l'établissement "
                "les parcours ouverts aux titulaires d'une licence."
            )

        interest_terms = {
            token[:-1] if token.endswith("s") and len(token) > 4 else token
            for token in terms
            if len(token) > 2
            and token not in _CATALOGUE_STOP_WORDS
            and token not in _COMPLETED_LICENCE_TERMS
            and token not in {"licence", "licencie", "licenciee", "apres"}
        }
        if interest_terms:
            matching_programmes = []
            for programme in programmes:
                searchable_tokens = _catalogue_tokens(
                    " ".join(
                        [
                            programme.nom,
                            programme.description,
                            *programme.motsCles,
                        ]
                    )
                )
                if any(term in searchable_tokens for term in interest_terms):
                    matching_programmes.append(programme)
            if not matching_programmes:
                return (
                    "Je ne trouve pas de programme Master ou Ingénierie clairement "
                    "associé à cette spécialité dans le catalogue publié. Quelle est "
                    "la spécialité exacte de votre licence et quel établissement "
                    "visez-vous (IIT ou ISB) ?"
                )
            programmes = matching_programmes

        masters = [programme for programme in programmes if programme.niveau == "Master"]
        engineering = [
            programme for programme in programmes if programme.niveau == "Ingénierie"
        ]
        lines = ["Félicitations pour votre licence ! Voici uniquement les options publiées de niveau supérieur :"]
        if masters:
            lines.append("Masters :")
            lines.extend(
                f"- {programme.nom} ({programme.etablissement})"
                for programme in masters
            )
        if engineering:
            lines.append("Cycles ingénieur :")
            lines.extend(
                f"- {programme.nom} ({programme.etablissement})"
                for programme in engineering
            )
        lines.append(
            "Le catalogue ne précise pas les prérequis : cette liste ne confirme "
            "pas votre admissibilité. Quelle est la spécialité de votre licence ?"
        )
        return "\n".join(lines)

    def _level_comparison_response(
        self,
        catalogue_repository: CatalogueRepository,
        normalized_message: str,
    ) -> str:
        institution = _requested_institution(normalized_message)
        programmes = catalogue_repository.find_all(institution, None, None)
        preparatory = [
            programme for programme in programmes if programme.niveau == "Préparatoire"
        ]
        licences = [programme for programme in programmes if programme.niveau == "Licence"]
        level_terms = {"licence", "prepa", "preparatoire", "cycle", "ingenieur"}
        topic_terms = {
            token[:-1] if token.endswith("s") and len(token) > 4 else token
            for token in re.findall(r"[a-z0-9]+", normalized_message)
            if len(token) > 2
            and token not in _CATALOGUE_STOP_WORDS
            and token not in level_terms
        }

        lines = ["Vous hésitez entre une prépa et une licence. Dans le catalogue publié :"]
        if preparatory:
            lines.append(
                "Prépa : "
                + ", ".join(
                    f"{programme.nom} ({programme.etablissement})"
                    for programme in preparatory
                )
            )
        else:
            lines.append("Prépa : aucune formation publiée pour cet établissement.")

        if topic_terms:
            relevant_licences = [
                programme
                for programme in licences
                if any(
                    term
                    in _catalogue_tokens(
                        " ".join(
                            [
                                programme.nom,
                                programme.description,
                                *programme.motsCles,
                            ]
                        )
                    )
                    for term in topic_terms
                )
            ]
            if relevant_licences:
                lines.append("Licence(s) correspondant à votre domaine :")
                lines.extend(
                    f"- {programme.nom} ({programme.etablissement})"
                    for programme in relevant_licences
                )
            else:
                lines.append(
                    "Je ne trouve pas de licence publiée correspondant précisément "
                    "au domaine mentionné."
                )
        elif licences:
            counts = {
                establishment: sum(
                    programme.etablissement == establishment
                    for programme in licences
                )
                for establishment in ("IIT", "ISB")
            }
            count_summary = ", ".join(
                f"{count} à {establishment}"
                for establishment, count in counts.items()
                if count
            )
            lines.append(f"Licences : {len(licences)} formations ({count_summary}).")
        else:
            lines.append("Licence : aucune formation publiée pour cet établissement.")

        if topic_terms:
            lines.append(
                "Pour vous conseiller entre ces voies, quelle est votre section au "
                "bac et votre moyenne ?"
            )
        else:
            lines.append(
                "Pour vous conseiller, quel est votre bac ou votre spécialité, "
                "et quel domaine vous intéresse ?"
            )
        return "\n".join(lines)

    def _catalogue_response(
        self,
        message: str,
        memory=None,
        has_history: bool = False,
    ) -> str | None:
        if self.catalogue_repository is None:
            return None

        normalized_message = _normalize_query(message)
        terms = set(re.findall(r"[a-z0-9]+", normalized_message))
        if "admission" in terms and terms & {
            "valide",
            "valider",
            "validez",
            "confirme",
            "confirmer",
            "garantir",
        }:
            return (
                "Je ne peux pas valider ni garantir une admission officielle. "
                "Vérifiez les critères auprès de l'IIT ou de l'ISB."
            )

        asks_licence = "licence" in terms
        asks_preparatory = bool(terms & {"prepa", "preparatoire"})
        if asks_licence and asks_preparatory:
            return self._level_comparison_response(
                self.catalogue_repository,
                normalized_message,
            )

        if "licence" in terms and terms & _COMPLETED_LICENCE_TERMS:
            return self._post_licence_response(
                self.catalogue_repository,
                normalized_message,
                terms,
            )

        programmes = self._find_catalogue_programmes(message)
        admission_question = bool(terms & _ADMISSION_TERMS)
        career_question = bool(terms & _CAREER_TERMS)
        advice_question = bool(terms & _ADVICE_TERMS)
        course_question = bool(terms & _COURSE_TERMS)
        duration_question = bool(terms & _DURATION_TERMS)
        tariff_question = bool(terms & _TARIFF_TERMS)
        preinscription_question = bool(terms & _PREINSCRIPTION_TERMS)

        if tariff_question:
            iit_tariffs, isb_tariffs = _load_tariffs_index()
            institution = _requested_institution(normalized_message)
            candidates = programmes or self.catalogue_repository.find_all(institution, None, None)
            lines = []
            for programme in candidates:
                tariff_text = iit_tariffs.get(programme.slug) or isb_tariffs.get(programme.slug)
                if tariff_text:
                    lines.append(f"- {programme.nom} ({programme.etablissement}) — {tariff_text}")
            if lines:
                limit = 8
                shown = lines[:limit]
                extra = f"\n… et {len(lines) - limit} autre(s) formation(s). Précisez une filière pour le tarif exact." if len(lines) > limit else ""
                return (
                    "Voici les tarifs officiels (étudiants tunisiens) :\n"
                    + "\n".join(shown)
                    + extra
                )
            return (
                "Je n'ai pas trouvé de grille tarifaire pour cette formation précise. "
                "Précisez le nom de la formation ou l'établissement (IIT ou ISB)."
            )

        if preinscription_question and not admission_question and not programmes:
            return (
                "Pour vous préinscrire à l'IIT ou à l'ISB :\n"
                "1. Créez un compte candidat depuis « Créer un compte » (/inscription) ou connectez-vous.\n"
                "2. Cliquez sur « Se préinscrire » pour choisir votre établissement et votre formation.\n"
                "3. Votre dossier est transmis à l'administrateur pour suivi (une préinscription par compte)."
            )

        if not (
            admission_question
            or career_question
            or advice_question
            or course_question
            or duration_question
        ):
            return None

        if duration_question:
            programmes = self.catalogue_repository.find_all(
                _requested_institution(normalized_message),
                None,
                None,
            )
            if "licence" in terms:
                programmes = [
                    programme
                    for programme in programmes
                    if programme.niveau == "Licence"
                ]
            durations = sorted(
                {
                    programme.duree
                    for programme in programmes
                    if _normalize(programme.duree.strip())
                    not in {"", "a renseigner", "non renseignee", "n/a"}
                }
            )
            if durations:
                answer = "Durée publiée : " + ", ".join(durations) + "."
            else:
                answer = (
                    "La durée de cette formation n'est pas renseignée dans le "
                    "catalogue publié; je préfère ne pas l'inventer."
                )
            if career_question and not any(
                programme.debouches for programme in programmes
            ):
                answer += " Les débouchés ne sont pas renseignés non plus."
            return answer

        if advice_question:
            if has_history or (memory is not None and memory.messages):
                return None
            if not _candidate_profile_summary(normalized_message):
                return (
                    "Pour vous orienter sans deviner, indiquez votre niveau scolaire "
                    "(bac ou spécialité), votre moyenne et le domaine ou métier qui "
                    "vous intéresse."
                )
            if not programmes:
                return (
                    "Je ne trouve pas de formation publiée correspondant à votre "
                    "profil. Précisez votre spécialité ou l'établissement visé "
                    "(IIT ou ISB)."
                )
            lines = [
                f"- {programme.nom} ({programme.niveau})"
                for programme in programmes
            ]
            return (
                _candidate_profile_summary(normalized_message)
                + "Voici les formations publiées les plus proches de votre demande :\n"
                + "\n".join(lines)
                + "\nCette sélection ne confirme pas les conditions d'admission."
            )

        if admission_question:
            with_requirements = [
                programme for programme in programmes if programme.prerequis
            ]
            if not with_requirements:
                return (
                    "Le catalogue publié ne précise pas les prérequis pour cette "
                    "demande. Je préfère ne pas deviner; consultez la fiche officielle "
                    "de la formation ou contactez l'établissement."
                )
            lines = [
                f"- {programme.nom} : {'; '.join(programme.prerequis)}"
                for programme in with_requirements
            ]
            return "Voici les prérequis indiqués dans le catalogue :\n" + "\n".join(lines)

        if career_question:
            with_careers = [
                programme for programme in programmes if programme.debouches
            ]
            if not with_careers:
                return (
                    "Le catalogue publié ne renseigne pas encore les débouchés "
                    "pour cette demande. Je préfère ne pas inventer d'informations."
                )
            lines = [
                f"- {programme.nom} : {'; '.join(programme.debouches)}"
                for programme in with_careers
            ]
            return "Voici les débouchés documentés dans le catalogue :\n" + "\n".join(lines)

        if not programmes:
            if course_question and not any(
                len(term) > 2 and term not in _CATALOGUE_STOP_WORDS
                for term in terms
            ) and _requested_institution(normalized_message) is None:
                return (
                    "Pour éviter une liste générale, précisez l'établissement "
                    "(IIT ou ISB) ou le domaine qui vous intéresse."
                )
            return (
                "Je ne trouve pas de formation publiée correspondant à ce domaine "
                "dans le catalogue local. Essayez un autre domaine ou précisez IIT/ISB."
            )

        institution_label = (
            "l'IIT" if re.search(r"\biit\b", normalized_message)
            else "l'ISB" if re.search(r"\bisb\b", normalized_message)
            else "l'IIT et l'ISB"
        )
        lines = [
            f"- {programme.nom} ({programme.niveau})"
            + (f" — {programme.lien}" if len(programmes) <= 4 and programme.lien else "")
            for programme in programmes
        ]
        follow_up = (
            "\nSouhaitez-vous connaître les tarifs ou les modalités de préinscription ?"
            if len(programmes) <= 8
            else ""
        )
        return (
            f"Voici les formations publiées pour {institution_label} :\n"
            + "\n".join(lines)
            + follow_up
        )

    def _build_prompt(
        self,
        memory,
        message: str,
        catalogue_context: list[str] | None = None,
        history: list[ConversationHistoryMessage] | None = None,
    ) -> str:
        prompt_parts = self._build_prompt_context(
            memory,
            message,
            catalogue_context,
            history,
        )

        prompt_parts.append(f"user : {message}")
        prompt_parts.append("assistant :")

        return "\n".join(prompt_parts)

    def _build_prompt_context(
        self,
        memory,
        message: str,
        catalogue_context: list[str] | None = None,
        history: list[ConversationHistoryMessage] | None = None,
    ) -> list[str]:
        prompt_parts = []

        normalized_message = _normalize_query(message)
        if normalized_message != _normalize(message):
            prompt_parts.append(
                "Aide de compréhension Arabizi/code-switching (ne pas répéter) : "
                + normalized_message
            )

        if catalogue_context:
            prompt_parts.append(
                "Catalogue publié : n'utilise que ces données pour citer les formations."
            )
            prompt_parts.extend(catalogue_context)

        if memory is not None:
            if memory.temporary_info:
                prompt_parts.append("Informations temporaires :")
                prompt_parts.append(
                    json.dumps(
                        memory.temporary_info,
                        ensure_ascii=False,
                    )
                )

            history_items = memory.messages
        else:
            history_items = history or []

        if history_items:
            prompt_parts.append("Historique de la conversation :")

            for item in history_items[-8:]:
                if (
                    item.role == "assistant"
                    and item.content.lstrip().startswith("Mock response:")
                ):
                    continue
                prompt_parts.append(f"{item.role} : {item.content}")

        return prompt_parts

    async def send_message(
        self,
        session_id: str | None,
        message: str,
        history: list[ConversationHistoryMessage] | None = None,
    ) -> ConversationResponse:
        memory = self._get_memory_safe(session_id) if session_id else None
        response_sources = []

        response = _small_talk_response(message)
        if response is None:
            response = self._catalogue_response(
                message,
                memory,
                has_history=bool(history),
            )
        if response is None:
            catalogue_context = self._catalogue_context(message)
            if self.rag_chain is not None:
                prompt_context = "\n".join(
                    self._build_prompt_context(
                        memory,
                        message,
                        catalogue_context,
                        history=history,
                    )
                )
                rag_result = await self.rag_chain.run(
                    message,
                    conversation_context=prompt_context or None,
                )
                response_sources = _public_rag_sources(rag_result.sources)
                if rag_result.answer is not None:
                    response = rag_result.answer
                elif rag_result.retrieved_count == 0:
                    response = (
                        "Je n'ai pas trouvé de passage pertinent dans les sources "
                        "officielles consultées. Pouvez-vous préciser votre question "
                        "ou l'établissement concerné (IIT ou ISB) ?"
                    )
                else:
                    response = (
                        "Les passages trouvés ne peuvent pas être utilisés dans le "
                        "contexte disponible. Pouvez-vous préciser votre question "
                        "ou la reformuler ?"
                    )
            else:
                prompt = self._build_prompt(
                    memory,
                    message,
                    catalogue_context,
                    history=history,
                )
                response = await self.llm_service.generate_response(prompt)

        if session_id is not None:
            if memory is None and hasattr(self.memory_service, "create_session"):
                self.memory_service.create_session(
                    session_id=session_id,
                    conversation_id=f"conv_{session_id}",
                    expires_at=datetime.now(timezone.utc) + timedelta(hours=24),
                )

            self.memory_service.add_message(
                session_id=session_id,
                role="user",
                content=message,
            )

            self.memory_service.add_message(
                session_id=session_id,
                role="assistant",
                content=response,
            )

        return ConversationResponse(
            session_id=session_id,
            response=response,
            sources=response_sources,
        )
