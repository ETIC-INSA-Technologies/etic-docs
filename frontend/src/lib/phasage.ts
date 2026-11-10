/**
 * Ce qu'une analyse de phasage dit, présenté pour être lu.
 *
 * Le serveur rédige tout ce qui est rédigeable : libellé d'état, libellé
 * d'écart et ses deux valeurs, message d'erreur, élément et raison d'un manque.
 * Ce module ne retraduit rien de tout cela : il classe les manques, choisit
 * la couleur d'un état et contrôle un fichier avant l'envoi.
 *
 * Aucune table de libellés d'état n'est recopiée ici : `etat` ne voyage jamais
 * sans `etat_libelle`.
 */
import { TAILLE_MAX_PHASAGE_LIBELLE, TAILLE_MAX_PHASAGE_OCTETS } from "../api/phasage";
import type { StatusTon } from "@etic-insa/ui";
import type { EtatAnalyse, ManquePhasage, NatureSource } from "../types/api";

/* -- Manques ------------------------------------------------------------ */

/** Manques classés par le serveur : les bloquants retiennent l'analyse et empêchent
 *  l'application, les facultatifs laissent le champ vide. L'ordre servi est conservé. */
export function separerManques(manques: readonly ManquePhasage[]): {
  bloquants: ManquePhasage[];
  facultatifs: ManquePhasage[];
} {
  return {
    bloquants: manques.filter((manque) => manque.bloquant),
    facultatifs: manques.filter((manque) => !manque.bloquant),
  };
}

/** Le compte d'un « À compléter » : « 2 pour appliquer · 3 facultatifs ». */
export function compteManques(bloquants: number, facultatifs: number): string {
  const morceaux: string[] = [];
  if (bloquants > 0) morceaux.push(`${bloquants} pour appliquer`);
  if (facultatifs > 0) {
    morceaux.push(`${facultatifs} ${facultatifs === 1 ? "facultatif" : "facultatifs"}`);
  }
  return morceaux.join(" · ");
}

/* -- Natures d'une source -------------------------------------------------- */

/** Natures d'un fichier déposé, dans l'ordre où l'écran les propose. Les libellés sont ceux
 *  des documents ; la valeur est celle que le serveur attend. Seules celles que le serveur
 *  dit admises par l'étude sont proposées (`natures` de l'état servi) : pas de BC sous une
 *  étude CE, la CC seule sous une étude CC. */
export const NATURES_DEPOT: readonly { valeur: NatureSource; libelle: string }[] = [
  { valeur: "phasage", libelle: "Phasage technique" },
  { valeur: "PC", libelle: "Proposition commerciale" },
  { valeur: "CE", libelle: "Convention d'étude" },
  { valeur: "CC", libelle: "Convention cadre" },
  { valeur: "BC", libelle: "Bon de commande" },
];

/* -- Présentation de l'état ------------------------------------------------ */

/**
 * Couleur du badge d'un état — affaire de RENDU, donc locale (même parti pris
 * que les tons de `components/documents/presentation.ts`). Le texte affiché, lui,
 * reste `etat_libelle`. La table est exhaustive : un état ajouté côté serveur ne
 * compile plus tant qu'il n'a pas de couleur.
 */
const TONS_ETAT: Record<EtatAnalyse, StatusTon> = {
  en_cours: "info",
  incomplete: "warning",
  en_attente: "warning",
  prete: "info",
  appliquee: "success",
  abandonnee: "neutral",
  echouee: "destructive",
};

export function tonEtatAnalyse(etat: EtatAnalyse): StatusTon {
  return TONS_ETAT[etat];
}

/** États où l'analyse attend une décision de l'utilisateur (compléter, lever l'attente,
 *  confirmer) : ce que la fiche signale dans « À traiter ». */
export function analyseAttendUneDecision(etat: EtatAnalyse): boolean {
  return etat === "incomplete" || etat === "en_attente" || etat === "prete";
}

/** États où l'utilisateur a la main, et où les trois issues de l'attente ont un sens. */
export function analyseEnAttenteDUneIssue(etat: EtatAnalyse): boolean {
  return etat === "incomplete" || etat === "en_attente";
}

/** États qui laissent l'étude sans analyse ouverte : un nouveau dépôt y repart de zéro. */
export function analyseFermee(etat: EtatAnalyse): boolean {
  return etat === "appliquee" || etat === "abandonnee" || etat === "echouee";
}

/* -- Parcours d'une analyse ------------------------------------------------ */

/**
 * Ce qui distingue à l'écran l'analyse d'une convention cadre (§5.6) — sa synthèse et son type
 * de client, ni phase ni montant — de celle d'un phasage ou d'un document commercial : choisi
 * une fois en haut de l'écran (`parcoursAnalyse`), puis passé tel quel.
 */
export interface ParcoursAnalyse {
  /** Le parcours réduit d'une CC : son aperçu et sa correction ont leur propre forme. */
  conventionCadre: boolean;
  titre: string;
  /** Exemple du contexte facultatif d'un dépôt (PHA-01) : ce que le document ne dit pas, ou
   *  dit mal, et que l'analyse doit savoir dès son premier passage. */
  exempleContexte: string;
  /** Ce qu'une analyse prête dit d'elle, avant l'invitation à vérifier l'aperçu. */
  concordance: string;
  corriger: string;
  /** « Préciser à Claude » : ce qu'il faut changer, et un exemple. */
  aPreciser: string;
  exemplePrecision: string;
  confirmation: string;
}

const PARCOURS_PHASAGE: ParcoursAnalyse = {
  conventionCadre: false,
  titre: "Analyse",
  exempleContexte:
    "La phase 3 est offerte au client ; les semaines sont comptées depuis la signature.",
  concordance: "Le résultat est complet et concorde avec la transaction. ",
  corriger: "Corriger les phases, les livrables et les éléments client",
  aPreciser: "une phase à scinder ou à fusionner, un livrable oublié, un élément mal compris",
  exemplePrecision:
    "Scinde la phase 2 en deux : développement (semaines 5 à 8) puis recette (semaines 9 à 11).",
  confirmation:
    "Confirmer remplace intégralement, dans le JSON d'étude, la synthèse, les phases et leurs intervenants, les livrables et les éléments à fournir par le client par ce qui est affiché ci-dessus. Le reste du JSON — identité de l'étude, dates, personnes — n'est pas touché, et les documents déjà générés ne sont pas modifiés. Les montants sont ensuite écrits dans la transaction HubSpot : le montant total sans frais et les JEH des phases facturées, les frais selon leur règle, et le montant total.",
};

const PARCOURS_CONVENTION_CADRE: ParcoursAnalyse = {
  conventionCadre: true,
  titre: "Analyse de la convention cadre",
  exempleContexte: "Le client est une association : à traiter comme une entreprise.",
  concordance: "",
  corriger: "Corriger la synthèse et le type de client",
  aPreciser: "un objectif oublié ou mal compris, une description à reformuler",
  exemplePrecision:
    "Les objectifs sont ceux de l'article 1 : reprends-les un par un, sans les résumer.",
  confirmation:
    "Confirmer remplace, dans le JSON d'étude, la synthèse et le type de client par ce qui est affiché ci-dessus. Le reste du JSON n'est pas touché, et les documents déjà générés ne sont pas modifiés. Les dates annoncées sont ensuite écrites dans la transaction HubSpot.",
};

/** Le parcours d'une étude, d'après ce que le serveur sert : une étude qui n'attend pas de
 *  phasage est une convention cadre, dont l'analyse ne lit qu'elle (§5.6). */
export function parcoursAnalyse(phasageAttendu: boolean): ParcoursAnalyse {
  return phasageAttendu ? PARCOURS_PHASAGE : PARCOURS_CONVENTION_CADRE;
}

/* -- Contrôle d'un fichier avant l'envoi ---------------------------------- */

/**
 * Ce qui, dans un fichier, sera refusé de toute façon — ou `null` s'il peut partir.
 *
 * Ces contrôles ne doublent pas le serveur par méfiance : ils lui évitent un
 * aller-retour, et surtout ils évitent de CONSOMMER un lien de dépôt à usage
 * unique (AUTH-09) pour un fichier que le serveur rejettera sans même l'ouvrir.
 * Ce sont exactement ses trois refus de forme : extension, taille, et contenu
 * qui n'est pas un PDF malgré l'extension.
 */
export async function refusPhasageLocal(fichier: File): Promise<string | null> {
  if (!fichier.name.toLowerCase().endsWith(".pdf")) {
    return "Seul un fichier PDF est accepté. Choisissez le PDF du document.";
  }
  if (fichier.size > TAILLE_MAX_PHASAGE_OCTETS) {
    return `Le fichier dépasse ${TAILLE_MAX_PHASAGE_LIBELLE}. Allégez le document (images, annexes) puis réessayez.`;
  }
  try {
    const entete = await fichier.slice(0, 5).text();
    if (!entete.startsWith("%PDF-")) {
      return "Le contenu du fichier n'est pas un PDF, malgré son extension. Réexportez le document en PDF.";
    }
  } catch {
    // Fichier devenu illisible depuis son choix (déplacé, partage réseau coupé) : le dépôt
    // part quand même, et le serveur fera le contrôle — plutôt qu'un clic sans effet.
  }
  return null;
}
