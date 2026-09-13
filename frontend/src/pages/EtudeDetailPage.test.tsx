/**
 * Détail d'une étude — ADM-05, MET-06, MET-07, AUTH-02.
 *
 * Deux propriétés que l'écran doit tenir et qu'aucun test ne couvrait :
 *   • un `read` consulte le JSON d'étude sans pouvoir l'éditer ;
 *   • un refus de validation du serveur (`json_schema_invalid`) est rendu champ
 *     par champ, pas résumé en un message générique — sans quoi l'utilisateur ne
 *     sait pas quoi corriger (MET-07 exige une erreur explicite).
 */
import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EtudeDetailPage } from "./EtudeDetailPage";
import {
  MEMBRE_MANAGE,
  MEMBRE_READ,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

const ETUDE = {
  id: 42,
  numero: "0421",
  hubspot_deal_id: "DEAL-0421",
  type_contrat: "CE",
  convention_cadre_id: null,
  created_at: "2026-09-01T10:00:00Z",
  updated_at: "2026-09-01T10:00:00Z",
};

const JSON_ETUDE = {
  etude_id: 42,
  schema_version: 1,
  payload: {
    schema_version: 1,
    etude: { numero: "0421", hubspot_deal_id: "DEAL-0421" },
    synthese: { description: "Refonte du site" },
    dates: {},
    taux: {},
    phases: [],
    livrables: [],
    elements_client: [],
    totaux: { prix_total: 0, nb_jeh_total: 0 },
    personnes: { intervenants: [], clients: [] },
    sync: { updated_at: "2026-09-01T10:00:00Z", source: "admin" },
  },
  fraicheur: {
    sync_at: "2026-09-01T10:00:00Z",
    sync_source: "admin",
    age_secondes: 120,
    perimee: false,
    seuil_secondes: 86400,
  },
  updated_at: "2026-09-01T10:00:00Z",
};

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

describe("détail d'une étude", () => {
  it("laisse un read consulter le JSON sans pouvoir l'éditer (AUTH-02, ADM-05)", async () => {
    simulerApi(MEMBRE_READ, routes());
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = (await screen.findByLabelText("JSON d'étude")) as HTMLTextAreaElement;
    expect(editeur.readOnly).toBe(true);
    expect(screen.getAllByText(/Lecture seule/).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
    // La resynchronisation est une écriture : elle ne lui est pas offerte non plus.
    expect(screen.queryByRole("button", { name: /Resynchroniser/ })).toBeNull();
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

    const editeur = await screen.findByLabelText("JSON d'étude");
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

    const editeur = await screen.findByLabelText("JSON d'étude");
    fireEvent.change(editeur, { target: { value: "{ pas du json" } });

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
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
  });
});
