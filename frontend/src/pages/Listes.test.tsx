/**
 * Comportements communs des listes — clic sur la ligne, tri par en-tête, taille de page,
 * pagination en fenêtre — vérifiés sur les pages qui les portent.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DocumentsPage } from "./DocumentsPage";
import { EtudesPage } from "./EtudesPage";
import { IncoherencesPage } from "./IncoherencesPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";
import type { Document } from "../types/api";

const ETUDE = {
  id: 1,
  numero: "4117",
  hubspot_deal_id: "DEAL-CC",
  type_contrat: "CC",
  type_contrat_libelle: "Convention cadre",
  convention_cadre_id: null,
  created_at: "2026-09-01T10:00:00Z",
  updated_at: "2026-09-01T10:00:00Z",
  incoherences_ouvertes: 0,
};

const DOCUMENT = {
  id: 5,
  etude_id: 1,
  type_document_id: 1,
  drive_file_id: "drive-5",
  nom_fichier: "convention.pdf",
  statut: "brouillon",
  created_at: "2026-09-01T10:00:00Z",
  updated_at: "2026-09-01T10:00:00Z",
  lien_drive: "https://drive.google.com/open?id=drive-5",
  type_code: "CE",
  etude_numero: "4117",
  transitions_possibles: ["envoye"],
  supprimable: true,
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
  it("ouvre l'étude depuis la liste des études, sans lien « Ouvrir »", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => page([ETUDE])]]);
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    const ligne = (await screen.findByText("4117")).closest("tr")!;
    expect(screen.queryByRole("link", { name: "Ouvrir" })).toBeNull();

    fireEvent.click(ligne);
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/1"));
  });

  it("ouvre le fichier sur le Drive depuis l'explorateur de documents", async () => {
    const ouvrir = vi.fn();
    vi.stubGlobal("open", ouvrir);
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([])],
      ["/api/v1/documents", () => page([DOCUMENT])],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    fireEvent.click((await screen.findByText("convention.pdf")).closest("tr")!);

    expect(ouvrir).toHaveBeenCalledWith(DOCUMENT.lien_drive, "_blank", "noopener,noreferrer");
  });

  it("laisse leur cible aux liens contenus dans la ligne", async () => {
    const ouvrir = vi.fn();
    vi.stubGlobal("open", ouvrir);
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([])],
      ["/api/v1/documents", () => page([DOCUMENT])],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("convention.pdf");
    fireEvent.click(screen.getByRole("link", { name: "4117" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/1"));
    expect(ouvrir).not.toHaveBeenCalled();
  });

  it("ouvre l'étude d'une incohérence", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/incoherences", () => page([INCOHERENCE])]]);
    const { router } = rendrePage(<IncoherencesPage />, "/incoherences");

    fireEvent.click((await screen.findByText("Transaction renommée")).closest("tr")!);

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/3"));
  });
});

describe("tri, taille de page et pagination", () => {
  it("trie par en-tête et porte le tri dans l'URL", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => page([ETUDE])]]);
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("4117");
    fireEvent.click(screen.getByRole("button", { name: /^Type/ }));

    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("tri=type_contrat") && a.url.includes("sens=asc"))).toBe(
        true,
      ),
    );
    expect(router.state.location.search).toContain("tri=type_contrat");
  });

  it("change la taille de page et repart de la première page", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => page([ETUDE], 300)]]);
    rendrePage(<EtudesPage />, "/etudes?offset=25");

    await screen.findByText("4117");
    fireEvent.change(screen.getByLabelText("Par page"), { target: { value: "100" } });

    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("limit=100") && a.url.includes("offset=0"))).toBe(
        true,
      ),
    );
  });

  it("affiche une fenêtre de pages avec ellipses et va directement à une page", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes", (url) => page([ETUDE], 500, 25, Number(new URL(url, "http://t").searchParams.get("offset") ?? 0))],
    ]);
    rendrePage(<EtudesPage />, "/etudes?offset=125");

    await screen.findByText("4117");
    const navigation = screen.getByRole("navigation", { name: "Pagination" });
    const libelles = Array.from(navigation.querySelectorAll("button, span[aria-hidden]")).map(
      (element) => element.textContent?.trim(),
    );
    expect(libelles).toEqual(["‹ Précédent", "1", "…", "5", "6", "7", "…", "20", "Suivant ›"]);
    expect(screen.getByRole("button", { name: "6" }).getAttribute("aria-current")).toBe("page");

    fireEvent.click(screen.getByRole("button", { name: "20" }));
    await waitFor(() => expect(simulation.appels.some((a) => a.url.includes("offset=475"))).toBe(true));
  });

  it("recherche après une pause de frappe, en une seule requête", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => page([ETUDE])]]);
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("4117");
    const champ = screen.getByLabelText("Rechercher");
    fireEvent.change(champ, { target: { value: "4" } });
    fireEvent.change(champ, { target: { value: "41" } });
    fireEvent.change(champ, { target: { value: "411" } });

    await waitFor(() => expect(simulation.appels.some((a) => a.url.includes("recherche=411"))).toBe(true));
    expect(simulation.appels.filter((a) => a.url.includes("recherche=")).length).toBe(1);
  });
});
