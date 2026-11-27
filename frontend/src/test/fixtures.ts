/**
 * Données de test communes, sans DOM : les tests de logique (`*.test.ts`, sous Node) les
 * importent d'ici, les tests d'écran par `test/rendu.tsx`, qui les ré-exporte.
 */
import type { TypeDocument } from "../types/api";

/** Un type de document générable (CE, modifié à volonté) : la fabrique commune des tests. */
export function typeDocument(
  modifications: Partial<TypeDocument> & { id: number; code: string },
): TypeDocument {
  return {
    code_affiche: modifications.code,
    libelle: "Convention d'étude",
    famille: "contractuel",
    famille_libelle: "Contractuel",
    role_destinataire: "signataire",
    role_destinataire_libelle: "Signataire des documents légaux",
    template_drive_file_id: "DRIVE-DOC-CE",
    generable: true,
    contrats_generables: modifications.generable === false ? [] : ["CE", "CC", "BC"],
    archive: false,
    accepte_avenants: false,
    types_parents_ids: [],
    types_avenant_ids: [],
    balises_ids: [],
    nature: null,
    reference: false,
    cible: modifications.famille === "intervenant" ? "intervenant" : "etude",
    hors_categorie: false,
    templates_contrat: {},
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
}

/** Intervenants connus (`/etudes/intervenants`) : identifiant de contact HubSpot et nom LU dans
 *  HubSpot (MET-18), triés par nom par le serveur. */
export const INTERVENANTS_CONNUS = {
  items: [
    { hubspot_contact_id: "102", nom: "Adam Durand", nb_etudes: 2 },
    { hubspot_contact_id: "101", nom: "Zoé Martin", nb_etudes: 1 },
  ],
  sources_indisponibles: [],
};

/** Lien du dossier Drive des templates. */
export const DOSSIER_TEMPLATES = "https://drive.google.com/open?id=DOSSIER-TEMPLATES";

/** Un PDF à déposer. */
export function pdf(nom = "phasage.pdf") {
  return new File(["%PDF-1.7 contenu"], nom, { type: "application/pdf" });
}
