/**
 * Détail d'une étude — ADM-05, MET-06, MET-07.
 *
 * Propriété que l'écran doit tenir et qu'aucun test ne couvrait : un refus de
 * validation du serveur (`json_schema_invalid`) est rendu champ par champ, pas
 * résumé en un message générique — sans quoi l'utilisateur ne sait pas quoi
 * corriger (MET-07 exige une erreur explicite).
 */
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EtudeDetailPage } from "./EtudeDetailPage";
import {
  ETUDE,
  JSON_ETUDE,
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

function routes(reponsePut?: () => Response): [string, (url: string, init?: RequestInit) => Response][] {
  return [
    ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
    [
      "/json",
      (_url, init) =>
        init?.method === "PUT" && reponsePut ? reponsePut() : reponseJson(JSON_ETUDE),
    ],
    ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
  ];
}

/** L'éditeur vit dans l'onglet « JSON d'étude », masqué à l'ouverture de la page. */
async function ouvrirEditeur() {
  fireEvent.click(await screen.findByRole("tab", { name: "JSON d'étude" }));
  return screen.getByRole("textbox", { name: "JSON d'étude" });
}

describe("détail d'une étude", () => {
  it("affiche le montant de la transaction à côté du prix total calculé", async () => {
    // Cas de l'étude 3732 : aucune phase saisie, donc un prix total calculé à
    // 0 €, alors que la transaction HubSpot porte 13 790 €.
    const json = {
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        transaction: { montant: 13790, montant_frais_gestion: 1360, montant_eco_participation: 130 },
        dates: { signature: "2026-01-07", fin_etude: "2026-04-29" },
      },
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
      ["/json", () => reponseJson(json)],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const montant = await screen.findByText("Montant de la transaction");
    expect(montant.parentElement?.textContent).toMatch(/13\s790/);
    expect(screen.getByText("Prix total des phases").parentElement?.textContent).toMatch(/0,00/);
    expect(screen.getByText("Frais de gestion facturés").parentElement?.textContent).toMatch(/1\s360/);
  });

  it("rend un refus de validation champ par champ (MET-07)", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes(() =>
        reponseErreur("json_schema_invalid", 422, {
          errors: [{ loc: ["phases", 0, "nb_jeh"], msg: "Input should be greater than or equal to 0", type: "greater_than_equal" }],
        }),
      ),
    );
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = await ouvrirEditeur();
    fireEvent.change(editeur, {
      target: { value: JSON.stringify({ ...JSON_ETUDE.payload, phases: [] }) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    // Le chemin fautif est affiché : « une erreur est survenue » ne dirait pas
    // quoi corriger.
    expect(await screen.findByText(/phases\.0\.nb_jeh/)).toBeDefined();
  });

  it("refuse localement un texte qui n'est même pas du JSON", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = await ouvrirEditeur();
    fireEvent.change(editeur, { target: { value: "{ pas du json" } });

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  /**
   * Réponse d'un PUT tel que le serveur la produit : le payload persisté, avec
   * un `sync.updated_at` neuf à CHAQUE écriture. C'est ce nouvel horodatage qui
   * fait que l'éditeur se réaligne sur le serveur — et donc qui rend visible (ou
   * non) ce que le serveur a réécrit.
   */
  function reponseEnregistrement(payload: Record<string, unknown>) {
    return reponseJson({
      ...JSON_ETUDE,
      payload: { ...payload, sync: { updated_at: "2026-09-02T11:00:00Z", source: "admin" } },
    });
  }

  it("nomme les champs que le serveur a réécrits au lieu de les perdre en silence", async () => {
    // MET-13 : le bloc `etude` est recopié depuis la base à chaque écriture, donc
    // un `type_contrat` saisi ici est ignoré. Sans ce retour, l'enregistrement
    // réussit, la saisie disparaît, et l'édition passe pour cassée.
    simulerApi(
      MEMBRE_MANAGE,
      routes(() => reponseEnregistrement(JSON_ETUDE.payload)),
    );
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = await ouvrirEditeur();
    fireEvent.change(editeur, {
      target: {
        value: JSON.stringify({
          ...JSON_ETUDE.payload,
          etude: { ...JSON_ETUDE.payload.etude, type_contrat: "CC" },
        }),
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("etude.type_contrat")).toBeDefined();
  });

  it("ne signale pas une ligne optionnelle supprimée comme une saisie refusée", async () => {
    // Le serveur renvoie chaque champ optionnel à `null` : supprimer la ligne
    // `"objectifs": null` ne change rien, et le signaler ferait crier au loup à
    // chaque enregistrement.
    simulerApi(
      MEMBRE_MANAGE,
      routes(() => reponseEnregistrement(JSON_ETUDE.payload)),
    );
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = await ouvrirEditeur();
    fireEvent.change(editeur, {
      target: {
        value: JSON.stringify({
          ...JSON_ETUDE.payload,
          synthese: { description: "Refonte du site" },
        }),
      },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText(/JSON enregistré, revalidé/)).toBeDefined();
    expect(screen.queryByText("synthese.objectifs")).toBeNull();
  });

  it("conserve une saisie non enregistrée quand on change d'onglet", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    fireEvent.change(await ouvrirEditeur(), { target: { value: "{}" } });
    fireEvent.click(screen.getByRole("tab", { name: "Contenu de l'étude" }));
    expect(screen.queryByRole("textbox", { name: "JSON d'étude" })).toBeNull();

    const editeur = (await ouvrirEditeur()) as HTMLTextAreaElement;
    expect(editeur.value).toBe("{}");
  });
});

describe("incohérences sur la page d'une étude", () => {
  it("affiche le bandeau des incohérences ouvertes (§5.1.1)", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/incoherences",
        () =>
          reponseJson({
            items: [
              {
                id: 1,
                nature: "numero_divergent",
                nature_libelle: "Transaction renommée",
                hubspot_deal_id: "DEAL-0421",
                etude_id: 42,
                etude_numero: "0421",
                message: "Corrigez le nom de la transaction dans HubSpot.",
                details: {},
                detectee_at: "2026-09-13T10:00:00Z",
                verifiee_at: "2026-09-13T10:00:00Z",
                levee_at: null,
              },
            ],
            total: 1,
            limit: 50,
            offset: 0,
          }),
      ],
      ...routes().slice(1),
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    expect(await screen.findByText("Étude incohérente avec sa transaction HubSpot")).toBeDefined();
    expect(screen.getByText(/Corrigez le nom de la transaction dans HubSpot/)).toBeDefined();
    // La resynchronisation est ce qui lève l'incohérence une fois HubSpot corrigé :
    // l'écran ne doit pas la bloquer.
    const resync = screen.getByRole("button", { name: "Resynchroniser depuis HubSpot" });
    expect((resync as HTMLButtonElement).disabled).toBe(false);
  });
});
