/**
 * Explorateur de documents — ADM-01, ADM-02, AUTH-02.
 *
 * Trois défauts qu'aucun test ne couvrait, et qui ont tous existé :
 *   • la pagination réécrivait l'URL sans `offset` : l'explorateur restait bloqué
 *     page 1, visible seulement au-delà de 25 documents ;
 *   • le sélecteur de type se vidait quand le référentiel était indisponible,
 *     laissant croire que le filtre était réinitialisé alors qu'il restait actif ;
 *   • le masquage des actions d'écriture pour un `read` n'était vérifié nulle part.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DocumentsPage } from "./DocumentsPage";
import {
  MEMBRE_MANAGE,
  MEMBRE_READ,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";
import type { Document } from "../types/api";

function document(id: number): Document {
  return {
    id,
    etude_id: 7,
    type_document_id: 1,
    drive_file_id: `drive-${id}`,
    nom_fichier: `document-${id}.pdf`,
    statut: "brouillon",
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:00Z",
    lien_drive: `https://drive.google.com/open?id=drive-${id}`,
    type_code: "CE",
    etude_numero: "0421",
  };
}

const TYPES = [
  {
    id: 1,
    code: "CE",
    libelle: "Convention d'étude",
    famille: "contractuel",
    role_destinataire: "signataire",
    template_drive_file_id: null,
    actif: true,
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    balises: [],
  },
];

/** 30 documents : au-delà de la page de 25, donc la pagination est réellement offerte. */
function pageDocuments(url: string) {
  const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
  return reponseJson({
    items: [document(offset + 1)],
    total: 30,
    limit: 25,
    offset,
  });
}

describe("explorateur de documents", () => {
  it("garde l'offset quand on change de page (ADM-01)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(screen.getByRole("button", { name: /suivant/i }));

    // La requête suivante DOIT porter l'offset : sans la garde, `majFiltre` le
    // supprimait et la page 2 relisait la page 1.
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.url.includes("/api/v1/documents") && appel.url.includes("offset=25"),
        ),
      ).toBe(true),
    );
  });

  it("ramène en première page quand un filtre change (ADM-01)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?offset=25");

    await screen.findByText("document-26.pdf");
    fireEvent.change(screen.getByLabelText("Étude"), { target: { value: "0421" } });

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) =>
            appel.url.includes("etude_numero=0421") && !appel.url.includes("offset=25"),
        ),
      ).toBe(true),
    );
  });

  it("retombe en saisie libre quand le référentiel des types est indisponible", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseErreur("external_service_unavailable", 502)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=CE");

    // Le filtre reste actif côté requête : l'interface doit le montrer, pas
    // afficher un sélecteur vide qui laisserait croire à une réinitialisation.
    // Délai large : la politique de cache rejoue **une** fois les 5xx avant de
    // conclure à l'indisponibilité (NFR-06). C'est ce comportement réel qu'on veut
    // traverser, pas une version raccourcie pour le test.
    await waitFor(
      () => {
        const champ = screen.getByLabelText("Type de document") as HTMLInputElement;
        expect(champ.tagName).toBe("INPUT");
        expect(champ.value).toBe("CE");
      },
      { timeout: 5000 },
    );
  });

  it("masque l'import pour un compte en lecture seule (AUTH-02)", async () => {
    simulerApi(MEMBRE_READ, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    expect(screen.queryByRole("button", { name: "Importer un document" })).toBeNull();
    expect(screen.getByText(/requiert le droit eticdocs.manage/)).toBeDefined();
  });

  it("propose l'import à un manage et envoie un multipart (ADM-02)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/etudes",
        () =>
          reponseJson({
            items: [
              {
                id: 7,
                numero: "0421",
                hubspot_deal_id: "DEAL-0421",
                created_at: "2026-09-01T10:00:00Z",
                updated_at: "2026-09-01T10:00:00Z",
              },
            ],
            total: 1,
            limit: 1,
            offset: 0,
          }),
      ],
      [
        "/api/v1/documents",
        (url, init) => (init?.method === "POST" ? reponseJson(document(99), 201) : pageDocuments(url)),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    fireEvent.click(await screen.findByRole("button", { name: "Importer un document" }));
    // Le libellé « Type de document » existe aussi dans les filtres : on reste
    // à l'intérieur de la boîte de dialogue.
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Étude de rattachement"), {
      target: { value: "0421" },
    });
    await modale.findByText(/Étude 0421/);
    fireEvent.change(modale.getByLabelText("Type de document"), { target: { value: "1" } });
    fireEvent.change(modale.getByLabelText("Fichier"), {
      target: { files: [new File(["%PDF-1.7"], "convention.pdf", { type: "application/pdf" })] },
    });
    fireEvent.click(modale.getByRole("button", { name: "Importer" }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "POST" && appel.url.includes("/api/v1/documents"),
        ),
      ).toBe(true),
    );
  });
});
