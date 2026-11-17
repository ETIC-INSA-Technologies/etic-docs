/** Dérivations d'affichage d'une étude, communes à plusieurs écrans. */

/** Les onglets de la fiche d'une étude, chacun à son adresse (R4). */
const ONGLETS_ETUDE = ["apercu", "documents", "phasage", "json"] as const;
export type OngletEtude = (typeof ONGLETS_ETUDE)[number];

export function estOngletEtude(valeur: string): valeur is OngletEtude {
  return (ONGLETS_ETUDE as readonly string[]).includes(valeur);
}

/** Une `destination` du serveur (le bouton qui mène où corriger, dans la carte) ramenée à
 *  l'onglet de la fiche de même nom (« documents », « phasage ») ; `null` sans destination ou
 *  quand la fiche n'a pas cet onglet. */
export function ongletDeDestination(
  destination: { libelle: string; onglet: string } | null | undefined,
): { libelle: string; onglet: OngletEtude } | null {
  const onglet = destination?.onglet;
  return destination && onglet && estOngletEtude(onglet) && onglet !== "apercu"
    ? { libelle: destination.libelle, onglet }
    : null;
}

/** Adresse d'un onglet de la fiche : `/etudes/:id` pour l'aperçu, cible du lien de la carte
 *  HubSpot (HUB-05) ; `/etudes/:id/documents`, `/phasage`, `/json` pour les autres. */
export function adresseOnglet(etudeId: string | number, onglet: OngletEtude): string {
  return onglet === "apercu" ? `/etudes/${etudeId}` : `/etudes/${etudeId}/${onglet}`;
}

/** Adresse de la fiche d'une étude (son aperçu). */
export function adresseEtude(etudeId: string | number): string {
  return adresseOnglet(etudeId, "apercu");
}

/** Vrai pour une adresse de la fiche de l'étude (un de ses onglets) : y passer ne quitte pas
 *  la fiche, dont les onglets restent montés. */
export function dansLaFicheEtude(pathname: string, etudeId: string | number): boolean {
  const [racine, id, onglet, ...reste] = pathname.split("/").filter(Boolean);
  return (
    racine === "etudes" &&
    id === String(etudeId) &&
    reste.length === 0 &&
    (onglet === undefined || (onglet !== "apercu" && estOngletEtude(onglet)))
  );
}

/** Paramètre d'URL de l'onglet Documents qui désigne un document (ouvert sur son détail). */
export const PARAM_DOCUMENT = "document";

/** Paramètres d'URL de la génération : le type choisi, et pour un avenant son document
 *  d'origine. */
export const PARAM_TYPE = "type";
export const PARAM_AVENANT_DE = "avenant-de";

/** Adresse de la génération d'un document de l'étude ; avec `avenant`, celle de l'avenant
 *  `type` du document `de` (« Faire un avenant »), vérifié dès l'ouverture. */
export function adresseNouveauDocument(
  etudeId: string | number,
  avenant?: { de: number; type: number },
): string {
  const base = `/etudes/${etudeId}/documents/nouveau`;
  if (!avenant) return base;
  const parametres = new URLSearchParams({
    [PARAM_AVENANT_DE]: String(avenant.de),
    [PARAM_TYPE]: String(avenant.type),
  });
  return `${base}?${parametres}`;
}

/** Marque une navigation qui suit la suppression de l'étude : rien à retenir, la fiche n'existe
 *  plus (la garde de saisie du JSON la laisse passer). */
export const ETAT_ETUDE_SUPPRIMEE = { etudeSupprimee: true } as const;

/** Adresse d'un document dans l'onglet Documents de son étude : le retour de la génération. */
export function adresseDocument(etudeId: string | number, documentId: number): string {
  return `${adresseOnglet(etudeId, "documents")}?${PARAM_DOCUMENT}=${documentId}`;
}

/**
 * Identifiant de la convention cadre d'un bon de commande : ses quatre premiers
 * chiffres (`41171` → `4117`, cahier §5.1.1).
 */
export function numeroConventionCadre(numeroBc: string): string {
  return numeroBc.slice(0, 4);
}

/** Identifiant de l'étude suivi de son titre quand elle en a un (`3732 - Audit`). */
export function nomEtude(etude: { numero: string; titre?: string | null }): string {
  return etude.titre ? `${etude.numero} - ${etude.titre}` : etude.numero;
}

/**
 * Étude désignée par son identifiant quand la ligne le porte (`etude_numero`, dénormalisé
 * par le serveur), sinon par sa clé technique — jamais une case vide.
 */
export function libelleEtude(numero: string | null | undefined, id: number): string {
  return numero ?? `#${id}`;
}
