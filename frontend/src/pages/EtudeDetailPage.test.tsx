/**
 * Détail d'une étude — ADM-05, MET-06, MET-07, MET-17.
 *
 * Propriétés que l'écran doit tenir :
 *   • rien n'est enregistré sans confirmation — le serveur l'exige, l'écran ne
 *     doit pas prétendre l'avoir obtenue ;
 *   • ce que la modification créerait est annoncé AVANT l'écriture, et une
 *     incohérence annoncée ne bloque jamais l'enregistrement ;
 *   • un contrôle qui n'a PAS pu avoir lieu se distingue d'un contrôle sans
 *     écart : confondre les deux ferait confirmer sans filet quelqu'un qui croit
 *     en avoir un ;
 *   • un refus de validation du serveur (`json_schema_invalid`) est rendu champ
 *     par champ, pas résumé en un message générique (MET-07).
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EtudeDetailPage } from "./EtudeDetailPage";
import {
  ETAT_PHASAGE_VIDE,
  ETUDE,
  JSON_ETUDE,
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

/** Corps d'une écriture, tel que le serveur le reçoit (`EtudeJsonEditionIn`). */
interface Ecriture {
  payload: Record<string, unknown>;
  updated_at_lu?: unknown;
  confirmation?: unknown;
}

/**
 * Serveur simulé de la page d'une étude.
 *
 * ⚠️ `/json/simulation` est déclaré AVANT `/json` : la simulation de l'API retient
 * la première correspondance, et `/json` capturerait sinon les deux routes.
 */
function simulerEtude({
  simulation,
  ecriture,
  incoherences = [],
  lecture = () => JSON_ETUDE,
  resynchronisation,
  suppression = () => new Response(null, { status: 204 }),
}: {
  simulation?: (corps: Ecriture) => Response;
  ecriture?: (corps: Ecriture) => Response;
  incoherences?: unknown[];
  /** JSON servi par chaque `GET /json` : une fonction, pour le faire changer en cours de test. */
  lecture?: () => unknown;
  resynchronisation?: () => Response;
  /** Réponse à `DELETE /etudes/42`, selon son URL (paramètre `confirmation`). */
  suppression?: (url: string) => Response;
} = {}) {
  const ecritures: Ecriture[] = [];
  const simulations: Ecriture[] = [];

  const appels = simulerApi(MEMBRE_MANAGE, [
    [
      "/api/v1/incoherences",
      () =>
        reponseJson({ items: incoherences, total: incoherences.length, limit: 50, offset: 0 }),
    ],
    [
      "/json/simulation",
      (_url, init) => {
        const corps = JSON.parse(String(init?.body)) as Ecriture;
        simulations.push(corps);
        // Par défaut : le payload revient tel quel, sans écart ni source manquante.
        return simulation
          ? simulation(corps)
          : reponseJson({
              payload: corps.payload,
              incoherences_prevues: [],
              sources_indisponibles: [],
            });
      },
    ],
    [
      "/resynchroniser",
      () => (resynchronisation ? resynchronisation() : reponseJson(lecture())),
    ],
    [
      "/json",
      (_url, init) => {
        if (init?.method !== "PUT") return reponseJson(lecture());
        const corps = JSON.parse(String(init.body)) as Ecriture;
        ecritures.push(corps);
        return ecriture ? ecriture(corps) : reponseJson(JSON_ETUDE);
      },
    ],
    // Onglet « Phasage technique » (ADM-06) : l'étude n'a pas d'analyse, ce qui
    // est le cas de départ et non une erreur.
    ["/api/v1/phasage", () => reponseJson(ETAT_PHASAGE_VIDE)],
    [
      "/api/v1/etudes/42",
      (url, init) => (init?.method === "DELETE" ? suppression(url) : reponseJson(ETUDE)),
    ],
    // Onglet « Génération » (ADM-06) : le référentiel est une liste NUE au contrat, pas une
    // page — la réponse par défaut du harnais ne conviendrait pas.
    ["/api/v1/types-document", () => reponseJson([])],
  ]);

  return { appels, ecritures, simulations };
}

/** L'éditeur vit dans l'onglet « JSON d'étude », masqué à l'ouverture de la page. */
async function ouvrirEditeur() {
  fireEvent.click(await screen.findByRole("tab", { name: "JSON d'étude" }));
  return screen.getByRole("textbox", { name: "JSON d'étude" });
}

/** Ouvre l'éditeur et y saisit un payload. */
async function saisir(payload: unknown) {
  const editeur = await ouvrirEditeur();
  fireEvent.change(editeur, { target: { value: JSON.stringify(payload) } });
  return editeur;
}

function enregistrer() {
  fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
}

async function confirmer() {
  fireEvent.click(await screen.findByRole("button", { name: "Confirmer l'enregistrement" }));
}

describe("contenu d'une étude", () => {
  it("affiche le montant de la transaction à côté du prix total calculé", async () => {
    // Cas de l'étude 3732 : aucune phase saisie, donc un prix total calculé à
    // 0 €, alors que la transaction HubSpot porte 13 790 €.
    const json = {
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        transaction: {
          montant: 13790,
          montant_total_sans_frais: 12300,
          montant_frais_gestion: 1360,
          montant_eco_participation: 130,
        },
        dates: { signature: "2026-01-07", fin_etude: "2026-04-29" },
      },
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
      ["/json", () => reponseJson(json)],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
      ["/api/v1/types-document", () => reponseJson([])],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const montant = await screen.findByText("Montant de la transaction");
    expect(montant.parentElement?.textContent).toMatch(/13\s790/);
    expect(screen.getByText("Prix total des phases").parentElement?.textContent).toMatch(/0,00/);
    expect(screen.getByText("Montant total sans frais").parentElement?.textContent).toMatch(/12\s300/);
  });

  it("présente les frais de gestion et l'éco-participation en MONTANTS, jamais en taux", async () => {
    // Décision du 2026-10-04 (§5.4.4) : le JSON porte des montants ; un
    // pourcentage n'est qu'une façon de les saisir depuis la carte.
    const json = {
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        transaction: {
          montant: 1805,
          montant_total_sans_frais: 1800,
          montant_frais_gestion: 200,
          montant_eco_participation: 5,
        },
      },
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
      ["/json", () => reponseJson(json)],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
      ["/api/v1/types-document", () => reponseJson([])],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const frais = await screen.findByText("Frais de gestion facturés");
    expect(frais.parentElement?.textContent).toMatch(/200,00\s*€/);
    expect(
      screen.getByText("Éco-participation facturée").parentElement?.textContent,
    ).toMatch(/5,00\s*€/);
    // La carte « Taux » n'a plus d'objet : plus rien ne les présente en pourcentage.
    expect(screen.queryByText("Taux")).toBeNull();
    expect(screen.queryByText("Frais de gestion")).toBeNull();
  });

  it("montre les intervenants des phases, leurs JEH et leur taux de rétribution", async () => {
    const json = {
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        phases: [
          {
            numero: 1,
            titre: "Cadrage",
            description: null,
            nb_jeh: 4,
            prix_jeh: 400,
            prix_phase: 1600,
            date_debut: null,
            date_fin: null,
            intervenants: [{ hubspot_contact_id: "CONTACT-1", nb_jeh: 4 }],
          },
        ],
        totaux: {
          prix_total: 1600,
          nb_jeh_total: 4,
          jeh_par_intervenant: [{ hubspot_contact_id: "CONTACT-1", nb_jeh: 4 }],
        },
        personnes: {
          intervenants: [{ hubspot_contact_id: "CONTACT-1", taux_retribution: 0.55 }],
          clients: [],
        },
        phasage: {
          analyse_id: "an-7",
          applique_le: "2026-09-10T08:00:00Z",
          fichier: "phasage-0421.pdf",
        },
      },
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
      ["/json", () => reponseJson(json)],
      [
        "/api/v1/etudes/intervenants",
        () =>
          reponseJson({
            items: [{ hubspot_contact_id: "CONTACT-1", nom: "Camille Martin" }],
            sources_indisponibles: [],
          }),
      ],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
      ["/api/v1/types-document", () => reponseJson([])],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    // L'intervenant est nommé depuis HubSpot, sous sa phase comme dans « Personnes ».
    await waitFor(() => expect(screen.getAllByText(/Camille Martin/)).toHaveLength(2));
    expect(screen.queryByText("CONTACT-1")).toBeNull();
    // Le taux de rétribution RESTE un pourcentage (§5.4.1), avec les JEH calculés.
    expect(screen.getByText(/55 %\s*de rétribution/)).toBeDefined();
    expect(screen.getByText("Analyse appliquée")).toBeDefined();
    expect(screen.getByText("phasage-0421.pdf")).toBeDefined();
  });

  it("ne montre ni phasage ni rétribution tant qu'aucune analyse n'a été appliquée", async () => {
    // Blocs alimentés par l'analyse du phasage, qui n'a pas encore eu lieu :
    // l'étude n'est pas en défaut, et rien ne doit le laisser croire.
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    expect(await screen.findByText("Phases")).toBeDefined();
    expect(screen.queryByText("Analyse appliquée")).toBeNull();
    // Aucune provenance affichée (ADM-05, interface sobre).
    expect(screen.queryByText("Provenance")).toBeNull();
    expect(screen.queryByText(/% de rétribution/)).toBeNull();
  });

  it("dit qu'un JSON jamais synchronisé ne l'a jamais été, et le tient pour périmé", async () => {
    const { sync: _sync, ...payload } = JSON_ETUDE.payload;
    const json = {
      ...JSON_ETUDE,
      payload,
      fraicheur: { ...JSON_ETUDE.fraicheur, sync_at: null, age_secondes: null, perimee: true },
    };
    simulerEtude({ lecture: () => json });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const derniere = await screen.findByText("Dernière synchronisation");
    expect(derniere.parentElement?.textContent).toContain("Jamais synchronisée");
    expect(screen.getByText("Périmée")).toBeDefined();
  });
});

describe("édition libre du JSON d'étude (MET-17, ADM-05)", () => {
  const CORRIGE = { ...JSON_ETUDE.payload, synthese: { description: "Refonte complète" } };

  it("n'enregistre rien tant que la modification n'est pas confirmée", async () => {
    const { appels, ecritures, simulations } = simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir(CORRIGE);
    enregistrer();

    // Premier temps : le serveur simule. Aucune écriture, et l'écran le montre
    // en demandant confirmation.
    await waitFor(() => expect(simulations).toHaveLength(1));
    expect(
      await screen.findByRole("button", { name: "Confirmer l'enregistrement" }),
    ).toBeDefined();
    expect(screen.getByText("Avant d'enregistrer")).toBeDefined();
    expect(appels.appels.some((appel) => appel.methode === "PUT")).toBe(false);
    expect(ecritures).toHaveLength(0);

    // Second temps : la confirmation, que le serveur EXIGE dans le corps.
    await confirmer();
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]?.confirmation).toBe(true);
    expect(ecritures[0]?.payload).toEqual(CORRIGE);
  });

  it("annonce les incohérences que la modification créerait, sans bloquer (MET-17)", async () => {
    const { ecritures } = simulerEtude({
      simulation: (corps) =>
        reponseJson({
          payload: corps.payload,
          incoherences_prevues: [
            {
              nature: "json_divergent",
              nature_libelle: "JSON corrigé à la main",
              comparaison: [
                {
                  libelle: "Montant de la transaction",
                  etic_docs: "1 900,00 €",
                  hubspot: "1 805,00 €",
                },
              ],
              message: "Resynchronisez l'étude pour reprendre HubSpot.",
              details: {},
            },
          ],
          sources_indisponibles: [],
        }),
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir(CORRIGE);
    enregistrer();

    // Écart et consigne sont ceux du serveur, affichés tels quels, côte à côte.
    expect(await screen.findByText("Montant de la transaction")).toBeDefined();
    expect(screen.getByText("1 900,00 €")).toBeDefined();
    expect(screen.getByText("1 805,00 €")).toBeDefined();
    expect(screen.getByText("Resynchronisez l'étude pour reprendre HubSpot.")).toBeDefined();
    expect(screen.getByText("Cette modification créera une incohérence :")).toBeDefined();

    // Annoncée, jamais bloquante : l'administrateur tranche.
    const confirmation = screen.getByRole("button", {
      name: "Confirmer l'enregistrement",
    }) as HTMLButtonElement;
    expect(confirmation.disabled).toBe(false);
    fireEvent.click(confirmation);
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]?.confirmation).toBe(true);
  });

  it("distingue un contrôle impossible d'une modification sans écart", async () => {
    // `sources_indisponibles` non vide : la liste d'incohérences vide ne veut
    // PAS dire « aucun écart », elle veut dire « on n'a pas pu regarder ».
    simulerEtude({
      simulation: (corps) =>
        reponseJson({
          payload: corps.payload,
          incoherences_prevues: [],
          sources_indisponibles: ["hubspot"],
        }),
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir(CORRIGE);
    enregistrer();

    expect(await screen.findByText(/HubSpot est injoignable/)).toBeDefined();
    expect(screen.getByText(/Le contrôle n'a pas pu avoir lieu/)).toBeDefined();
    // Surtout pas le message rassurant de l'autre cas.
    expect(screen.queryByText(/ne crée aucune incohérence/)).toBeNull();
    // L'enregistrement reste possible : une donnée fausse ne doit pas attendre
    // que HubSpot revienne.
    expect(screen.getByRole("button", { name: "Confirmer l'enregistrement" })).toBeDefined();
  });

  it("dit qu'aucune incohérence n'est créée quand le contrôle a bien eu lieu", async () => {
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir(CORRIGE);
    enregistrer();

    expect(await screen.findByText(/ne crée aucune incohérence/)).toBeDefined();
    expect(screen.queryByText(/injoignable/)).toBeNull();
  });

  it("annonce les champs que le serveur recalculera avant de les appliquer (MET-06)", async () => {
    simulerEtude({
      // Le payload simulé est exactement ce que l'écriture produira : le prix de
      // phase y est recalculé depuis les JEH saisis.
      simulation: (corps) =>
        reponseJson({
          payload: {
            ...corps.payload,
            phases: [{ numero: 1, titre: "Cadrage", nb_jeh: 4, prix_jeh: 400, prix_phase: 1600 }],
          },
          incoherences_prevues: [],
          sources_indisponibles: [],
        }),
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir({
      ...JSON_ETUDE.payload,
      phases: [{ numero: 1, titre: "Cadrage", nb_jeh: 4, prix_jeh: 400, prix_phase: 0 }],
    });
    enregistrer();

    expect(await screen.findByText("phases.0.prix_phase")).toBeDefined();
  });

  it("périme l'annonce dès que la saisie change", async () => {
    // Sans cela, on confirmerait un texte différent de celui qui a été annoncé.
    const { ecritures } = simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = await saisir(CORRIGE);
    enregistrer();
    expect(
      await screen.findByRole("button", { name: "Confirmer l'enregistrement" }),
    ).toBeDefined();

    fireEvent.change(editeur, {
      target: { value: JSON.stringify({ ...CORRIGE, synthese: { description: "Autre chose" } }) },
    });

    expect(screen.queryByRole("button", { name: "Confirmer l'enregistrement" })).toBeNull();
    expect(
      (screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement).disabled,
    ).toBe(false);
    expect(ecritures).toHaveLength(0);
  });

  it("rend un refus de validation champ par champ, avant toute confirmation (MET-07)", async () => {
    const { appels } = simulerEtude({
      simulation: () =>
        reponseErreur("json_schema_invalid", 422, {
          errors: [
            {
              loc: ["phases", 0, "nb_jeh"],
              msg: "Input should be greater than or equal to 0",
              type: "greater_than_equal",
            },
          ],
        }),
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir({ ...JSON_ETUDE.payload, phases: [] });
    enregistrer();

    // Le chemin fautif est affiché : « une erreur est survenue » ne dirait pas
    // quoi corriger.
    expect(await screen.findByText(/phases\.0\.nb_jeh/)).toBeDefined();
    // Et rien n'est proposé à la confirmation : le refus est définitif en l'état.
    expect(screen.queryByRole("button", { name: "Confirmer l'enregistrement" })).toBeNull();
    expect(appels.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("refuse localement un texte qui n'est même pas du JSON", async () => {
    const { appels } = simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = await ouvrirEditeur();
    fireEvent.change(editeur, { target: { value: "{ pas du json" } });

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(appels.appels.some((appel) => appel.methode !== "GET")).toBe(false);
  });

  /**
   * Réponse d'un PUT tel que le serveur la produit : le payload persisté, avec
   * un `sync.synchronise_le` différent de celui chargé. C'est cet horodatage qui
   * fait que l'éditeur se réaligne sur le serveur — et donc qui rend visible (ou
   * non) ce que le serveur a réécrit.
   */
  function reponseEnregistrement() {
    return reponseJson({
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        sync: { synchronise_le: "2026-09-02T11:00:00Z" },
      },
    });
  }

  it("nomme les champs que le serveur a réécrits au lieu de les perdre en silence", async () => {
    // MET-13 : le bloc `etude` est dérivé de la transaction à chaque écriture,
    // donc un `type_contrat` saisi ici est ignoré. Sans ce retour, l'écriture
    // réussit, la saisie disparaît, et l'édition passe pour cassée.
    simulerEtude({ ecriture: reponseEnregistrement });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir({
      ...JSON_ETUDE.payload,
      etude: { ...JSON_ETUDE.payload.etude, type_contrat: "CC" },
    });
    enregistrer();
    await confirmer();

    expect(await screen.findByText("etude.type_contrat")).toBeDefined();
  });

  it("ne signale pas une ligne optionnelle supprimée comme une saisie refusée", async () => {
    // Le serveur renvoie chaque champ optionnel à `null` : supprimer la ligne
    // `"objectifs": null` ne change rien, et le signaler ferait crier au loup à
    // chaque enregistrement.
    simulerEtude({ ecriture: reponseEnregistrement });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir({ ...JSON_ETUDE.payload, synthese: { description: "Refonte du site" } });
    enregistrer();
    await confirmer();

    expect(await screen.findByText("JSON enregistré.")).toBeDefined();
    expect(screen.queryByText("synthese.objectifs")).toBeNull();
  });

  it("conserve une saisie non enregistrée quand on change d'onglet", async () => {
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    fireEvent.change(await ouvrirEditeur(), { target: { value: "{}" } });
    fireEvent.click(screen.getByRole("tab", { name: "Contenu de l'étude" }));
    expect(screen.queryByRole("textbox", { name: "JSON d'étude" })).toBeNull();

    const editeur = (await ouvrirEditeur()) as HTMLTextAreaElement;
    expect(editeur.value).toBe("{}");
  });
});

describe("verrou optimiste de l'édition", () => {
  const CORRIGE = { ...JSON_ETUDE.payload, synthese: { description: "Refonte complète" } };
  /** Microsecondes comprises : c'est la précision du serveur, que `Date` perdrait. */
  const LU = { ...JSON_ETUDE, updated_at: "2026-09-01T10:00:00.123456Z" };
  const ECRIT_DEPUIS = { ...JSON_ETUDE, updated_at: "2026-09-01T10:05:00.654321Z" };

  function conflit() {
    return reponseErreur("conflict", 409, {
      raison: "json_modifie_entre_temps",
      etude_id: 42,
      updated_at_lu: LU.updated_at,
      updated_at_actuel: ECRIT_DEPUIS.updated_at,
    });
  }

  it("renvoie la version lue, telle quelle, à la simulation et à l'enregistrement", async () => {
    const { simulations, ecritures } = simulerEtude({ lecture: () => LU });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir(CORRIGE);
    enregistrer();
    await confirmer();

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(simulations[0]?.updated_at_lu).toBe("2026-09-01T10:00:00.123456Z");
    expect(ecritures[0]?.updated_at_lu).toBe("2026-09-01T10:00:00.123456Z");
  });

  it("propose de recharger quand le serveur refuse une simulation périmée", async () => {
    let lu: unknown = LU;
    const { simulations } = simulerEtude({ lecture: () => lu, simulation: conflit });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = (await saisir(CORRIGE)) as HTMLTextAreaElement;
    lu = ECRIT_DEPUIS;
    enregistrer();

    expect(await screen.findByText(/modifié depuis le début de votre saisie/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Confirmer l'enregistrement" })).toBeNull();
    expect(screen.queryByText(/code : conflict/)).toBeNull();

    // Recharger abandonne la saisie et relit le serveur ; la suivante part de la version neuve.
    fireEvent.click(screen.getByRole("button", { name: "Recharger le JSON" }));
    await waitFor(() => expect(screen.queryByText(/modifié depuis le début/)).toBeNull());
    expect(editeur.value).toBe(JSON.stringify(ECRIT_DEPUIS.payload, null, 2));
    await saisir(CORRIGE);
    enregistrer();
    await waitFor(() => expect(simulations).toHaveLength(2));
    expect(simulations[1]?.updated_at_lu).toBe(ECRIT_DEPUIS.updated_at);
  });

  it("dit le refus d'un enregistrement périmé au lieu d'une erreur générique", async () => {
    simulerEtude({ lecture: () => LU, ecriture: conflit });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    await saisir(CORRIGE);
    enregistrer();
    await confirmer();

    expect(await screen.findByText(/modifié depuis le début de votre saisie/)).toBeDefined();
    expect(screen.getByRole("button", { name: "Recharger le JSON" })).toBeDefined();
    expect(screen.queryByText("Une erreur est survenue")).toBeNull();
  });

  it("signale sans attendre un JSON réécrit pendant la saisie", async () => {
    // Une resynchronisation (ou une application de phasage) écrit le JSON pendant qu'une
    // saisie est en cours : l'enregistrer effacerait cette écriture.
    let lu: unknown = LU;
    const { simulations } = simulerEtude({
      lecture: () => lu,
      resynchronisation: () => {
        lu = ECRIT_DEPUIS;
        return reponseJson(ECRIT_DEPUIS);
      },
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const editeur = (await saisir(CORRIGE)) as HTMLTextAreaElement;
    fireEvent.click(screen.getByRole("button", { name: "Resynchroniser depuis HubSpot" }));

    expect(await screen.findByText(/modifié depuis le début de votre saisie/)).toBeDefined();
    // La saisie reste là, mais ne part plus.
    expect(editeur.value).toBe(JSON.stringify(CORRIGE));
    expect(
      (screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(simulations).toHaveLength(0);
  });
});

describe("incohérences sur la page d'une étude", () => {
  it("affiche le bandeau des incohérences ouvertes (§5.1.1)", async () => {
    simulerEtude({
      incoherences: [
        {
          id: 1,
          nature: "numero_divergent",
          nature_libelle: "Transaction renommée",
          hubspot_deal_id: "DEAL-0421",
          etude_id: 42,
          etude_numero: "0421",
          comparaison: [{ libelle: "Identifiant", etic_docs: "0421", hubspot: "0422" }],
          message: "Corrigez le nom de la transaction dans HubSpot.",
          details: {},
          detectee_at: "2026-09-13T10:00:00Z",
          verifiee_at: "2026-09-13T10:00:00Z",
          levee_at: null,
        },
      ],
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    expect(await screen.findByText("Étude incohérente avec sa transaction HubSpot")).toBeDefined();
    expect(screen.getByText(/Corrigez le nom de la transaction dans HubSpot/)).toBeDefined();
    // L'écart se lit côte à côte : HubSpot à gauche, ETIC Docs à droite.
    const entetes = screen.getAllByRole("columnheader").map((cellule) => cellule.textContent);
    expect(entetes.slice(-2)).toEqual(["HubSpot", "ETIC Docs"]);
    const ligne = screen.getByRole("row", { name: /Identifiant/ });
    const valeurs = within(ligne).getAllByRole("cell").map((cellule) => cellule.textContent);
    expect(valeurs).toEqual(["0422", "0421"]);
    // La resynchronisation est ce qui lève l'incohérence une fois HubSpot corrigé :
    // l'écran ne doit pas la bloquer.
    const resync = screen.getByRole("button", { name: "Resynchroniser depuis HubSpot" });
    expect((resync as HTMLButtonElement).disabled).toBe(false);
  });

  it("avertit d'une vérification des montants impossible, sans bandeau d'incohérence (§15.37)", async () => {
    const message =
      "Vérification des montants impossible : frais de gestion non renseignés dans HubSpot.";
    simulerEtude({
      lecture: () => ({
        ...JSON_ETUDE,
        verification_montants: { message },
      }),
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    expect(await screen.findByText(message)).toBeDefined();
    expect(screen.getByText("Montants non vérifiés")).toBeDefined();
    expect(screen.queryByText("Étude incohérente avec sa transaction HubSpot")).toBeNull();
  });
});

describe("en-tête et suppression d'une étude", () => {
  /** Ouvre la confirmation depuis l'en-tête. */
  async function demanderSuppression() {
    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    return within(screen.getByRole("dialog", { name: "Supprimer l'étude" }));
  }

  it("affiche le titre de l'étude à côté de son identifiant", async () => {
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    expect(await screen.findByRole("heading", { name: "Étude 0421 — Site vitrine" })).toBeDefined();
  });

  it("ne supprime rien sans confirmation, puis revient à la liste", async () => {
    const { appels } = simulerEtude();
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const modale = await demanderSuppression();
    expect(appels.appels.some((a) => a.methode === "DELETE")).toBe(false);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes"));
    const suppressions = appels.appels.filter((a) => a.methode === "DELETE");
    expect(suppressions).toHaveLength(1);
    expect(suppressions[0].url).not.toContain("confirmation");
    // Case décochée par défaut : le dossier Drive reste en place.
    expect(suppressions[0].url).not.toContain("corbeille_drive");
  });

  it("met le dossier Drive à la corbeille quand l'administrateur le demande", async () => {
    const { appels } = simulerEtude();
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const modale = await demanderSuppression();
    const caseDrive = modale.getByRole("checkbox", { name: /dossier Drive/ });
    expect((caseDrive as HTMLInputElement).checked).toBe(false);
    fireEvent.click(caseDrive);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes"));
    const suppression = appels.appels.find((a) => a.methode === "DELETE");
    expect(suppression?.url).toContain("corbeille_drive=true");
  });

  it("annule sans rien envoyer", async () => {
    const { appels } = simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Annuler" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(appels.appels.some((a) => a.methode === "DELETE")).toBe(false);
  });

  it("redemande avec le nombre de documents, puis confirme", async () => {
    const { appels } = simulerEtude({
      suppression: (url) =>
        url.includes("confirmation=true")
          ? new Response(null, { status: 204 })
          : reponseErreur("validation_error", 422, {
              errors: [
                { loc: ["query", "confirmation"], type: "confirmation_requise", msg: "Refus." },
              ],
              documents: 3,
            }),
    });
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    expect(await modale.findByText(/référence 3 documents/)).toBeDefined();
    // La question reformulée n'est pas une erreur : aucun bandeau d'échec.
    expect(modale.queryByText(/Refus : validation_error/)).toBeNull();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer quand même" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes"));
    const suppressions = appels.appels.filter((a) => a.methode === "DELETE");
    expect(suppressions.map((a) => a.url.includes("confirmation=true"))).toEqual([false, true]);
  });

  it("affiche dans la boîte un refus ferme, sans proposer de forcer", async () => {
    simulerEtude({
      suppression: () => reponseErreur("conflict", 409, { bons_de_commande: ["04211"] }),
    });
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", "etudes/:id");

    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    expect(await modale.findByText(/Refus : conflict/)).toBeDefined();
    expect(modale.queryByRole("button", { name: "Supprimer quand même" })).toBeNull();
    expect(router.state.location.pathname).toBe("/etudes/42");
  });
});
