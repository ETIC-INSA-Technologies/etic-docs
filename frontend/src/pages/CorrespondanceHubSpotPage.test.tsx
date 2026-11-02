/**
 * Correspondance HubSpot — noms propres au portail (ADM-04, décision §15.12).
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CorrespondanceHubSpotPage } from "./CorrespondanceHubSpotPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";
import type { CorrespondanceHubSpot } from "../types/api";

const CLE_FRAIS = "hubspot.propriete_transaction.frais_de_gestion";
const CLE_CE = "hubspot.type_contrat.ce";

const CORRESPONDANCE: CorrespondanceHubSpot = {
  entrees: [
    {
      cle: CLE_FRAIS,
      categorie: "propriete_transaction",
      libelle: "Frais de gestion",
      defaut: "frais_de_gestion",
      valeur: "frais_de_gestion",
    },
    {
      cle: "hubspot.propriete_contact.civilite",
      categorie: "propriete_contact",
      libelle: "Civilité",
      defaut: "civilite",
      valeur: "civilite",
    },
    {
      cle: CLE_CE,
      categorie: "type_contrat",
      libelle: "Convention d'étude",
      defaut: "CE",
      valeur: "CE",
    },
    {
      cle: "hubspot.association.client",
      categorie: "association",
      libelle: "Client.e",
      defaut: "Client.e",
      valeur: "Client.e",
    },
  ],
  avertissements: [],
};

function corpsDe(init?: RequestInit): unknown {
  return JSON.parse(String(init?.body));
}

describe("correspondance HubSpot", () => {
  it("groupe les noms par catégorie et n'envoie que ceux qui changent", async () => {
    const corps: unknown[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot",
        (_url, init) => {
          if (init?.method !== "PUT") return reponseJson(CORRESPONDANCE);
          corps.push(corpsDe(init));
          return reponseJson(CORRESPONDANCE);
        },
      ],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    expect(await screen.findByText("Propriétés de la transaction")).toBeDefined();
    expect(screen.getByText("Libellés d'association")).toBeDefined();
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toHaveProperty("disabled", true);

    fireEvent.change(screen.getByLabelText("Frais de gestion"), {
      target: { value: " management_fees " },
    });
    fireEvent.click(enregistrer);

    await waitFor(() => expect(corps).toEqual([{ valeurs: { [CLE_FRAIS]: "management_fees" } }]));
  });

  it("refuse localement un nom de propriété mal formé", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.change(await screen.findByLabelText("Frais de gestion"), {
      target: { value: "Frais De Gestion" },
    });

    expect(screen.getByRole("alert").textContent).toMatch(/Minuscules/);
    expect(screen.getByRole("button", { name: "Enregistrer" })).toHaveProperty("disabled", true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("place chaque refus du serveur sous son champ", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseJson(
                {
                  error: {
                    code: "validation_error",
                    message: "La correspondance n'a pas été enregistrée.",
                    details: {
                      errors: [
                        {
                          loc: ["body", "valeurs", CLE_CE],
                          type: "inconnu_du_portail",
                          msg: "« Etude » n'est pas une valeur de la propriété « type_de_contrat ».",
                        },
                      ],
                    },
                  },
                },
                422,
              )
            : reponseJson(CORRESPONDANCE),
      ],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    const champ = await screen.findByLabelText("Convention d'étude");
    fireEvent.change(champ, { target: { value: "Etude" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText(/n'est pas une valeur de la propriété/)).toBeDefined();
    expect(champ.getAttribute("aria-invalid")).toBe("true");

    // Corrigée, la saisie n'est plus celle que le serveur a refusée.
    fireEvent.change(champ, { target: { value: "Etude2" } });
    expect(screen.queryByText(/n'est pas une valeur de la propriété/)).toBeNull();
  });

  it("affiche ce que l'enregistrement n'a pas pu vérifier", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot",
        (_url, init) =>
          reponseJson(
            init?.method === "PUT"
              ? { ...CORRESPONDANCE, avertissements: ["Les propriétés n'ont pas pu être vérifiées."] }
              : CORRESPONDANCE,
          ),
      ],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.change(await screen.findByLabelText("Civilité"), { target: { value: "salutation" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Les propriétés n'ont pas pu être vérifiées.")).toBeDefined();
  });

  it("vérifie toute la correspondance et place chaque écart sous son champ", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot/verification",
        () =>
          reponseJson({
            ecarts: [
              {
                cle: CLE_FRAIS,
                message: "La propriété « frais_de_gestion » n'existe pas sur le portail HubSpot.",
              },
            ],
            avertissements: [],
          }),
      ],
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    const champ = await screen.findByLabelText("Frais de gestion");
    fireEvent.click(screen.getByRole("button", { name: "Vérifier sur le portail" }));

    expect(await screen.findByText(/« frais_de_gestion » n'existe pas/)).toBeDefined();
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByText(/Une correspondance ne désigne rien/)).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);

    // Modifié, le champ n'est plus la valeur vérifiée.
    fireEvent.change(champ, { target: { value: "management_fees" } });
    expect(screen.queryByText(/« frais_de_gestion » n'existe pas/)).toBeNull();
  });

  it("dit qu'une correspondance conforme existe entièrement sur le portail", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot/verification",
        () => reponseJson({ ecarts: [], avertissements: [] }),
      ],
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.click(await screen.findByRole("button", { name: "Vérifier sur le portail" }));

    expect(
      await screen.findByText("Toutes les correspondances existent sur le portail HubSpot."),
    ).toBeDefined();
  });
});
