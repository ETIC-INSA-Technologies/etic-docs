/**
 * Correspondance HubSpot — noms propres au portail (ADM-04, décision §15.12).
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CorrespondanceHubSpotPage } from "./CorrespondanceHubSpotPage";
import { choisir, optionsDe, valeurAffichee } from "@etic-insa/ui/test/controles";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";
import type { CorrespondanceHubSpot, OptionsCorrespondance } from "../types/api";

const CLE_FRAIS = "hubspot.propriete_transaction.frais_de_gestion";
const CLE_TYPE = "hubspot.propriete_transaction.type_de_contrat";
const CLE_CE = "hubspot.type_contrat.ce";
const CLE_CC = "hubspot.type_contrat.cc";

const CORRESPONDANCE: CorrespondanceHubSpot = {
  entrees: [
    {
      cle: CLE_TYPE,
      categorie: "propriete_transaction",
      libelle: "Type de contrat",
      defaut: "type_de_contrat",
      valeur: "type_de_contrat",
      propriete: null,
    },
    {
      cle: CLE_FRAIS,
      categorie: "propriete_transaction",
      libelle: "Frais de gestion",
      defaut: "frais_de_gestion",
      valeur: "frais_de_gestion",
      propriete: null,
    },
    {
      cle: "hubspot.propriete_contact.adresse",
      categorie: "propriete_contact",
      libelle: "Adresse",
      defaut: "adresse",
      valeur: "adresse",
      propriete: null,
    },
    {
      cle: CLE_CE,
      categorie: "type_contrat",
      libelle: "Convention d'étude",
      defaut: "CE",
      valeur: "CE",
      propriete: CLE_TYPE,
    },
    {
      cle: CLE_CC,
      categorie: "type_contrat",
      libelle: "Convention cadre",
      defaut: "CC",
      valeur: "Ancien",
      propriete: CLE_TYPE,
    },
    {
      cle: "hubspot.association.client",
      categorie: "association",
      libelle: "Client.e",
      defaut: "Client.e",
      valeur: "Client.e",
      propriete: null,
    },
  ],
  avertissements: [],
};

const OPTIONS: OptionsCorrespondance = {
  options: {
    [CLE_TYPE]: {
      propriete: "type_de_contrat",
      options: [
        { valeur: "CE", libelle: "Convention d'étude" },
        { valeur: "CC", libelle: "CC" },
      ],
    },
  },
  avertissements: [],
};

/** Le contrôle d'un champ par son libellé, saisie ou liste — sans son ↶, dont le nom cite
 *  aussi le libellé. */
function controle<T extends HTMLElement = HTMLElement>(nom: string): T {
  const [element] = screen
    .getAllByLabelText(nom)
    .filter((candidat) => !candidat.getAttribute("aria-label")?.startsWith("Rétablir"));
  if (!element) throw new Error(`Aucun champ « ${nom} »`);
  return element as T;
}

const trouverControle = (nom: string) => waitFor(() => controle(nom));

function corpsDe(init?: RequestInit): unknown {
  return JSON.parse(String(init?.body));
}

const VALEURS_DU_TYPE = { name: /Valeurs de Type de contrat/ };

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
    // La vérification, qui vaut pour toute la page, est en tête de la première section.
    const premiere = screen.getByRole("heading", { name: "Propriétés de la transaction" });
    expect(
      within(premiere.closest("[data-slot=card]") as HTMLElement).getByRole("button", {
        name: "Vérifier sur le portail",
      }),
    ).toBeDefined();
    // Rien à enregistrer (la barre ne reste que pour le ↶ général : « Convention cadre »
    // s'écarte de son défaut).
    expect(
      screen.getByRole("button", { name: "Enregistrer" }).getAttribute("aria-disabled"),
    ).toBe("true");

    fireEvent.change(controle("Frais de gestion"), {
      target: { value: " management_fees " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toEqual([{ valeurs: { [CLE_FRAIS]: "management_fees" } }]));
  });

  it("refuse localement un nom de propriété mal formé", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.change(await trouverControle("Frais de gestion"), {
      target: { value: "Frais De Gestion" },
    });

    expect(screen.getByText(/Minuscules/)).toBeDefined();
    expect(controle("Frais de gestion").getAttribute("aria-invalid")).toBe("true");
    expect(
      screen.getByRole("button", { name: "Enregistrer" }).getAttribute("aria-disabled"),
    ).toBe("true");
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

    fireEvent.click(await screen.findByRole("button", VALEURS_DU_TYPE));
    const champ = controle("Convention d'étude");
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

    fireEvent.change(await trouverControle("Adresse"), { target: { value: "adresse_postale" } });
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

    const champ = await trouverControle("Frais de gestion");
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

  it("déroule les valeurs d'une liste de choix et les choisit parmi les options du portail", async () => {
    const corps: unknown[] = [];
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot/options", () => reponseJson(OPTIONS)],
      [
        "/api/v1/correspondance-hubspot",
        (_url, init) => {
          if (init?.method === "PUT") corps.push(corpsDe(init));
          return reponseJson(CORRESPONDANCE);
        },
      ],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    // Repliées : les valeurs ne sont pas des champs de la catégorie.
    const deroulement = await screen.findByRole("button", VALEURS_DU_TYPE);
    expect(deroulement.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByLabelText("Convention d'étude")).toBeNull();
    expect(screen.queryByText("Valeurs du type de contrat")).toBeNull();

    fireEvent.click(deroulement);
    expect(deroulement.getAttribute("aria-expanded")).toBe("true");
    const cc = await trouverControle("Convention cadre");
    await waitFor(() => expect(cc.getAttribute("role")).toBe("combobox"));
    // Le libellé du portail, et la valeur quand elle diffère ; la valeur en vigueur absente
    // du portail reste choisie, et se dit absente.
    expect(await optionsDe(cc)).toEqual([
      "Ancien (absente du portail)",
      "Convention d'étude (CE)",
      "CC",
    ]);
    expect(valeurAffichee(cc)).toBe("Ancien (absente du portail)");

    await choisir(cc, "CC");
    expect(valeurAffichee(cc)).toBe("CC");
    // Repliée, la liste dit encore qu'une valeur attend d'être enregistrée.
    fireEvent.click(deroulement);
    expect(deroulement.textContent).toMatch(/modifiées/);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toEqual([{ valeurs: { [CLE_CC]: "CC" } }]));
  });

  it("fait saisir les valeurs quand le nom de la propriété change", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot/options", () => reponseJson(OPTIONS)],
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.click(await screen.findByRole("button", VALEURS_DU_TYPE));
    await waitFor(() =>
      expect(controle("Convention d'étude").getAttribute("role")).toBe("combobox"),
    );

    fireEvent.change(controle("Type de contrat"), {
      target: { value: "nature_contrat" },
    });

    expect(controle("Convention d'étude").tagName).toBe("INPUT");
  });

  it("fait saisir les valeurs quand les options n'ont pas pu être lues", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot/options",
        () =>
          reponseJson(
            { error: { code: "integration_error", message: "HubSpot injoignable." } },
            502,
          ),
      ],
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    expect(await screen.findByText(/n'ont pas pu être lues sur le portail HubSpot/)).toBeDefined();
    fireEvent.click(screen.getByRole("button", VALEURS_DU_TYPE));
    expect(controle("Convention d'étude").tagName).toBe("INPUT");
  });

  it("retient la navigation qui perdrait une correspondance modifiée", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    const { router } = rendrePage(
      <CorrespondanceHubSpotPage />,
      "/parametres/correspondance-hubspot",
    );

    fireEvent.change(await trouverControle("Adresse"), {
      target: { value: "adresse_postale" },
    });
    await act(() => router.navigate("/parametres"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialogue.getByRole("button", { name: "Rester sur la page" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/parametres/correspondance-hubspot");
    expect(controle<HTMLInputElement>("Adresse").value).toBe("adresse_postale");
  });

  it("déroule d'office une liste dont une valeur est en écart", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot/verification",
        () =>
          reponseJson({
            ecarts: [{ cle: CLE_CC, message: "« Ancien » n'est pas une valeur de la propriété." }],
            avertissements: [],
          }),
      ],
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.click(await screen.findByRole("button", { name: "Vérifier sur le portail" }));

    expect(await screen.findByText(/« Ancien » n'est pas une valeur/)).toBeDefined();
    expect(screen.getByRole("button", VALEURS_DU_TYPE).getAttribute("aria-expanded")).toBe("true");
    expect(controle("Convention cadre").getAttribute("aria-invalid")).toBe("true");
  });
});

describe("retour aux noms enregistrés et aux noms par défaut", () => {
  const RETOUR_FRAIS = "Rétablir la valeur par défaut (frais_de_gestion) du champ Frais de gestion";

  it("le ↶ est invisible au défaut, apparaît dès qu'on s'en écarte, et le rétablit", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    const champ = await trouverControle("Frais de gestion");
    expect(screen.queryByRole("button", { name: RETOUR_FRAIS })).toBeNull();
    // Le défaut n'est dit que par l'infobulle du ↶.
    expect(screen.queryByText(/Par défaut/)).toBeNull();

    fireEvent.change(champ, { target: { value: "management_fees" } });
    fireEvent.click(screen.getByRole("button", { name: RETOUR_FRAIS }));

    expect((champ as HTMLInputElement).value).toBe("frais_de_gestion");
    await waitFor(() => expect(document.activeElement).toBe(champ));
    expect(screen.queryByRole("button", { name: RETOUR_FRAIS })).toBeNull();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("dit le défaut d'une valeur de liste comme la liste le montre", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot/options", () => reponseJson(OPTIONS)],
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.click(await screen.findByRole("button", VALEURS_DU_TYPE));
    // « Convention cadre » vaut « Ancien », enregistré : son ↶ est offert.
    expect(
      await screen.findByRole("button", {
        name: "Rétablir la valeur par défaut (CC) du champ Convention cadre",
      }),
    ).toBeDefined();
  });

  it("« Annuler » revient au nom enregistré, pas au défaut, et efface l'erreur", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/correspondance-hubspot",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseJson({ error: { code: "internal_error", message: "Panne du serveur." } }, 500)
            : reponseJson(CORRESPONDANCE),
      ],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.click(await screen.findByRole("button", VALEURS_DU_TYPE));
    const champ = controle<HTMLInputElement>("Convention cadre");
    fireEvent.change(champ, { target: { value: "Nouveau" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    expect(await screen.findByText(/Panne du serveur/)).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(champ.value).toBe("Ancien");
    await waitFor(() => expect(screen.queryByText(/Panne du serveur/)).toBeNull());
  });

  it("le ↶ général rétablit tous les noms sans rien écrire", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot", () => reponseJson(CORRESPONDANCE)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.click(await screen.findByRole("button", VALEURS_DU_TYPE));
    fireEvent.click(screen.getByRole("button", { name: "Rétablir toutes les valeurs par défaut" }));

    expect(controle<HTMLInputElement>("Convention cadre").value).toBe("CC");
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
    await waitFor(() =>
      expect(document.activeElement).toBe(screen.getByRole("button", { name: "Enregistrer" })),
    );
  });

  it("n'offre pas le ↶ général quand seule la saisie s'écarte des défauts", async () => {
    const auDefaut = {
      ...CORRESPONDANCE,
      entrees: CORRESPONDANCE.entrees.map((entree) => ({ ...entree, valeur: entree.defaut })),
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/correspondance-hubspot", () => reponseJson(auDefaut)],
    ]);
    rendrePage(<CorrespondanceHubSpotPage />, "/correspondance-hubspot");

    fireEvent.change(await trouverControle("Frais de gestion"), {
      target: { value: "management_fees" },
    });
    expect(screen.getByRole("button", { name: "Annuler" })).toBeDefined();
    expect(
      screen.queryByRole("button", { name: "Rétablir toutes les valeurs par défaut" }),
    ).toBeNull();
  });
});
