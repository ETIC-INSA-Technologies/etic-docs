/**
 * Comportements communs des listes — clic sur la ligne, liens contenus dans la ligne —
 * vérifiés sur les pages qui les portent. Tri, pagination et recherche se vérifient dans le
 * test de chaque page.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DocumentsPage } from "./DocumentsPage";
import { IncoherencesPage } from "./IncoherencesPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";
import type { Document } from "../types/api";

const DOCUMENT = {
  id: 5,
  etude_id: 1,
  type_document_id: 1,
  drive_file_id: "drive-5",
  nom_fichier: "convention.pdf",
  nom_standard: "4117 - CE - Convention d'étude.pdf",
  statut: "brouillon",
  created_at: "2026-09-01T10:00:00Z",
  updated_at: "2026-09-01T10:00:00Z",
  lien_drive: "https://drive.google.com/open?id=drive-5",
  type_code: "CE",
  etude_numero: "4117",
  transitions_possibles: ["envoye"],
  supprimable: true,
  motif_non_supprimable: null,
  statut_libelle: "Brouillon",
  origine: "importe",
  origine_libelle: "Importé",
} satisfies Document;

const INCOHERENCE = {
  id: 7,
  nature: "numero_divergent",
  nature_libelle: "Transaction renommée",
  hubspot_deal_id: "DEAL-0421",
  etude_id: 3,
  etude_numero: "0421",
  comparaison: [{ libelle: "Identifiant", etic_docs: "0421", hubspot: "0422" }],
  message: "Corrigez le nom de la transaction dans HubSpot.",
  details: {},
  detectee_at: "2026-09-13T10:00:00Z",
  verifiee_at: "2026-09-13T10:00:00Z",
  levee_at: null,
};

function page<T>(items: T[], total = items.length, limit = 25, offset = 0) {
  return reponseJson({ items, total, limit, offset });
}

describe("clic sur la ligne", () => {
  it("ouvre le tiroir du document depuis la liste des documents ; le titre mène au Drive", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([])],
      ["/api/v1/documents", () => page([DOCUMENT])],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    const titre = await screen.findByRole("link", { name: /convention\.pdf/ });
    expect(titre.getAttribute("href")).toBe(DOCUMENT.lien_drive);
    fireEvent.click(titre.closest("tr")!);

    await waitFor(() => expect(router.state.location.search).toBe("?document=5"));
  });

  it("laisse leur cible aux liens contenus dans la ligne", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([])],
      ["/api/v1/documents", () => page([DOCUMENT])],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("convention.pdf");
    fireEvent.click(screen.getByRole("link", { name: "4117" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/1"));
    expect(router.state.location.search).not.toContain("document=");
  });

  it("ouvre le détail d'une incohérence ; son étude reste un lien de la ligne", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/incoherences", () => page([INCOHERENCE])]]);
    const { router } = rendrePage(<IncoherencesPage />, "/incoherences");

    fireEvent.click(await screen.findByRole("link", { name: "0421" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/3"));
    expect(router.state.location.search).not.toContain("incoherence=");
  });

  it("ouvre le tiroir d'une incohérence d'un clic sur sa ligne", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/incoherences", () => page([INCOHERENCE])]]);
    const { router } = rendrePage(<IncoherencesPage />, "/incoherences");

    fireEvent.click((await screen.findByText("Transaction renommée")).closest("tr")!);
    await waitFor(() => expect(router.state.location.search).toBe("?incoherence=7"));
  });
});
