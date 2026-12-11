/**
 * Nouveau document d'une étude : la génération en cours ne se perd pas quand l'étude est
 * relue, et ne passe pas d'une étude à une autre.
 */
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { NouveauDocumentPage } from "./NouveauDocumentPage";
import { choisir, valeurAffichee } from "@etic-insa/ui/test/controles";
import {
  ETUDE,
  MEMBRE_MANAGE,
  rendrePage,
  reponseJson,
  simulerApi,
  typeDocument,
} from "../test/rendu";
import type { ApercuGeneration } from "../types/api";

const TYPE_CE = typeDocument({ id: 1, code: "CE" });

const APERCU: ApercuGeneration = {
  etude_id: 42,
  cible: {
    type_document_id: TYPE_CE.id,
    hubspot_contact_id: null,
    livrable_id: null,
    signataire_contact_id: null,
    document_parent_id: null,
  },
  incoherences_ouvertes: [],
  type_document_id: TYPE_CE.id,
  type_code: TYPE_CE.code,
  type_code_affiche: TYPE_CE.code,
  type_libelle: TYPE_CE.libelle,
  famille: TYPE_CE.famille,
  famille_libelle: TYPE_CE.famille_libelle,
  nom_fichier: "0421_CE.gdoc",
  demandes: [],
  generation_possible: true,
  generation_forcable: false,
  donnees_manquantes: [],
  regeneration: null,
  sources_indisponibles: [],
};

const MOTIF = "/etudes/:id/documents/nouveau";

function simuler() {
  return simulerApi(MEMBRE_MANAGE, [
    ["/api/v1/types-document", () => reponseJson([TYPE_CE])],
    ["/generation/simulation", () => reponseJson(APERCU)],
    ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
    ["/api/v1/etudes/43", () => reponseJson({ ...ETUDE, id: 43, numero: "0431" })],
  ]);
}

/** Choisit le type et lance la vérification : l'aperçu, avec « Générer le document ». */
async function verifier() {
  await choisir(await screen.findByLabelText("Type de document"), "CE - Convention d'étude");
  fireEvent.click(screen.getByRole("button", { name: "Vérifier" }));
  expect(await screen.findByRole("button", { name: "Générer le document" })).toBeDefined();
}

describe("nouveau document", () => {
  it("garde l'aperçu quand l'étude est relue après la vérification", async () => {
    const { appels } = simuler();
    rendrePage(<NouveauDocumentPage />, "/etudes/42/documents/nouveau", MOTIF);

    await verifier();
    // La vérification resynchronise l'étude : sa fiche est relue derrière l'aperçu.
    await waitFor(() =>
      expect(appels.filter((appel) => appel.url.endsWith("/api/v1/etudes/42"))).toHaveLength(2),
    );
    expect(screen.getByRole("button", { name: "Générer le document" })).toBeDefined();
  });

  it("repart d'une génération vierge sur une autre étude, même déjà lue", async () => {
    simuler();
    const { router } = rendrePage(<NouveauDocumentPage />, "/etudes/43/documents/nouveau", MOTIF);
    await screen.findByLabelText("Type de document");

    await act(() => router.navigate("/etudes/42/documents/nouveau"));
    await verifier();

    // L'étude 43 est en cache : la page reste montée, la génération de la 42 ne la suit pas.
    await act(() => router.navigate("/etudes/43/documents/nouveau"));
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: "Générer le document" })).toBeNull(),
    );
    expect(valeurAffichee(screen.getByLabelText("Type de document"))).toBe("Choisir un type…");
  });
});
