/** Explorateur de documents (ADM-01), import (ADM-02), statut (DATA-03), suppression (DATA-04)
 *  et signature électronique (SIG-04, SIG-08). */
import type {
  ActionSignature,
  ApercuSignature,
  Document,
  DocumentLivrableEcriture,
  DocumentNomEcriture,
  DocumentStatutEcriture,
  Paginated,
  ParamsDocuments,
  StatutDocument,
} from "../types/api";
import { chaineRequete } from "@etic-insa/auth";
import { api, DELAI_LONG } from "./client";

/**
 * Filtres COMBINABLES de l'explorateur (ADM-01, `ParamsDocuments`), DÉRIVÉS du contrat.
 *
 * Le backend expose DEUX filtres d'étude, volontairement distincts :
 * `etude` est l'**identifiant technique** (entier ≥ 1), `etude_numero` le
 * **identifiant d'étude** (MET-13, cahier §5.1.1). L'interface expose le second — c'est celui
 * que les membres connaissent — et garde le premier pour les liens profonds.
 * `type` est un CODE de type (`CE`, `FA`…), pas un identifiant.
 */
export function listerDocuments(filtres: ParamsDocuments, signal?: AbortSignal) {
  return api.get<Paginated<Document>>(`/api/v1/documents${chaineRequete(filtres)}`, { signal });
}

/** DATA-03 — transitions contrôlées par la machine à états du backend :
 *  une transition invalide revient en 409 `invalid_status_transition`. */
export function changerStatutDocument(id: number, statut: StatutDocument) {
  const corps: DocumentStatutEcriture = { statut };
  return api.patch<Document>(`/api/v1/documents/${id}/statut`, corps);
}

/** DATA-04 — supprime un document non signé ; son fichier et son PDF partent à la corbeille du
 *  Drive. Un document signé ou en cours de signature revient en `409`. Un avenant ou un RM
 *  envoyé répond d'abord `422` sur `confirmation` (§15.38) : la même demande, rejouée avec
 *  `confirmation`, le supprime. */
export function supprimerDocument(id: number, confirmation = false) {
  const params = { confirmation: confirmation || undefined };
  return api.delete<null>(`/api/v1/documents/${id}${chaineRequete(params)}`);
}

/** MET-20 — rattache un document de livrable à un autre livrable de son étude ; un livrable
 *  absent du JSON, ou un document d'une autre cible, revient en `422` sur `livrable_id`. */
/** Renomme le document et son fichier sur le Drive (son PDF exporté avec lui). */
export function renommerDocument(id: number, nom: string) {
  const corps: DocumentNomEcriture = { nom };
  return api.patch<Document>(`/api/v1/documents/${id}/nom`, corps);
}

export function rattacherLivrable(id: number, livrableId: string) {
  const corps: DocumentLivrableEcriture = { livrable_id: livrableId };
  return api.patch<Document>(`/api/v1/documents/${id}/livrable`, corps);
}

/** SIG-02, SIG-04 — signataires que l'envoi retiendrait, ou ce qui manque pour chacun. Rien
 *  n'est écrit ; nom et e-mail ne sont servis que pour cette confirmation (MET-18). */
export function apercevoirSignature(id: number, signal?: AbortSignal) {
  return api.get<ApercuSignature>(`/api/v1/documents/${id}/signature/apercu`, { signal });
}

const CHEMINS_SIGNATURE: Record<ActionSignature, string> = {
  envoyer: "signature",
  annuler: "signature/annulation",
  relancer: "signature/relance",
};

/**
 * SIG-04, SIG-08 — envoie le document en signature, annule l'envoi en cours ou relance ses
 * signataires ; rend le document à jour, suivi compris. Les refus reviennent en `409` avec
 * `details.raison` et un message rédigé pour l'utilisateur.
 */
export function agirSignature(id: number, action: ActionSignature) {
  // L'envoi exporte le PDF : le délai long. Annuler et relancer ne parlent qu'à LiveConsent.
  return api.post<Document>(
    `/api/v1/documents/${id}/${CHEMINS_SIGNATURE[action]}`,
    undefined,
    action === "envoyer" ? DELAI_LONG : undefined,
  );
}

/**
 * ADM-02 — import multipart (`fichier`, `etude_id`, `type_document_id`, `statut`).
 *
 * Le `statut` est **obligatoire et sans défaut** au contrat (décision §15.3) : un envoi qui
 * ne le porte pas revient en `422`, avant tout dépôt sur le Drive. Le formulaire le refuse
 * donc lui aussi, plutôt que de laisser partir un import voué à l'échec.
 */
export function importerDocument(formulaire: FormData) {
  return api.post<Document>("/api/v1/documents", formulaire);
}
