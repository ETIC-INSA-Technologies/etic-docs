/**
 * Référentiel des types de documents — ADM-03, MET-04, MET-05.
 *
 * Critère d'acceptation : « création, modification et désactivation d'un type ;
 * association d'un template existant du Drive ; liste des balises éditable et
 * persistée ». L'écran doit en outre ne proposer AUCUNE suppression : un type
 * référencé se désactive.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TypesDocumentPage } from "./TypesDocumentPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const TYPE = {
  id: 1,
  code: "CE",
  libelle: "Convention d'étude",
  famille: "contractuel",
  role_destinataire: "signataire",
  famille_libelle: "Contractuel",
  role_destinataire_libelle: "Signataire des documents légaux",
  template_drive_file_id: null,
  actif: true,
  created_at: "2026-08-15T00:00:00Z",
  updated_at: "2026-08-15T00:00:00Z",
};

function routes(): [string, (url: string, init?: RequestInit) => Response][] {
  return [
    ["/balises", () => reponseJson([])],
    [
      "/types-document",
      (_url, init) => (init && init.method !== "GET" ? reponseJson(TYPE) : reponseJson([TYPE])),
    ],
  ];
}

describe("référentiel des types de documents", () => {
  it("affiche le référentiel et son rôle MÉTIER (MET-04, §5.2)", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("CE")).toBeDefined();
    expect(screen.getByText("Signataire des documents légaux")).toBeDefined();
    // Le nom interne HubSpot ne sort jamais côté front (MET-03).
    expect(screen.queryByText(/signataire_decideur/)).toBeNull();
  });

  it("ne propose jamais de supprimer un type (DATABASE.md §4.3)", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    await screen.findByText("CE");
    expect(screen.queryByRole("button", { name: /supprimer/i })).toBeNull();
    expect(screen.getByRole("button", { name: "Désactiver" })).toBeDefined();
  });

  it("désactive un type sans le supprimer (ADM-03)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Désactiver" }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "PATCH" && appel.url.includes("/types-document/1"),
        ),
      ).toBe(true),
    );
    expect(simulation.appels.every((appel) => appel.methode !== "DELETE")).toBe(true);
  });

  it("crée un type depuis le formulaire (ADM-03)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Code"), { target: { value: "BC" } });
    fireEvent.change(modale.getByLabelText("Libellé affiché"), {
      target: { value: "Bon de commande" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(true),
    );
  });

  it("fige le code à la modification (le changer romprait les documents classés)", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    // Pas de bouton « Modifier » : c'est la ligne elle-même qui ouvre le type.
    fireEvent.click(await screen.findByText("CE"));
    const modale = within(screen.getByRole("dialog"));

    expect((modale.getByLabelText("Code") as HTMLInputElement).disabled).toBe(true);
    expect((modale.getByLabelText("Code") as HTMLInputElement).value).toBe("CE");
  });

  it("enregistre la liste des balises saisie (ADM-03, §8.3)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Balises" }));
    const zone = await screen.findByLabelText("Balises du type");
    fireEvent.change(zone, { target: { value: "client_nom = Nom du client" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer les balises" }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "PUT" && appel.url.includes("/balises"),
        ),
      ).toBe(true),
    );
  });

  it("désactive l'enregistrement des balises une fois la liste enregistrée, même saisie sans espaces", async () => {
    // Le serveur renvoie `cle = description` ; une saisie `cle=description`
    // désigne la même balise et ne doit pas laisser « Enregistrer » actif.
    let stockees: { cle: string; description: string | null; ordre: number }[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises",
        (_url, init) => {
          if (init?.method === "PUT") {
            stockees = (JSON.parse(String(init.body)) as { balises: typeof stockees }).balises;
          }
          return reponseJson(
            stockees.map((balise, index) => ({
              ...balise,
              id: index + 1,
              type_document_id: 1,
              created_at: "2026-08-15T00:00:00Z",
            })),
          );
        },
      ],
      ...routes().slice(1),
    ]);
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Balises" }));
    const zone = await screen.findByLabelText("Balises du type");
    const bouton = screen.getByRole("button", {
      name: "Enregistrer les balises",
    }) as HTMLButtonElement;
    fireEvent.change(zone, { target: { value: "client_nom=Nom du client\nnumero_etude" } });
    expect(bouton.disabled).toBe(false);
    fireEvent.click(bouton);

    expect(await screen.findByText("Balises enregistrées.")).toBeDefined();
    expect(bouton.disabled).toBe(true);
    expect(stockees).toEqual([
      { cle: "client_nom", description: "Nom du client", ordre: 0 },
      { cle: "numero_etude", description: null, ordre: 1 },
    ]);

    // Une vraie modification, elle, réactive le bouton.
    fireEvent.change(zone, { target: { value: "client_nom=Autre\nnumero_etude" } });
    expect(bouton.disabled).toBe(false);
  });
});
