/**
 * Libellés d'affichage des listes contrôlées.
 *
 * La base stocke les valeurs en ASCII SANS ACCENT (`envoye`, `signe`) ;
 * l'affichage accentué relève de l'application (DATABASE.md §2). Ce module est
 * le seul endroit où la traduction a lieu — une valeur ajoutée au `CHECK`
 * côté base se déclare ici, et nulle part ailleurs.
 */
import type { TonBadge } from "../components/Badge";
import type {
  FamilleDocument,
  RoleDestinataire,
  StatutDocument,
  SyncSource,
} from "../types/api";

export const STATUTS_DOCUMENT: StatutDocument[] = ["brouillon", "envoye", "signe"];

const LIBELLES_STATUT: Record<StatutDocument, string> = {
  brouillon: "Brouillon",
  envoye: "Envoyé",
  signe: "Signé",
};

const TONS_STATUT: Record<StatutDocument, TonBadge> = {
  brouillon: "neutre",
  envoye: "info",
  signe: "ok",
};

export function libelleStatut(statut: string): string {
  return LIBELLES_STATUT[statut as StatutDocument] ?? statut;
}

export function tonStatut(statut: string): TonBadge {
  return TONS_STATUT[statut as StatutDocument] ?? "neutre";
}

export const FAMILLES_DOCUMENT: FamilleDocument[] = ["contractuel", "tresorerie", "autre"];

const LIBELLES_FAMILLE: Record<FamilleDocument, string> = {
  contractuel: "Contractuel",
  tresorerie: "Trésorerie",
  autre: "Autre",
};

export function libelleFamille(famille: string): string {
  return LIBELLES_FAMILLE[famille as FamilleDocument] ?? famille;
}

/**
 * Rôles MÉTIER (§5.2 du cahier). ⚠️ Ne jamais afficher ni manipuler ici les
 * noms internes HubSpot : « Client » a pour nom interne `signataire` et
 * « Signataire » a pour nom interne `signataire_decideur` — une confusion
 * enverrait des documents contractuels au mauvais contact. La résolution vers
 * les noms internes est le monopole du backend (MET-03).
 */
const LIBELLES_ROLE: Record<RoleDestinataire, string> = {
  client: "Client.e",
  intervenant: "Intervenant.e",
  signataire: "Signataire des documents légaux",
  payeur: "Payeur",
};

export function libelleRole(role: string): string {
  return LIBELLES_ROLE[role as RoleDestinataire] ?? role;
}

const LIBELLES_SOURCE: Record<SyncSource, string> = {
  hubspot: "HubSpot",
  admin: "Saisie admin",
};

export function libelleSource(source: string): string {
  return LIBELLES_SOURCE[source as SyncSource] ?? source;
}

/** Vocabulaire d'action du journal d'audit (DATABASE.md §4.7). */
const LIBELLES_ACTION: Record<string, string> = {
  "document.import": "Import de document",
  "document.statut": "Changement de statut",
  "json.edition": "Édition du JSON d'étude",
  "json.resynchronisation": "Resynchronisation du JSON",
  "type.modification": "Modification du référentiel",
  "compte.liage": "Liage de compte",
};

export function libelleAction(action: string): string {
  return LIBELLES_ACTION[action] ?? action;
}
