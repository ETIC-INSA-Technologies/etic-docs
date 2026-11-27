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
import { coche, inactif } from "@etic-insa/ui/test/controles";
import {
  ANALYSE,
  ETAT_PHASAGE_VIDE,
  ETUDE,
  JSON_ETUDE,
  MEMBRE_MANAGE,
  carteDe,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

/** Le patron de la route de la fiche : ses onglets ont chacun leur adresse. */
const MOTIF = "etudes/:id/:onglet?";

/** La fiche de l'étude 42, dans un routeur qui connaît aussi la liste (où la suppression et
 *  une navigation retenue mènent). */
function rendrePageEtude(chemin = "/etudes/42") {
  return rendrePage(<EtudeDetailPage />, chemin, MOTIF);
}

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
  phasage = ETAT_PHASAGE_VIDE,
  corrections = [],
  correction = () => reponseJson(ETUDE),
  dossierDrive = () => reponseJson({ lien: null }),
  fraisLus = () => reponseJson(FRAIS),
  fraisFixes = () => reponseJson(FRAIS),
  tauxLus = () => reponseJson(fenetreTaux(55)),
  tauxConfirmes = () => reponseJson(fenetreTaux(55)),
  contenu = null,
  contenuCorrige = () => reponseJson({ corrections: contenu, incoherences_creees: [] }),
}: {
  /** Ce que « Corriger » de l'Aperçu pré-remplit ; `null` : rien à corriger. Une fonction est
   *  appelée à chaque lecture (le contenu change en cours de test ; une `Response` est servie
   *  telle quelle). */
  contenu?: unknown;
  contenuCorrige?: () => Response;
  corrections?: unknown[];
  correction?: () => Response;
  dossierDrive?: () => Response;
  fraisLus?: () => Response;
  fraisFixes?: () => Response;
  tauxLus?: () => Response;
  tauxConfirmes?: () => Response;
  /** État du phasage servi à la fiche (« À traiter », onglet Phasage). */
  phasage?: unknown;
  simulation?: (corps: Ecriture) => Response;
  ecriture?: (corps: Ecriture) => Response;
  incoherences?: unknown[];
  /** JSON servi par chaque `GET /json` : une fonction, pour le faire changer en cours de test ;
   *  une `Response` est servie telle quelle (un 404 : l'étude n'a pas encore de JSON). */
  lecture?: () => unknown;
  resynchronisation?: () => Response;
  /** Réponse à `DELETE /etudes/42`, selon son URL (paramètre `confirmation`). */
  suppression?: (url: string) => Response;
} = {}) {
  const ecritures: Ecriture[] = [];
  const simulations: Ecriture[] = [];
  const correctionsAppliquees: unknown[] = [];
  const fraisEcrits: unknown[] = [];
  const tauxEcrits: unknown[] = [];
  const contenusCorriges: unknown[] = [];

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
        if (init?.method !== "PUT") {
          const lu = lecture();
          return lu instanceof Response ? lu : reponseJson(lu);
        }
        const corps = JSON.parse(String(init.body)) as Ecriture;
        ecritures.push(corps);
        return ecriture ? ecriture(corps) : reponseJson(JSON_ETUDE);
      },
    ],
    // Onglet « Analyse » (ADM-06) : l'étude n'a pas d'analyse, ce qui
    // est le cas de départ et non une erreur.
    ["/api/v1/phasage", () => reponseJson(phasage)],
    // Actions de la carte depuis l'admin (ADM-06), déclarées avant `/api/v1/etudes/42`.
    [
      "/contenu/correction",
      (_url, init) => {
        if (init?.method !== "POST") {
          if (typeof contenu !== "function") return reponseJson({ corrections: contenu });
          const lu = (contenu as () => unknown)();
          return lu instanceof Response ? lu : reponseJson({ corrections: lu });
        }
        contenusCorriges.push(JSON.parse(String(init.body)) as unknown);
        return contenuCorrige();
      },
    ],
    ["/corrections", () => reponseJson(corrections)],
    ["/corriger", (_url, init) => {
      correctionsAppliquees.push(JSON.parse(String(init?.body)) as unknown);
      return correction();
    }],
    ["/dossier-drive", () => dossierDrive()],
    ["/frais/lecture", () => fraisLus()],
    ["/frais", (_url, init) => {
      fraisEcrits.push(JSON.parse(String(init?.body)) as unknown);
      return fraisFixes();
    }],
    ["/retribution/lecture", () => tauxLus()],
    ["/retribution", (_url, init) => {
      tauxEcrits.push(JSON.parse(String(init?.body)) as unknown);
      return tauxConfirmes();
    }],
    [
      "/api/v1/etudes/42",
      (url, init) => (init?.method === "DELETE" ? suppression(url) : reponseJson(ETUDE)),
    ],
    // Onglet « Génération » (ADM-06) : le référentiel est une liste NUE au contrat, pas une
    // page — la réponse par défaut du harnais ne conviendrait pas.
    ["/api/v1/types-document", () => reponseJson([])],
  ]);

  return {
    appels,
    ecritures,
    simulations,
    correctionsAppliquees,
    fraisEcrits,
    tauxEcrits,
    contenusCorriges,
  };
}

/** Frais servis : 1 000 € sans frais tirés du phasage, règles par défaut (15 % et 3 %). */
const FRAIS = {
  prix_sans_frais: 1000,
  source_prix_sans_frais: "phasage",
  montant_transaction: 1000,
  regles_enregistrees: false,
  frais_gestion: {
    montant: null,
    pourcentage_defaut: 15,
    regle: { mode: "pourcentage", valeur: 15, provenance: "defaut" },
  },
  eco_participation: {
    montant: null,
    pourcentage_defaut: 3,
    regle: { mode: "pourcentage", valeur: 3, provenance: "defaut" },
  },
};

/** Taux servis pour l'intervenant CONTACT-1, aux seuils usuels de 50 à 60 %. */
function fenetreTaux(taux: number | null, inhabituel = false) {
  return {
    etude_id: 42,
    message_inhabituel: "Un taux hors de 50 à 60 % est inhabituel : vérifiez-le.",
    seuil_usuel_min_pourcent: 50,
    seuil_usuel_max_pourcent: 60,
    taux: [{ hubspot_contact_id: "CONTACT-1", taux_pourcent: taux, nb_jeh: 4, inhabituel }],
  };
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

/** Premier temps : la vérification, qui ne fait que simuler (« Enregistrer » serait faux). */
function enregistrer() {
  fireEvent.click(screen.getByRole("button", { name: "Vérifier les modifications" }));
}

async function confirmer() {
  fireEvent.click(await screen.findByRole("button", { name: "Confirmer l'enregistrement" }));
}

describe("contenu d'une étude", () => {
  /** La fiche de l'étude 42, sur un JSON dont seuls la transaction et les totaux changent. */
  function rendreChiffres(transaction: Record<string, unknown>, prixTotal: number) {
    const json = {
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        transaction,
        totaux: { prix_total: prixTotal, nb_jeh_total: 10 },
      },
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
      ["/json", () => reponseJson(json)],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
      ["/api/v1/types-document", () => reponseJson([])],
      ["/api/v1/phasage", () => reponseJson(ETAT_PHASAGE_VIDE)],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);
  }

  it("ne répète pas le prix des phases quand il concorde avec le montant sans frais", async () => {
    // Les phases totalisent le montant SANS frais : le montant total, frais compris, en
    // diffère dès qu'il y a des frais, sans que ce soit un écart.
    rendreChiffres({ montant: 4032, montant_total_sans_frais: 3600 }, 3600.004);

    const montant = await screen.findByText("Montant total");
    expect(montant.parentElement?.textContent).toMatch(/4\s032/);
    expect(montant.parentElement?.textContent).not.toMatch(/Concorde/);
    expect(screen.queryByText("Prix total des phases")).toBeNull();
    expect(screen.getByText("Nombre total de JEH")).toBeDefined();
    expect(screen.queryByText("Nombre de phases")).toBeNull();
  });

  it("sans montant sans frais, compare le prix des phases au montant total", async () => {
    // Étude sans frais dont HubSpot ne renseigne pas le montant sans frais : le même chiffre
    // n'est pas affiché deux fois.
    rendreChiffres({ montant: 3600 }, 3600);

    const montant = await screen.findByText("Montant total");
    expect(montant.parentElement?.textContent).toMatch(/3\s600/);
    expect(screen.queryByText("Prix total des phases")).toBeNull();
  });

  it("sans montant sans frais, affiche le prix des phases qui diffère du montant total", async () => {
    rendreChiffres({ montant: 4032 }, 3600);

    expect(
      (await screen.findByText("Prix total des phases")).parentElement?.textContent,
    ).toMatch(/3\s600/);
  });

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
      ["/api/v1/phasage", () => reponseJson(ETAT_PHASAGE_VIDE)],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const montant = await screen.findByText("Montant total");
    expect(montant.parentElement?.textContent).toMatch(/13\s790/);
    expect(screen.getByText("Prix total des phases").parentElement?.textContent).toMatch(/phases0\s€$/);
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
      ["/api/v1/phasage", () => reponseJson(ETAT_PHASAGE_VIDE)],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const frais = await screen.findByText("Frais de gestion facturés");
    expect(frais.parentElement?.textContent).toMatch(/facturés200\s€$/);
    expect(
      screen.getByText("Éco-participation facturée").parentElement?.textContent,
    ).toMatch(/facturée5\s€$/);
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
      ["/api/v1/phasage", () => reponseJson(ETAT_PHASAGE_VIDE)],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
      ["/api/v1/types-document", () => reponseJson([])],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    // L'intervenant est nommé depuis HubSpot, sous sa phase comme dans « Personnes ».
    await waitFor(() => expect(screen.getAllByText(/Camille Martin/)).toHaveLength(2));
    expect(screen.queryByText("CONTACT-1")).toBeNull();
    // Le taux de rétribution RESTE un pourcentage (§5.4.1), avec les JEH calculés.
    expect(screen.getByText(/55 %\s*de rétribution/)).toBeDefined();
    expect(screen.getByText("Analyse appliquée")).toBeDefined();
    expect(screen.getByText("phasage-0421.pdf")).toBeDefined();
  });

  /** La fiche de l'étude 42, avec deux clients, et la lecture de leurs noms. */
  function rendreClients(clients: () => Response) {
    const json = {
      ...JSON_ETUDE,
      payload: {
        ...JSON_ETUDE.payload,
        personnes: {
          intervenants: [],
          clients: [{ hubspot_contact_id: "215" }, { hubspot_contact_id: "216" }],
        },
      },
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson({ items: [], total: 0, limit: 50, offset: 0 })],
      ["/json", () => reponseJson(json)],
      ["/api/v1/etudes/42/clients", clients],
      ["/api/v1/phasage", () => reponseJson(ETAT_PHASAGE_VIDE)],
      ["/api/v1/etudes/42", () => reponseJson(ETUDE)],
      ["/api/v1/types-document", () => reponseJson([])],
    ]);
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);
  }

  it("nomme les clients depuis HubSpot, un contact inconnu par son identifiant", async () => {
    rendreClients(() =>
      reponseJson({
        items: [
          { hubspot_contact_id: "215", nom: "Claire Dubois" },
          { hubspot_contact_id: "216", nom: null },
        ],
        sources_indisponibles: [],
      }),
    );

    expect(await screen.findByText("Claire Dubois")).toBeDefined();
    expect(screen.getByText("Contact HubSpot 216")).toBeDefined();
    expect(screen.queryByText("Contact HubSpot 215")).toBeNull();
  });

  it("désigne les clients par leur identifiant quand HubSpot ne répond pas", async () => {
    rendreClients(() => reponseErreur("integration_error", 502));

    expect(await screen.findByText("Contact HubSpot 215")).toBeDefined();
    expect(screen.getByText("Contact HubSpot 216")).toBeDefined();
    expect(screen.getByText("Montant total")).toBeDefined();
  });

  it("ne montre ni phasage ni rétribution tant qu'aucune analyse n'a été appliquée", async () => {
    // Blocs alimentés par l'analyse du phasage, qui n'a pas encore eu lieu :
    // l'étude n'est pas en défaut, et rien ne doit le laisser croire.
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
      fraicheur: { sync_at: null },
    };
    simulerEtude({ lecture: () => json });
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    // Dans l'en-tête, un état de fraîcheur en avertissement : jamais « À jour », et pas de
    // « Synchronisée il y a… ».
    expect(await screen.findByText("Jamais synchronisée")).toBeDefined();
    expect(screen.queryByText("À jour")).toBeNull();
    expect(screen.queryByText(/Synchronisée il y a/)).toBeNull();
  });
});

describe("étude sans JSON d'étude", () => {
  const SANS_JSON = () => reponseErreur("not_found", 404, { etude_id: 42 });

  it("dit ce qui manque et mène au dépôt du phasage, sans bandeau d'erreur", async () => {
    simulerEtude({ lecture: SANS_JSON });
    rendrePageEtude();

    // L'onglet JSON, monté mais masqué, porte le même état : on lit l'onglet affiché.
    const apercu = await screen.findByRole("tabpanel");
    expect(await within(apercu).findByText("Pas encore de JSON d'étude")).toBeTruthy();
    // Un 404 attendu n'est pas une panne : ni bandeau, ni « Réessayer », ni code technique.
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
    expect(screen.queryByText(/not_found/)).toBeNull();
    const lien = await within(apercu).findByRole("link", { name: "Déposer un document" });
    expect(lien.getAttribute("href")).toBe("/etudes/42/phasage");

    // L'onglet JSON d'étude dit la même chose, au lieu d'un éditeur vide.
    fireEvent.click(screen.getByRole("tab", { name: "JSON d'étude" }));
    const onglet = await screen.findByRole("tabpanel", { name: "JSON d'étude" });
    expect(within(onglet).getByText("Pas encore de JSON d'étude")).toBeTruthy();
    expect(within(onglet).queryByRole("textbox")).toBeNull();
  });

  it("propose de synchroniser une convention cadre, qui n'a pas de phasage", async () => {
    let json: () => unknown = SANS_JSON;
    simulerEtude({
      lecture: () => json(),
      phasage: { ...ETAT_PHASAGE_VIDE, phasage_attendu: false },
      resynchronisation: () => {
        json = () => JSON_ETUDE;
        return reponseJson(JSON_ETUDE);
      },
    });
    rendrePageEtude();

    const apercu = await screen.findByRole("tabpanel");
    expect(
      await within(apercu).findByText("Il se remplit à la synchronisation avec HubSpot."),
    ).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Déposer un document" })).toBeNull();
    fireEvent.click(await within(apercu).findByRole("button", { name: "Synchroniser" }));
    await waitFor(() => expect(screen.queryByText("Pas encore de JSON d'étude")).toBeNull());
  });
});

describe("erreurs sans code technique", () => {
  it("montre le message d'un refus, jamais son code", async () => {
    simulerEtude({
      resynchronisation: () =>
        reponseJson(
          {
            error: {
              code: "external_service_unavailable",
              message: "HubSpot ne répond pas.",
              details: {},
            },
          },
          503,
        ),
    });
    rendrePageEtude();

    fireEvent.click(await screen.findByRole("button", { name: "Synchroniser" }));
    const bandeau = await screen.findByRole("alert");
    expect(bandeau.textContent).toContain("HubSpot ne répond pas.");
    expect(bandeau.textContent).not.toContain("external_service_unavailable");
  });
});

describe("édition libre du JSON d'étude (MET-17, ADM-05)", () => {
  const CORRIGE = { ...JSON_ETUDE.payload, synthese: { description: "Refonte complète" } };

  it("n'enregistre rien tant que la modification n'est pas confirmée", async () => {
    const { appels, ecritures, simulations } = simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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

  it("avertit qu'une valeur venue de HubSpot sera réécrite, sans bloquer", async () => {
    const { ecritures } = simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const modifie = {
      ...JSON_ETUDE.payload,
      transaction: { ...JSON_ETUDE.payload.transaction, montant: 4200 },
    };
    await saisir(modifie);
    enregistrer();

    expect(
      await screen.findByText(/Ces valeurs viennent de HubSpot et seront réécrites/),
    ).toBeDefined();
    expect(screen.getByText("transaction.montant")).toBeDefined();
    expect(screen.getByText(/Écrire dans HubSpot/)).toBeDefined();

    await confirmer();
    await waitFor(() => expect(ecritures).toHaveLength(1));
  });

  it("n'avertit pas d'une modification hors des blocs HubSpot", async () => {
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    await saisir(CORRIGE);
    enregistrer();

    await screen.findByRole("button", { name: "Confirmer l'enregistrement" });
    expect(screen.queryByText(/Ces valeurs viennent de HubSpot/)).toBeNull();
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
                  libelle: "Montant total",
                  etic_docs: "1 900 €",
                  hubspot: "1 805 €",
                },
              ],
              message: "Resynchronisez l'étude pour reprendre HubSpot.",
              details: {},
            },
          ],
          sources_indisponibles: [],
        }),
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    await saisir(CORRIGE);
    enregistrer();

    // Écart et consigne sont ceux du serveur, affichés tels quels, côte à côte.
    expect(await screen.findByText("Montant total")).toBeDefined();
    expect(screen.getByText("1 900 €")).toBeDefined();
    expect(screen.getByText("1 805 €")).toBeDefined();
    expect(screen.getByText("Resynchronisez l'étude pour reprendre HubSpot.")).toBeDefined();
    expect(screen.getByText("Cette modification créera 1 incohérence :")).toBeDefined();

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const editeur = await saisir(CORRIGE);
    enregistrer();
    expect(
      await screen.findByRole("button", { name: "Confirmer l'enregistrement" }),
    ).toBeDefined();

    fireEvent.change(editeur, {
      target: { value: JSON.stringify({ ...CORRIGE, synthese: { description: "Autre chose" } }) },
    });

    expect(screen.queryByRole("button", { name: "Confirmer l'enregistrement" })).toBeNull();
    expect(inactif(screen.getByRole("button", { name: "Vérifier les modifications" }))).toBe(
      false,
    );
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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    await saisir({ ...JSON_ETUDE.payload, synthese: { description: "Refonte du site" } });
    enregistrer();
    await confirmer();

    expect(await screen.findByText("JSON enregistré.")).toBeDefined();
    expect(screen.queryByText("synthese.objectifs")).toBeNull();
  });

  it("conserve une saisie non enregistrée quand on change d'onglet", async () => {
    simulerEtude();
    const { router } = rendrePageEtude();
    fireEvent.change(await ouvrirEditeur(), { target: { value: "{}" } });
    // Changer d'onglet change d'adresse, sans quitter la fiche : rien n'est retenu.
    fireEvent.click(screen.getByRole("tab", { name: "Aperçu" }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/42"));
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(screen.getByRole("tab", { name: "Aperçu", selected: true })).toBeDefined();

    const editeur = (await ouvrirEditeur()) as HTMLTextAreaElement;
    expect(router.state.location.pathname).toBe("/etudes/42/json");
    expect(editeur.value).toBe("{}");
  });

  it("retient une navigation qui quitterait la fiche avec une saisie non enregistrée", async () => {
    simulerEtude();
    const { router } = rendrePageEtude();

    fireEvent.change(await ouvrirEditeur(), { target: { value: "{}" } });
    void router.navigate("/etudes");

    // La garde demande : rester garde la saisie et l'adresse.
    const garde = await screen.findByRole("alertdialog");
    fireEvent.click(within(garde).getByRole("button", { name: /Rester/ }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/etudes/42/json");
    expect((screen.getByRole("textbox", { name: "JSON d'étude" }) as HTMLTextAreaElement).value).toBe(
      "{}",
    );

    // Quitter, la seconde fois, laisse partir.
    void router.navigate("/etudes");
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", { name: /Quitter/ }),
    );
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes"));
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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const editeur = (await saisir(CORRIGE)) as HTMLTextAreaElement;
    fireEvent.click(screen.getByRole("button", { name: "Synchroniser" }));

    expect(await screen.findByText(/modifié depuis le début de votre saisie/)).toBeDefined();
    // La saisie reste là, mais ne part plus.
    expect(editeur.value).toBe(JSON.stringify(CORRIGE));
    expect(inactif(screen.getByRole("button", { name: "Vérifier les modifications" }))).toBe(
      true,
    );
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
          reparation_contenu: null,
          destination: null,
          resynchronisable: false,
          contacts_a_associer: [],
          detectee_at: "2026-09-13T10:00:00Z",
          verifiee_at: "2026-09-13T10:00:00Z",
          levee_at: null,
        },
      ],
    });
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    // Un seul bloc « À traiter », avec la nature de l'incohérence. Le lien de la transaction,
    // où se corrige l'écart, n'est qu'une fois sur la page : dans l'en-tête (R16).
    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(within(aTraiter).getByText("Transaction renommée")).toBeDefined();
    expect(within(aTraiter).queryByRole("link")).toBeNull();
    expect(
      screen
        .getAllByRole("link")
        .filter((lien) => lien.getAttribute("href") === ETUDE.lien_hubspot),
    ).toHaveLength(1);
    expect(screen.getByText(/Corrigez le nom de la transaction dans HubSpot/)).toBeDefined();
    // L'écart se lit côte à côte : HubSpot à gauche, ETIC Docs à droite.
    const entetes = screen.getAllByRole("columnheader").map((cellule) => cellule.textContent);
    expect(entetes.slice(-2)).toEqual(["HubSpot", "ETIC Docs"]);
    const ligne = screen.getByRole("row", { name: /Identifiant/ });
    const valeurs = within(ligne).getAllByRole("cell").map((cellule) => cellule.textContent);
    expect(valeurs).toEqual(["0422", "0421"]);
    // La resynchronisation est ce qui lève l'incohérence une fois HubSpot corrigé :
    // l'écran ne doit pas la bloquer.
    const resync = screen.getByRole("button", { name: "Synchroniser" });
    expect(inactif(resync)).toBe(false);
  });

  it("dit dans « À traiter » une analyse du phasage qui attend, avec le lien vers l'onglet", async () => {
    simulerEtude({
      phasage: {
        ...ETAT_PHASAGE_VIDE,
        analyse: { ...ANALYSE, etat: "en_attente", etat_libelle: "En attente" },
      },
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(within(aTraiter).getByText("Analyse : en attente")).toBeDefined();
    expect(within(aTraiter).getByRole("link", { name: /Ouvrir l'analyse/ })).toHaveProperty(
      "href",
      expect.stringContaining("/etudes/42/phasage"),
    );
  });

  it("dit dans « À traiter » un contexte manquant, avec le lien vers l'import", async () => {
    simulerEtude({ lecture: () => ({ ...JSON_ETUDE, contexte_manquant: true }) });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(within(aTraiter).getByText("Contexte manquant")).toBeDefined();
    expect(within(aTraiter).getByRole("link", { name: "Importer le contexte" })).toHaveProperty(
      "href",
      expect.stringContaining("/etudes/42/phasage"),
    );
  });

  it("tait le contexte manquant sur l'onglet Analyse, qui l'importe", async () => {
    // Jamais synchronisé : son badge dit le JSON lu, sans quoi l'absence ne prouverait rien.
    simulerEtude({
      lecture: () => ({ ...JSON_ETUDE, fraicheur: { sync_at: null }, contexte_manquant: true }),
    });
    rendrePageEtude("/etudes/42/phasage");

    expect(await screen.findByText("Jamais synchronisée")).toBeDefined();
    expect(screen.queryByText("Contexte manquant")).toBeNull();
  });

  it("tait le contexte manquant quand une analyse attend une décision", async () => {
    simulerEtude({
      lecture: () => ({ ...JSON_ETUDE, contexte_manquant: true }),
      phasage: {
        ...ETAT_PHASAGE_VIDE,
        analyse: { ...ANALYSE, etat: "en_attente", etat_libelle: "En attente" },
      },
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(within(aTraiter).getByText("Analyse : en attente")).toBeDefined();
    expect(within(aTraiter).queryByText("Contexte manquant")).toBeNull();
  });

  it("n'affiche pas de bloc « À traiter » quand rien n'attend", async () => {
    simulerEtude();
    rendrePageEtude();

    expect(await screen.findByText("Phases")).toBeDefined();
    expect(screen.queryByText("À traiter")).toBeNull();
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
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    expect(await screen.findByText(message)).toBeDefined();
    expect(screen.getByText("Montants non vérifiés")).toBeDefined();
    // Un avertissement dans « À traiter », pas une incohérence.
    expect(screen.queryByRole("table")).toBeNull();
  });
});

describe("en-tête et suppression d'une étude", () => {
  /** Ouvre la confirmation depuis l'en-tête. */
  /** Supprimer est rare et destructif : dans « Plus d'actions » de l'en-tête. */
  async function demanderSuppression() {
    fireEvent.click(await screen.findByRole("button", { name: "Plus d'actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Supprimer l'étude" }));
    return within(await screen.findByRole("alertdialog", { name: "Supprimer l'étude" }));
  }

  it("affiche le titre de l'étude à côté de son identifiant", async () => {
    simulerEtude();
    rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    expect(await screen.findByRole("heading", { name: "0421 - Site vitrine" })).toBeDefined();
  });

  it("dit l'étude introuvable une seule fois, avec un retour à la liste", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/42", () => reponseErreur("not_found", 404)],
    ]);
    rendrePageEtude();

    expect(await screen.findByText(/Étude introuvable/)).toBeDefined();
    expect(screen.getAllByText(/introuvable/i)).toHaveLength(1);
    expect(screen.getByRole("link", { name: /Retour aux études/ })).toBeDefined();
    expect(screen.queryByRole("button", { name: "Synchroniser" })).toBeNull();
  });

  it("ouvre l'onglet que l'adresse désigne, et ramène une adresse inconnue à l'aperçu", async () => {
    simulerEtude();
    const { router } = rendrePageEtude("/etudes/42/json");

    expect(await screen.findByRole("textbox", { name: "JSON d'étude" })).toBeDefined();
    expect(screen.getByRole("tab", { name: "JSON d'étude", selected: true })).toBeDefined();

    await router.navigate("/etudes/42/inconnu");
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/42"));
    // L'aperçu n'a qu'une adresse.
    await router.navigate("/etudes/42/apercu");
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/42"));
  });

  it("mène « Nouveau document » à la page de génération", async () => {
    simulerEtude();
    rendrePageEtude();

    expect(await screen.findByRole("link", { name: "Nouveau document" })).toHaveProperty(
      "href",
      expect.stringContaining("/etudes/42/documents/nouveau"),
    );
  });

  it("ne supprime rien sur « Annuler » ni sans confirmation, puis revient à la liste", async () => {
    const { appels } = simulerEtude();
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    fireEvent.click((await demanderSuppression()).getByRole("button", { name: "Annuler" }));
    expect(screen.queryByRole("dialog")).toBeNull();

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
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const modale = await demanderSuppression();
    const caseDrive = modale.getByRole("checkbox", { name: /dossier Drive/ });
    expect(coche(caseDrive)).toBe(false);
    fireEvent.click(caseDrive);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes"));
    const suppression = appels.appels.find((a) => a.methode === "DELETE");
    expect(suppression?.url).toContain("corbeille_drive=true");
  });

  it("revient à la liste après suppression, sans retenir une saisie du JSON devenue sans objet", async () => {
    simulerEtude();
    const { router } = rendrePageEtude();

    fireEvent.change(await ouvrirEditeur(), { target: { value: "{}" } });
    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes"));
    expect(screen.queryByText(/Quitter la fiche perdra/)).toBeNull();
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
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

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
    const { router } = rendrePage(<EtudeDetailPage />, "/etudes/42", MOTIF);

    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    expect(await modale.findByText(/Refus : conflict/)).toBeDefined();
    expect(modale.queryByRole("button", { name: "Supprimer quand même" })).toBeNull();
    expect(router.state.location.pathname).toBe("/etudes/42");
  });
});

describe("dossier Drive de l'étude (ADM-06)", () => {
  it("met le lien du dossier dans l'en-tête quand il existe", async () => {
    simulerEtude({
      dossierDrive: () => reponseJson({ lien: "https://drive.google.com/drive/folders/d-42" }),
    });
    rendrePageEtude();

    expect(await screen.findByRole("link", { name: /Dossier Drive/ })).toHaveProperty(
      "href",
      "https://drive.google.com/drive/folders/d-42",
    );
  });

  it("n'affiche rien quand le dossier n'existe pas encore, ni quand Drive ne répond pas", async () => {
    for (const reponse of [
      () => reponseJson({ lien: null }),
      () => reponseErreur("external_service_unavailable", 502),
    ]) {
      const { appels, unmount } = (() => {
        const simulation = simulerEtude({ dossierDrive: reponse });
        return { ...simulation, ...rendrePageEtude() };
      })();
      expect(await screen.findByText("Phases")).toBeDefined();
      await waitFor(() =>
        expect(appels.appels.some(({ url }) => url.includes("/dossier-drive"))).toBe(true),
      );
      expect(screen.queryByRole("link", { name: /Dossier Drive/ })).toBeNull();
      expect(screen.queryByText(/external_service_unavailable/)).toBeNull();
      // Cherché, jamais créé : seule la lecture part.
      expect(
        appels.appels.filter(({ url }) => url.includes("/dossier-drive")).map((a) => a.methode),
      ).toEqual(["GET"]);
      unmount();
    }
  });
});

describe("correction d'une incohérence depuis « À traiter » (ADM-06)", () => {
  const RENOMMEE = {
    id: 1,
    nature: "numero_divergent",
    nature_libelle: "Transaction renommée",
    hubspot_deal_id: "DEAL-0421",
    etude_id: 42,
    etude_numero: "0421",
    comparaison: [],
    message: "Le nom de la transaction donne 0422.",
    details: {},
    reparation_contenu: null,
    destination: null,
    resynchronisable: false,
    contacts_a_associer: [],
    detectee_at: "2026-09-13T10:00:00Z",
    verifiee_at: "2026-09-13T10:00:00Z",
    levee_at: null,
  };
  const PROPOSEE = {
    hubspot_deal_id: "DEAL-0421",
    action: "aligner_etude",
    action_libelle: "Aligner sur HubSpot",
    libelle: "Renuméroter l'étude en 0422",
    incoherences_levees: [1],
  };

  async function demanderCorrection() {
    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    fireEvent.click(await within(aTraiter).findByRole("button", { name: "Aligner sur HubSpot" }));
    return within(await screen.findByRole("alertdialog", { name: "Aligner sur HubSpot" }));
  }

  it("dit l'effet de la correction, n'envoie rien sur « Annuler », l'applique après confirmation", async () => {
    const simulation = simulerEtude({ incoherences: [RENOMMEE], corrections: [PROPOSEE] });
    rendrePageEtude();

    fireEvent.click((await demanderCorrection()).getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());

    const dialogue = await demanderCorrection();
    expect(dialogue.getByText("Renuméroter l'étude en 0422")).toBeDefined();
    expect(simulation.correctionsAppliquees).toEqual([]);

    fireEvent.click(dialogue.getByRole("button", { name: "Aligner sur HubSpot" }));

    expect(await screen.findByText("Correction appliquée.")).toBeDefined();
    expect(simulation.correctionsAppliquees).toEqual([
      { hubspot_deal_id: "DEAL-0421", action: "aligner_etude" },
    ]);
  });

  it("porte plusieurs boutons sur une ligne, chacun avec sa propre action", async () => {
    const ECRIRE = {
      hubspot_deal_id: "DEAL-0421",
      action: "ecrire_type_hubspot",
      action_libelle: "Écrire le type dans HubSpot",
      libelle: "Écrire le type CE dans HubSpot",
      detail: "Sera écrit dans HubSpot : type de contrat CE.",
      incoherences_levees: [1],
    };
    const simulation = simulerEtude({
      incoherences: [RENOMMEE],
      corrections: [PROPOSEE, ECRIRE],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    await within(aTraiter).findByRole("button", { name: "Aligner sur HubSpot" });
    fireEvent.click(within(aTraiter).getByRole("button", { name: "Écrire le type dans HubSpot" }));
    const dialogue = within(
      await screen.findByRole("alertdialog", { name: "Écrire le type dans HubSpot" }),
    );
    expect(dialogue.getByText("Sera écrit dans HubSpot : type de contrat CE.")).toBeDefined();
    fireEvent.click(dialogue.getByRole("button", { name: "Écrire le type dans HubSpot" }));

    expect(await screen.findByText("Correction appliquée.")).toBeDefined();
    expect(simulation.correctionsAppliquees).toEqual([
      { hubspot_deal_id: "DEAL-0421", action: "ecrire_type_hubspot" },
    ]);
  });

  it("dit d'une autre ligne qu'elle est levée par la même correction", async () => {
    const TYPE = { ...RENOMMEE, id: 2, nature: "type_contradictoire", nature_libelle: "Type" };
    simulerEtude({
      incoherences: [RENOMMEE, TYPE],
      corrections: [{ ...PROPOSEE, incoherences_levees: [1, 2] }],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(await within(aTraiter).findAllByRole("button", { name: "Aligner sur HubSpot" })).toHaveLength(1);
    expect(within(aTraiter).getAllByText(/Levée aussi par/)).toHaveLength(1);
  });

  it("affiche le refus dans la confirmation, sans son code", async () => {
    simulerEtude({
      incoherences: [RENOMMEE],
      corrections: [PROPOSEE],
      correction: () =>
        reponseJson(
          { error: { code: "conflict", message: "L'étude est déjà alignée.", details: {} } },
          409,
        ),
    });
    rendrePageEtude();

    const dialogue = await demanderCorrection();
    fireEvent.click(dialogue.getByRole("button", { name: "Aligner sur HubSpot" }));

    expect(await dialogue.findByText("L'étude est déjà alignée.")).toBeDefined();
    expect(dialogue.queryByText("conflict")).toBeNull();
    expect(screen.queryByText("Correction appliquée.")).toBeNull();
  });

  it("met le bouton sur la ligne que le serveur dit levée, nommé d'après la correction", async () => {
    const MONTANT = {
      ...RENOMMEE,
      id: 2,
      nature: "montant_incoherent",
      nature_libelle: "Montant incohérent",
    };
    simulerEtude({
      incoherences: [RENOMMEE, MONTANT],
      corrections: [
        {
          hubspot_deal_id: "DEAL-0421",
          action: "aligner_montants",
          action_libelle: "Aligner les montants",
          libelle: "Écrire dans HubSpot",
          detail: "Sera écrit dans HubSpot : montant total 1 000 €.",
          incoherences_levees: [2],
        },
        {
          hubspot_deal_id: "DEAL-0999",
          action: "rattacher_etude",
          action_libelle: "Rattacher à cette transaction",
          libelle: "Rattacher l'étude 0421 à cette transaction",
          incoherences_levees: [99],
        },
      ],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    await within(aTraiter).findByRole("button", { name: "Aligner les montants" });
    const lignes = within(aTraiter).getAllByRole("listitem");
    expect(within(lignes[1]).getByRole("button", { name: "Aligner les montants" })).toBeDefined();
    expect(within(lignes[0]).queryByRole("button")).toBeNull();
    // Aucune des incohérences qu'elle lève n'est affichée : la correction va sous les autres.
    expect(within(lignes[2]).getByText("Correction proposée")).toBeDefined();
    expect(
      within(lignes[2]).getByRole("button", { name: "Rattacher à cette transaction" }),
    ).toBeDefined();
  });

  it("se rabat sur la première ligne de sa transaction quand aucune levée n'est affichée", async () => {
    const AUTRE = { ...RENOMMEE, id: 3, hubspot_deal_id: "DEAL-0999" };
    simulerEtude({
      incoherences: [AUTRE, RENOMMEE],
      corrections: [{ ...PROPOSEE, incoherences_levees: [99] }],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    await within(aTraiter).findByRole("button", { name: "Aligner sur HubSpot" });
    const lignes = within(aTraiter).getAllByRole("listitem");
    expect(lignes).toHaveLength(2);
    expect(within(lignes[0]).queryByRole("button")).toBeNull();
    expect(within(lignes[1]).getByRole("button", { name: "Aligner sur HubSpot" })).toBeDefined();
    expect(within(aTraiter).queryByText("Correction proposée")).toBeNull();
  });

  it("ne propose rien quand le serveur n'a pas de correction", async () => {
    simulerEtude({ incoherences: [RENOMMEE] });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(within(aTraiter).queryByRole("button")).toBeNull();
  });
});

describe("correction du contenu sans analyse (GEN-17 depuis l'admin)", () => {
  const CONTENU = {
    phases: [
      {
        numero: 1,
        titre: "Réalisation",
        description: null,
        offerte: false,
        optionnelle: false,
        nb_jeh: 10,
        semaine_debut: null,
        semaine_fin: null,
        intervenants: [{ hubspot_contact_id: "101", nb_jeh: 10 }],
      },
    ],
    livrables: [{ id: "liv-1", nom: "Site", phase: null }],
    elements_client: [],
    intervenants: ["101"],
  };
  const TITRE_EDITEUR = "Corriger phases, livrables et éléments client";

  async function ouvrirCorrection() {
    fireEvent.click(await screen.findByRole("button", { name: "Corriger" }));
    const titre = await screen.findByRole("heading", { name: TITRE_EDITEUR });
    return carteDe(titre);
  }

  it("retient le départ de la fiche pendant une correction modifiée, pas un changement d'onglet", async () => {
    simulerEtude({ contenu: CONTENU });
    const { router } = rendrePageEtude();

    const editeur = await ouvrirCorrection();
    fireEvent.change(editeur.getAllByRole("textbox")[0], { target: { value: "Cadrage revu" } });

    fireEvent.click(screen.getByRole("tab", { name: /Documents/ }));
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/42/documents"));
    expect(screen.queryByText(/Quitter la fiche perdra/)).toBeNull();

    fireEvent.click(screen.getByRole("link", { name: "Études" }));
    expect(
      await screen.findByText(/Quitter la fiche perdra les modifications de la correction/),
    ).toBeDefined();
    expect(router.state.location.pathname).toBe("/etudes/42/documents");
  });

  it("corrige phases et livrables depuis l'Aperçu, confirmé, puis l'annonce", async () => {
    const simulation = simulerEtude({ contenu: CONTENU });
    rendrePageEtude();

    // « Annuler » referme l'éditeur sans rien envoyer.
    fireEvent.click((await ouvrirCorrection()).getByRole("button", { name: "Annuler" }));
    expect(await screen.findByRole("button", { name: "Corriger" })).toBeDefined();
    expect(simulation.contenusCorriges).toEqual([]);

    const editeur = await ouvrirCorrection();
    // À la place du tableau des phases et des livrables qu'elle corrige.
    expect(screen.queryByRole("button", { name: "Corriger" })).toBeNull();
    fireEvent.click(editeur.getByRole("button", { name: "Enregistrer la correction" }));

    expect(await screen.findByText("Correction enregistrée.")).toBeDefined();
    expect(simulation.contenusCorriges).toHaveLength(1);
    expect(simulation.contenusCorriges[0]).toMatchObject({
      confirmation: true,
      livrables: [{ id: "liv-1", nom: "Site" }],
    });
    expect(screen.queryByRole("heading", { name: TITRE_EDITEUR })).toBeNull();
  });

  it("annonce les incohérences que la correction crée", async () => {
    simulerEtude({
      contenu: CONTENU,
      contenuCorrige: () =>
        reponseJson({
          corrections: CONTENU,
          incoherences_creees: [
            {
              nature: "contenu_incoherent",
              nature_libelle: "JEH mal répartis entre les intervenants",
              comparaison: [],
              message: "La répartition ne tombe pas juste.",
              constats: [],
            },
          ],
        }),
    });
    rendrePageEtude();

    const editeur = await ouvrirCorrection();
    fireEvent.click(editeur.getByRole("button", { name: "Enregistrer la correction" }));

    expect(
      await screen.findByText(
        "Correction enregistrée. Elle crée 1 incohérence, à traiter ci-dessus.",
      ),
    ).toBeDefined();
  });

  it("garde l'éditeur ouvert sur un refus, sans code", async () => {
    simulerEtude({
      contenu: CONTENU,
      contenuCorrige: () =>
        reponseJson(
          {
            error: {
              code: "unprocessable",
              message: "Le nombre de phases a changé.",
              details: {},
            },
          },
          422,
        ),
    });
    rendrePageEtude();

    const editeur = await ouvrirCorrection();
    fireEvent.click(editeur.getByRole("button", { name: "Enregistrer la correction" }));

    expect(await editeur.findByText("Le nombre de phases a changé.")).toBeDefined();
    expect(editeur.queryByText("unprocessable")).toBeNull();
    expect(screen.queryByText("Correction enregistrée.")).toBeNull();
  });

  it("ne propose pas « Corriger » à une étude sans phase", async () => {
    simulerEtude();
    rendrePageEtude();

    await screen.findByRole("heading", { name: "Phases" });
    expect(screen.queryByRole("button", { name: "Corriger" })).toBeNull();
  });
});

describe("« Rattacher aux phases » depuis « À traiter » (GEN-16, ADM-06)", () => {
  const CONTENU = {
    phases: [
      {
        numero: 1,
        titre: "Réalisation",
        description: null,
        offerte: false,
        optionnelle: false,
        nb_jeh: 10,
        semaine_debut: null,
        semaine_fin: null,
        intervenants: [{ hubspot_contact_id: "101", nb_jeh: 10 }],
      },
    ],
    livrables: [
      { id: "liv-1", nom: "Site", phase: null },
      { id: "liv-2", nom: "Maquette", phase: null },
      { id: "liv-3", nom: "Recette", phase: 1 },
    ],
    elements_client: [{ nom: "Charte", phases: [] }],
    intervenants: ["101"],
  };
  const TITRE_EDITEUR = "Corriger phases, livrables et éléments client";

  function aRattacher(elements: { type: string; rang: number }[]) {
    return {
      id: 7,
      nature: "contenu_incoherent",
      nature_libelle: "Rattachement aux phases incomplet",
      hubspot_deal_id: "DEAL-0421",
      etude_id: 42,
      etude_numero: "0421",
      comparaison: [],
      message: "Rattachez-les à leurs phases.",
      details: {},
      reparation_contenu: { libelle: "Rattacher aux phases", elements, phases: [] },
      destination: null,
      resynchronisable: false,
      contacts_a_associer: [] as string[],
      detectee_at: "2026-09-13T10:00:00Z",
      verifiee_at: "2026-09-13T10:00:00Z",
      levee_at: null,
    };
  }

  /** Clique « Rattacher aux phases » et rend l'éditeur ouvert. */
  async function rattacher() {
    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    fireEvent.click(await within(aTraiter).findByRole("button", { name: "Rattacher aux phases" }));
    const titre = await screen.findByRole("heading", { name: TITRE_EDITEUR });
    return carteDe(titre);
  }

  it("ouvre l'Aperçu sur le seul élément en cause, depuis un autre onglet", async () => {
    const simulation = simulerEtude({
      contenu: CONTENU,
      incoherences: [aRattacher([{ type: "livrable", rang: 1 }])],
    });
    const { router } = rendrePageEtude("/etudes/42/documents");

    const editeur = await rattacher();

    expect(router.state.location.pathname).toBe("/etudes/42");
    expect(editeur.getByText("Livrable 2")).toBeDefined();
    expect(editeur.queryByText("Livrable 1")).toBeNull();
    expect(editeur.queryByRole("button", { name: "Ajouter un livrable" })).toBeNull();
    expect(editeur.queryByRole("heading", { name: "Phases" })).toBeNull();
    expect(
      editeur.queryByRole("heading", { name: "Éléments à fournir par le client" }),
    ).toBeNull();

    // La liste visée part entière ; les autres, que l'éditeur ne montre pas, ne partent pas :
    // des phases renvoyées seraient écrites dans HubSpot et contrôlées sans être vues.
    fireEvent.click(editeur.getByRole("button", { name: "Enregistrer la correction" }));
    expect(await screen.findByText("Correction enregistrée.")).toBeDefined();
    expect(simulation.contenusCorriges[0]).toMatchObject({
      livrables: [{ id: "liv-1" }, { id: "liv-2" }, { id: "liv-3" }],
    });
    expect(simulation.contenusCorriges[0]).not.toHaveProperty("phases");
    expect(simulation.contenusCorriges[0]).not.toHaveProperty("elements_client");
  });

  it("relit le contenu et n'ouvre l'éditeur que sur cette relecture", async () => {
    // La première lecture date d'avant une édition du JSON : le rang 1 y désigne un autre
    // livrable.
    let lectures = 0;
    const RELU = {
      ...CONTENU,
      livrables: [CONTENU.livrables[0], { id: "liv-9", nom: "Relu", phase: null }],
    };
    simulerEtude({
      contenu: () => (++lectures === 1 ? CONTENU : RELU),
      incoherences: [aRattacher([{ type: "livrable", rang: 1 }])],
    });
    rendrePageEtude();
    await screen.findByRole("button", { name: "Corriger" });
    expect(lectures).toBe(1);

    const editeur = await rattacher();

    expect(lectures).toBe(2);
    expect(editeur.getByDisplayValue("Relu")).toBeDefined();
    expect(editeur.queryByDisplayValue("Maquette")).toBeNull();
  });

  it("« Corriger la répartition des JEH » ouvre les phases, celle à reprendre signalée", async () => {
    // 101 cité deux fois : le compte de l'éditeur tombe juste, l'incohérence seule le voit.
    const phase = CONTENU.phases[0];
    const partage = [
      { hubspot_contact_id: "101", nb_jeh: 5 },
      { hubspot_contact_id: "102", nb_jeh: 5 },
    ];
    simulerEtude({
      contenu: {
        ...CONTENU,
        phases: [
          { ...phase, intervenants: [...partage, { hubspot_contact_id: "101", nb_jeh: 2 }] },
          { ...phase, numero: 2, titre: "Recette", intervenants: partage },
        ],
        intervenants: ["101", "102"],
      },
      incoherences: [
        {
          ...aRattacher([]),
          nature_libelle: "JEH mal répartis entre les intervenants",
          reparation_contenu: {
            libelle: "Corriger la répartition des JEH",
            elements: [{ type: "phase", rang: null }],
            phases: [1],
          },
        },
      ],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    fireEvent.click(
      await within(aTraiter).findByRole("button", { name: "Corriger la répartition des JEH" }),
    );
    const titre = await screen.findByRole("heading", { name: TITRE_EDITEUR });
    const editeur = carteDe(titre);

    expect(editeur.getByText("Phase 2")).toBeDefined();
    expect(editeur.getAllByText("Répartition des JEH à reprendre.")).toHaveLength(1);
    expect(editeur.queryByRole("heading", { name: "Livrables" })).toBeNull();
  });

  it("affiche ce que HubSpot porte au-dessus des phases quand la réparation le reprend", async () => {
    simulerEtude({
      contenu: CONTENU,
      incoherences: [
        {
          ...aRattacher([]),
          nature_libelle: "Nombre de JEH et prix des phases différents de HubSpot",
          reparation_contenu: {
            libelle: "Reprendre HubSpot dans les phases",
            elements: [{ type: "phase", rang: null }],
            phases: [],
            cible: "HubSpot : 12 JEH facturés, 4 200 € sans frais.",
          },
        },
      ],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    fireEvent.click(
      await within(aTraiter).findByRole("button", { name: "Reprendre HubSpot dans les phases" }),
    );
    await screen.findByRole("heading", { name: TITRE_EDITEUR });
    expect(screen.getByText("HubSpot : 12 JEH facturés, 4 200 € sans frais.")).toBeDefined();
  });

  it("propose « Synchroniser » sur la ligne et nomme les contacts à associer", async () => {
    simulerEtude({
      contenu: CONTENU,
      incoherences: [
        {
          ...aRattacher([]),
          nature_libelle: "Intervenant des phases non associé à la transaction",
          reparation_contenu: null,
          resynchronisable: true,
          contacts_a_associer: ["999"],
        },
      ],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(await within(aTraiter).findByRole("button", { name: "Synchroniser" })).toBeDefined();
    expect(within(aTraiter).getByText(/À associer/).textContent).toContain("999");
  });

  it("mène à l'onglet où se rattache un document orphelin", async () => {
    simulerEtude({
      contenu: CONTENU,
      incoherences: [
        {
          ...aRattacher([]),
          nature: "livrables_a_rattacher",
          nature_libelle: "Document à rattacher",
          reparation_contenu: null,
          destination: { libelle: "Rattacher le document", onglet: "documents" },
        },
      ],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    const lien = await within(aTraiter).findByRole("link", { name: "Rattacher le document" });
    expect(lien.getAttribute("href")).toBe("/etudes/42/documents");
  });

  it("ne propose pas le bouton quand le contenu ne se corrige pas", async () => {
    simulerEtude({ incoherences: [aRattacher([{ type: "livrable", rang: 1 }])] });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    await screen.findByRole("heading", { name: "Phases" });
    expect(within(aTraiter).queryByRole("button")).toBeNull();
  });

  it("ne propose pas le bouton quand la lecture du contenu échoue", async () => {
    let lectures = 0;
    simulerEtude({
      contenu: () => {
        lectures += 1;
        return reponseErreur("external_service_unavailable", 502);
      },
      incoherences: [aRattacher([{ type: "livrable", rang: 1 }])],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    await waitFor(() => expect(lectures).toBeGreaterThan(1));
    expect(within(aTraiter).queryByRole("button")).toBeNull();
  });

  it("traite la demande refusée : un Aperçu remonté ne la ressert pas", async () => {
    // Un refus de synchronisation fait relire le JSON : absent (404), l'Aperçu se démonte ;
    // rétabli, il remonte.
    let lecture: () => unknown = () => JSON_ETUDE;
    simulerEtude({
      contenu: CONTENU,
      incoherences: [aRattacher([{ type: "livrable", rang: 1 }])],
      lecture: () => lecture(),
      resynchronisation: () => reponseErreur("external_service_unavailable", 502),
    });
    rendrePageEtude();

    fireEvent.click(await screen.findByRole("button", { name: "Corriger" }));
    const titre = await screen.findByRole("heading", { name: TITRE_EDITEUR });
    const editeur = carteDe(titre);
    fireEvent.change(editeur.getAllByRole("textbox")[0], { target: { value: "Cadrage revu" } });
    const aTraiter = screen.getByRole("list", { name: "À traiter" });
    fireEvent.click(within(aTraiter).getByRole("button", { name: "Rattacher aux phases" }));
    const confirmation = within(
      await screen.findByRole("alertdialog", { name: "Remplacer la correction en cours" }),
    );
    fireEvent.click(confirmation.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());

    lecture = () => reponseErreur("not_found", 404, { etude_id: 42 });
    fireEvent.click(screen.getAllByRole("button", { name: "Synchroniser" })[0]);
    expect(await screen.findByText("Pas encore de JSON d'étude")).toBeDefined();
    expect(screen.queryByRole("heading", { name: TITRE_EDITEUR })).toBeNull();

    lecture = () => JSON_ETUDE;
    fireEvent.click(screen.getAllByRole("button", { name: "Synchroniser" })[0]);
    expect(await screen.findByRole("button", { name: "Corriger" })).toBeDefined();
    expect(screen.queryByRole("heading", { name: TITRE_EDITEUR })).toBeNull();
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("traite la demande que la relecture rend impossible : rien ne s'ouvre ensuite seul", async () => {
    // Relu, le contenu n'a plus de phase ; la lecture suivante — un refus de synchronisation
    // fait relire le JSON et ce qu'il porte — les rétablit.
    let lectures = 0;
    simulerEtude({
      contenu: () => (++lectures === 2 ? null : CONTENU),
      incoherences: [aRattacher([{ type: "livrable", rang: 1 }])],
      resynchronisation: () => reponseErreur("external_service_unavailable", 502),
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    fireEvent.click(await within(aTraiter).findByRole("button", { name: "Rattacher aux phases" }));
    await waitFor(() => expect(lectures).toBe(2));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Corriger" })).toBeNull());

    fireEvent.click(screen.getByRole("button", { name: "Synchroniser" }));
    expect(await screen.findByRole("button", { name: "Corriger" })).toBeDefined();
    expect(lectures).toBeGreaterThan(2);
    expect(screen.queryByRole("heading", { name: TITRE_EDITEUR })).toBeNull();
  });

  it("ouvre la liste entière quand plusieurs de ses éléments sont en cause", async () => {
    simulerEtude({
      contenu: CONTENU,
      incoherences: [
        aRattacher([
          { type: "livrable", rang: 0 },
          { type: "livrable", rang: 1 },
        ]),
      ],
    });
    rendrePageEtude();

    const editeur = await rattacher();

    for (const titre of ["Livrable 1", "Livrable 2", "Livrable 3"]) {
      expect(editeur.getByText(titre)).toBeDefined();
    }
    expect(editeur.getByRole("button", { name: "Ajouter un livrable" })).toBeDefined();
    expect(editeur.queryByRole("heading", { name: "Phases" })).toBeNull();
    expect(
      editeur.queryByRole("heading", { name: "Éléments à fournir par le client" }),
    ).toBeNull();
  });

  it("ouvre l'éditeur entier pour des livrables et des éléments client", async () => {
    simulerEtude({
      contenu: CONTENU,
      incoherences: [
        aRattacher([
          { type: "livrable", rang: 0 },
          { type: "element_client", rang: 0 },
        ]),
      ],
    });
    rendrePageEtude();

    const editeur = await rattacher();

    expect(editeur.getByRole("heading", { name: "Phases" })).toBeDefined();
    expect(editeur.getByRole("heading", { name: "Livrables" })).toBeDefined();
    expect(
      editeur.getByRole("heading", { name: "Éléments à fournir par le client" }),
    ).toBeDefined();
  });

  it("ne propose pas le bouton quand rien n'est à rattacher", async () => {
    // Rien que le serveur sache ouvrir (un épisode consigné sans ses valeurs) : pas de bouton.
    simulerEtude({
      contenu: CONTENU,
      incoherences: [{ ...aRattacher([]), reparation_contenu: null }],
    });
    rendrePageEtude();

    const aTraiter = await screen.findByRole("list", { name: "À traiter" });
    expect(within(aTraiter).getByText("Rattachement aux phases incomplet")).toBeDefined();
    expect(within(aTraiter).queryByRole("button")).toBeNull();
  });

  it("ne remplace pas sans confirmation une correction modifiée", async () => {
    simulerEtude({
      contenu: CONTENU,
      incoherences: [aRattacher([{ type: "livrable", rang: 1 }])],
    });
    rendrePageEtude();

    fireEvent.click(await screen.findByRole("button", { name: "Corriger" }));
    const titre = await screen.findByRole("heading", { name: TITRE_EDITEUR });
    const editeur = carteDe(titre);
    fireEvent.change(editeur.getAllByRole("textbox")[0], { target: { value: "Cadrage revu" } });

    const aTraiter = screen.getByRole("list", { name: "À traiter" });
    fireEvent.click(within(aTraiter).getByRole("button", { name: "Rattacher aux phases" }));
    const confirmation = within(
      await screen.findByRole("alertdialog", { name: "Remplacer la correction en cours" }),
    );
    fireEvent.click(confirmation.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    // La saisie en cours est intacte, l'éditeur entier toujours ouvert.
    expect(editeur.getByDisplayValue("Cadrage revu")).toBeDefined();
    expect(editeur.getByRole("heading", { name: "Phases" })).toBeDefined();

    fireEvent.click(within(aTraiter).getByRole("button", { name: "Rattacher aux phases" }));
    fireEvent.click(
      within(
        await screen.findByRole("alertdialog", { name: "Remplacer la correction en cours" }),
      ).getByRole("button", { name: "Remplacer" }),
    );
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Phases" })).toBeNull());
    expect(screen.getByText("Livrable 2")).toBeDefined();
    expect(screen.queryByDisplayValue("Cadrage revu")).toBeNull();
  });
});

describe("frais de l'étude (HUB-11 depuis l'admin)", () => {
  async function ouvrirFrais() {
    fireEvent.click(await screen.findByRole("button", { name: "Fixer les frais" }));
    return within(await screen.findByRole("dialog", { name: "Fixer les frais" }));
  }

  it("montre ce qui sera écrit, puis l'écrit dans HubSpot", async () => {
    const simulation = simulerEtude({
      fraisFixes: () => reponseJson({ ...FRAIS, montant_transaction: 1219.52 }),
    });
    rendrePageEtude();

    const dialogue = await ouvrirFrais();
    // La saisie part des règles par défaut, et dit ce que chaque frais vaudra.
    const gestion = await dialogue.findByRole("spinbutton", { name: /Frais de gestion/ });
    expect((gestion as HTMLInputElement).value).toBe("15");
    expect(dialogue.getByText(/Soit 182,93\s€/)).toBeDefined();
    expect(dialogue.getByText(/Défaut des Paramètres \(15\s%\)/)).toBeDefined();
    const recap = within(dialogue.getByRole("region", { name: "Ce qui sera écrit dans HubSpot" }));
    expect(recap.getByText("Montant total").parentElement?.textContent).toMatch(/1\s219,52/);
    expect(simulation.fraisEcrits).toEqual([]);

    fireEvent.click(dialogue.getByRole("button", { name: "Écrire dans HubSpot" }));

    expect(await screen.findByText(/Frais écrits dans HubSpot/)).toBeDefined();
    expect(simulation.fraisEcrits).toEqual([
      {
        frais_gestion: { mode: "pourcentage", valeur: 15 },
        eco_participation: { mode: "pourcentage", valeur: 3 },
      },
    ]);
  });

  it("convertit la valeur quand on change d'unité, sans changer le montant", async () => {
    simulerEtude();
    rendrePageEtude();

    const dialogue = await ouvrirFrais();
    await dialogue.findByRole("spinbutton", { name: /Frais de gestion/ });
    fireEvent.click(dialogue.getAllByRole("button", { name: "€" })[0]);

    const gestion = dialogue.getByRole("spinbutton", { name: /Frais de gestion/ });
    expect((gestion as HTMLInputElement).value).toBe("182.93");
  });

  it("verrouille l'écriture quand rien ne change ce qui est enregistré", async () => {
    const enregistres = {
      ...FRAIS,
      montant_transaction: 1219.52,
      regles_enregistrees: true,
      frais_gestion: {
        ...FRAIS.frais_gestion,
        montant: 182.93,
        regle: { mode: "pourcentage", valeur: 15, provenance: "enregistree" },
      },
      eco_participation: {
        ...FRAIS.eco_participation,
        montant: 36.59,
        regle: { mode: "pourcentage", valeur: 3, provenance: "enregistree" },
      },
    };
    simulerEtude({ fraisLus: () => reponseJson(enregistres) });
    rendrePageEtude();

    const dialogue = await ouvrirFrais();
    await dialogue.findByRole("spinbutton", { name: /Frais de gestion/ });
    expect(inactif(dialogue.getByRole("button", { name: "Écrire dans HubSpot" }))).toBe(true);
    // Une règle enregistrée ne dit plus d'où elle vient.
    expect(dialogue.queryByText(/Défaut des Paramètres/)).toBeNull();
  });

  it("garde le dialogue ouvert sur un refus de HubSpot, sans code", async () => {
    simulerEtude({
      fraisFixes: () =>
        reponseJson(
          {
            error: {
              code: "external_service_unavailable",
              message: "HubSpot a refusé l'écriture.",
              details: {},
            },
          },
          502,
        ),
    });
    rendrePageEtude();

    const dialogue = await ouvrirFrais();
    await dialogue.findByRole("spinbutton", { name: /Frais de gestion/ });
    fireEvent.click(dialogue.getByRole("button", { name: "Écrire dans HubSpot" }));

    expect(await dialogue.findByText("HubSpot a refusé l'écriture.")).toBeDefined();
    expect(dialogue.queryByText(/external_service_unavailable/)).toBeNull();
    expect(screen.queryByText(/Frais écrits dans HubSpot/)).toBeNull();
  });

  it("propose « Réessayer » quand la lecture échoue", async () => {
    let lectures = 0;
    simulerEtude({
      fraisLus: () => {
        lectures += 1;
        return lectures === 1
          ? reponseErreur("external_service_unavailable", 502)
          : reponseJson(FRAIS);
      },
    });
    rendrePageEtude();

    const dialogue = await ouvrirFrais();
    fireEvent.click(await dialogue.findByRole("button", { name: /Réessayer/ }));

    expect(await dialogue.findByRole("spinbutton", { name: /Frais de gestion/ })).toBeDefined();
  });

  it("demande avant d'abandonner une saisie modifiée", async () => {
    simulerEtude();
    rendrePageEtude();

    const dialogue = await ouvrirFrais();
    const gestion = await dialogue.findByRole("spinbutton", { name: /Frais de gestion/ });
    fireEvent.change(gestion, { target: { value: "12" } });
    fireEvent.click(dialogue.getByRole("button", { name: "Annuler" }));

    expect(await dialogue.findByText("Abandonner la saisie ?")).toBeDefined();
    expect(screen.getByRole("dialog", { name: "Fixer les frais" })).toBeDefined();
  });

  it("garde encore la saisie après une première écriture réussie", async () => {
    simulerEtude();
    rendrePageEtude();

    const premier = await ouvrirFrais();
    await premier.findByRole("spinbutton", { name: /Frais de gestion/ });
    fireEvent.click(premier.getByRole("button", { name: "Écrire dans HubSpot" }));
    expect(await screen.findByText(/Frais écrits dans HubSpot/)).toBeDefined();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    const second = await ouvrirFrais();
    fireEvent.change(await second.findByRole("spinbutton", { name: /Frais de gestion/ }), {
      target: { value: "12" },
    });
    fireEvent.click(second.getByRole("button", { name: "Annuler" }));

    expect(await second.findByText("Abandonner la saisie ?")).toBeDefined();
  });
});

describe("taux de rétribution (HUB-12 depuis l'admin)", () => {
  const AVEC_INTERVENANT = () => ({
    ...JSON_ETUDE,
    payload: {
      ...JSON_ETUDE.payload,
      personnes: {
        intervenants: [{ hubspot_contact_id: "CONTACT-1", taux_retribution: 0.55 }],
        clients: [],
      },
    },
  });

  async function ouvrirTaux() {
    fireEvent.click(await screen.findByRole("button", { name: "Fixer les taux" }));
    return within(await screen.findByRole("dialog", { name: "Fixer les taux" }));
  }

  it("ne propose pas de fixer les taux d'une étude sans intervenant", async () => {
    simulerEtude();
    rendrePageEtude();

    expect(await screen.findByRole("button", { name: "Fixer les frais" })).toBeDefined();
    expect(screen.queryByRole("button", { name: "Fixer les taux" })).toBeNull();
  });

  it("accepte un taux inhabituel en le signalant, et n'envoie que les taux modifiés", async () => {
    const simulation = simulerEtude({
      lecture: AVEC_INTERVENANT,
      tauxConfirmes: () => reponseJson(fenetreTaux(45, true)),
    });
    rendrePageEtude();

    const dialogue = await ouvrirTaux();
    const champ = await dialogue.findByRole("spinbutton", { name: /CONTACT-1/ });
    expect((champ as HTMLInputElement).value).toBe("55");
    expect(inactif(dialogue.getByRole("button", { name: "Enregistrer les taux" }))).toBe(true);

    fireEvent.change(champ, { target: { value: "45" } });
    expect(await dialogue.findByText(/Taux inhabituel/)).toBeDefined();
    expect(dialogue.getByText(/Un taux hors de 50 à 60 %/)).toBeDefined();
    fireEvent.click(dialogue.getByRole("button", { name: "Enregistrer les taux" }));

    expect(await screen.findByText(/Taux enregistrés\. Taux inhabituel/)).toBeDefined();
    expect(simulation.tauxEcrits).toEqual([
      { taux: [{ hubspot_contact_id: "CONTACT-1", taux_pourcent: 45 }], confirmation: true },
    ]);
  });

  it("refuse sur place un taux qui n'est pas un pourcentage entier de 0 à 100", async () => {
    const simulation = simulerEtude({ lecture: AVEC_INTERVENANT });
    rendrePageEtude();

    const dialogue = await ouvrirTaux();
    const champ = await dialogue.findByRole("spinbutton", { name: /CONTACT-1/ });
    const enregistrer = () => dialogue.getByRole("button", { name: "Enregistrer les taux" });
    for (const valeur of ["150", "-3", "12.5"]) {
      fireEvent.change(champ, { target: { value: valeur } });
      expect(inactif(enregistrer())).toBe(true);
    }
    fireEvent.change(champ, { target: { value: "60" } });
    expect(inactif(enregistrer())).toBe(false);
    expect(simulation.tauxEcrits).toEqual([]);
  });

  it("garde le dialogue ouvert sur un refus, sans code", async () => {
    simulerEtude({
      lecture: AVEC_INTERVENANT,
      tauxConfirmes: () =>
        reponseJson(
          {
            error: {
              code: "intervenant_hors_etude",
              message: "Ce contact n'est pas intervenant de l'étude.",
              details: {},
            },
          },
          422,
        ),
    });
    rendrePageEtude();

    const dialogue = await ouvrirTaux();
    fireEvent.change(await dialogue.findByRole("spinbutton", { name: /CONTACT-1/ }), {
      target: { value: "58" },
    });
    fireEvent.click(dialogue.getByRole("button", { name: "Enregistrer les taux" }));

    expect(await dialogue.findByText("Ce contact n'est pas intervenant de l'étude.")).toBeDefined();
    expect(dialogue.queryByText(/intervenant_hors_etude/)).toBeNull();
    expect(screen.queryByText(/Taux enregistrés/)).toBeNull();
  });
});
