/**
 * Ce qu'une analyse de phasage dit, traduit pour être lu.
 *
 * Le serveur rédige tout ce qui est rédigeable : libellé d'état, libellé
 * d'écart, message d'erreur, raison d'un manque. Ce module ne retraduit rien de
 * tout cela — il traite les deux seules choses qui arrivent BRUTES :
 *
 *   • le `champ` d'un manque, chemin pointé dans le résultat d'extraction
 *     (`phases[1].intervenants[2].nb_jeh`), qui n'a de sens que pour un
 *     développeur ;
 *   • les `valeurs` d'un écart, deux valeurs nues à montrer côte à côte, dont
 *     l'unité dépend de ce qui est comparé (des JEH, des euros, des noms).
 *
 * Aucune table de couleurs ni de libellés d'état n'est recopiée ici : `etat` ne
 * voyage jamais sans `etat_libelle`, et le jour où le serveur en ajoute un, cet
 * écran l'affiche sans rien changer.
 */
import { TAILLE_MAX_PHASAGE_OCTETS } from "../api/phasage";
import type { TonBadge } from "../components/Badge";
import type { EcartPhasage, ManquePhasage } from "../types/api";
import { formaterEuros, formaterNombre } from "./format";

/* -- Chemins des manques -------------------------------------------------- */

/**
 * Feuilles du résultat d'extraction, nommées comme le document les nomme.
 *
 * Tous les libellés sont écrits en forme de CONTINUATION (minuscule initiale,
 * acronymes préservés) : un chemin se lit comme une phrase, dont seule la tête
 * est capitalisée. Les mettre en capitale ici, puis les abaisser au besoin,
 * transformerait « nombre de JEH » en « nombre de jeh ».
 */
const LIBELLES_CHAMP: Record<string, string> = {
  description: "description",
  objectifs: "objectifs de l'étude",
  limites: "limites de l'étude",
  titre: "titre",
  nb_jeh: "nombre de JEH",
  prix_jeh: "prix du JEH",
  date_debut: "date de début",
  date_fin: "date de fin",
  intervenants: "répartition entre les intervenants",
  nom: "nom",
  prenom: "prénom",
  fonctionnalites: "fonctionnalités",
  utilisation: "utilisation prévue",
  ressources: "ressources nécessaires",
  format: "format de livraison",
  synthese: "synthèse",
  phases: "phases",
  livrables: "livrables",
  elements_client: "éléments à fournir par le client",
};

/** Listes du résultat, au singulier et numérotées À PARTIR DE 1 : le chemin
 *  compte depuis zéro, l'utilisateur compte depuis un. */
const LIBELLES_LISTE: Record<string, string> = {
  phases: "phase",
  intervenants: "intervenant",
  livrables: "livrable",
  elements_client: "élément client",
};

/** Un segment de chemin : `phases` ou `phases[2]`. */
const SEGMENT = /^([A-Za-z_][A-Za-z0-9_]*)(?:\[(\d+)\])?$/;

/**
 * Chemin d'un manque en langage métier : `phases[1].intervenants[2].nb_jeh`
 * devient « Phase 2 · intervenant 3 · nombre de JEH ».
 *
 * Tout segment inconnu est rendu TEL QUEL plutôt que tu : un champ ajouté au
 * schéma d'extraction doit apparaître imparfaitement, jamais disparaître de la
 * liste des manques.
 */
export function libelleChamp(chemin: string): string {
  const segments = chemin.split(".").filter((segment) => segment !== "");
  if (segments.length === 0) return chemin;

  const morceaux = segments.map((segment) => {
    const analyse = SEGMENT.exec(segment);
    if (!analyse) return segment;
    const [, nom = segment, index] = analyse;
    return index === undefined
      ? (LIBELLES_CHAMP[nom] ?? nom)
      : `${LIBELLES_LISTE[nom] ?? nom} ${Number(index) + 1}`;
  });

  // Seule la tête est capitalisée : « Phase 1 · intervenant 2 · nombre de JEH ».
  const [premier = "", ...suite] = morceaux;
  return [premier.charAt(0).toLocaleUpperCase("fr-FR") + premier.slice(1), ...suite].join(" · ");
}

/** Manques regroupés par ce qu'ils concernent (une phase, un livrable, la
 *  synthèse), dans l'ordre où le serveur les donne : une phase dont trois champs
 *  manquent se lit en un bloc, pas en trois lignes éparses. */
export interface GroupeManques {
  /** Libellé du groupe : « Phase 2 », « Synthèse », « Livrable 1 ». */
  titre: string;
  manques: { chemin: string; libelle: string; raison: string }[];
}

export function grouperManques(manques: ManquePhasage[]): GroupeManques[] {
  const groupes = new Map<string, GroupeManques>();
  for (const manque of manques) {
    const complet = libelleChamp(manque.champ);
    // Le groupe est la tête du chemin métier ; le reste nomme le champ.
    const morceaux = complet.split(" · ");
    const titre = morceaux.length > 1 ? (morceaux[0] ?? complet) : complet;
    const libelle = morceaux.length > 1 ? morceaux.slice(1).join(" · ") : complet;
    const groupe = groupes.get(titre) ?? { titre, manques: [] };
    groupe.manques.push({ chemin: manque.champ, libelle, raison: manque.raison });
    groupes.set(titre, groupe);
  }
  return [...groupes.values()];
}

/* -- Valeurs d'un écart --------------------------------------------------- */

/** Écarts dont les valeurs sont des MONTANTS : le reste se compte en JEH ou en noms. */
const ECARTS_EN_EUROS = new Set(["prix_total"]);

/**
 * Une valeur d'écart, prête à s'afficher.
 *
 * `null` côté HubSpot n'est pas « zéro » : c'est l'absence de contrepartie —
 * aucun contact de la transaction ne porte ce nom. Le dire est le cœur de
 * l'écart, l'afficher comme un « — » muet le viderait de son sens.
 */
export function formaterValeurEcart(ecart: string, valeur: unknown): string {
  if (Array.isArray(valeur)) {
    return valeur.length === 0 ? "—" : valeur.map(String).join(", ");
  }
  if (typeof valeur === "number") {
    return ECARTS_EN_EUROS.has(ecart) ? formaterEuros(valeur) : formaterNombre(valeur);
  }
  if (typeof valeur === "string" && valeur.trim() !== "") return valeur;
  return "—";
}

/** Ce que la colonne HubSpot dit quand la transaction n'a pas de contrepartie. */
export const SANS_CONTREPARTIE_HUBSPOT =
  "Aucun contact « Intervenant.e » de la transaction ne correspond.";

/** Vrai quand l'écart oppose des noms à un CRM qui n'en porte aucun équivalent :
 *  la colonne HubSpot est alors vide par nature, pas par oubli. */
export function ecartSansContrepartie(ecart: EcartPhasage): boolean {
  return ecart.valeurs?.["hubspot"] == null;
}

/* -- Présentation de l'état ------------------------------------------------ */

/**
 * Couleur du badge d'un état — affaire de RENDU, donc locale (même parti pris
 * que `tonStatut`). Le texte affiché, lui, reste `etat_libelle` : un état
 * inconnu de cette table s'affiche en neutre plutôt que de ne pas s'afficher.
 */
const TONS_ETAT: Record<string, TonBadge> = {
  en_cours: "info",
  incomplete: "warn",
  en_attente: "warn",
  prete: "accent",
  appliquee: "ok",
  abandonnee: "neutre",
  echouee: "warn",
};

export function tonEtatAnalyse(etat: string): TonBadge {
  return TONS_ETAT[etat] ?? "neutre";
}

/** États où l'utilisateur a la main, et où les trois issues de l'attente ont un sens. */
export function analyseEnAttenteDUneIssue(etat: string): boolean {
  return etat === "incomplete" || etat === "en_attente";
}

/** États qui laissent l'étude sans analyse ouverte : un nouveau dépôt y repart de zéro. */
export function analyseFermee(etat: string): boolean {
  return etat === "appliquee" || etat === "abandonnee" || etat === "echouee";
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
    return "Seul un fichier PDF est accepté. Choisissez le PDF du phasage technique.";
  }
  if (fichier.size > TAILLE_MAX_PHASAGE_OCTETS) {
    return "Le fichier dépasse 20 Mo. Allégez le document (images, annexes) puis réessayez.";
  }
  try {
    const entete = await fichier.slice(0, 5).text();
    if (!entete.startsWith("%PDF-")) {
      return "Le contenu du fichier n'est pas un PDF, malgré son extension. Réexportez le document en PDF.";
    }
  } catch {
    // Lecture impossible dans ce navigateur : le serveur fera le contrôle.
    return null;
  }
  return null;
}
