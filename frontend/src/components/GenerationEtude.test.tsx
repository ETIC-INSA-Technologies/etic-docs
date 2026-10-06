/**
 * Génération des documents depuis la fiche d'une étude — ADM-06, GEN-03 à GEN-08.
 *
 * Propriétés que cet écran doit tenir :
 *   • ce qui manque se lit AVANT le clic qui génère, avec la provenance et la phrase
 *     d'action rédigées par le serveur — et la génération reste hors de portée ;
 *   • les deux issues d'une régénération ne se ressemblent pas : un brouillon est remplacé
 *     sans rien demander, un document signé exige une confirmation qui suggère l'avenant ;
 *   • la fenêtre de rétribution est pré-remplie, se règle en pourcentages entiers, avertit
 *     d'un taux hors des seuils SERVIS sans bloquer, et n'envoie que ce qu'elle a montré ;
 *   • l'export PDF se demande sur un document généré, et son lien s'affiche à côté de lui ;
 *   • un type choisi puis changé jette l'aperçu : on ne génère jamais autre chose que ce
 *     qui a été vérifié.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GenerationEtude } from "./GenerationEtude";
import { MEMBRE_MANAGE, rendrePage, reponseErreur, reponseJson, simulerApi } from "../test/rendu";
import type {
  ApercuGeneration,
  Document,
  FenetreRetribution,
  IntervenantEtude,
  TypeDocument,
} from "../types/api";

function type(modifications: Partial<TypeDocument> & { id: number; code: string }): TypeDocument {
  return {
    libelle: "Convention d'étude",
    famille: "contractuel",
    famille_libelle: "Contractuel",
    role_destinataire: "signataire",
    role_destinataire_libelle: "Signataire des documents légaux",
    template_drive_file_id: "template-1",
    generable: true,
    archive: false,
    accepte_avenants: false,
    types_parents_ids: [],
    types_avenant_ids: [],
    balises_ids: [],
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
}

const TYPE_CE = type({ id: 1, code: "CE" });
const TYPE_AVENANT = type({ id: 2, code: "AV", libelle: "Avenant", types_parents_ids: [1] });
const TYPE_PC = type({
  id: 3,
  code: "PC",
  libelle: "Proposition commerciale",
  famille: "commercial",
  famille_libelle: "Commercial",
  role_destinataire: "client",
  role_destinataire_libelle: "Client.e",
});
const TYPE_RM = type({
  id: 4,
  code: "RM",
  libelle: "Récapitulatif de mission",
  famille: "intervenant",
  famille_libelle: "Intervenant",
  role_destinataire: "intervenant",
  role_destinataire_libelle: "Intervenant.e",
});

/** Type non archivé mais SANS template : rien à copier sur le Drive, donc rien à proposer. */
const TYPE_SANS_TEMPLATE = type({
  id: 5,
  code: "FA",
  libelle: "Facture d'acompte",
  famille: "tresorerie",
  famille_libelle: "Trésorerie",
  role_destinataire: "payeur",
  role_destinataire_libelle: "Payeur",
  template_drive_file_id: null,
  generable: false,
});

const INTERVENANTS: IntervenantEtude[] = [
  { hubspot_contact_id: "101", taux_retribution: null },
  { hubspot_contact_id: "102", taux_retribution: 0.55 },
];

function apercu(modifications: Partial<ApercuGeneration> = {}): ApercuGeneration {
  return {
    etude_id: 42,
    type_document_id: TYPE_CE.id,
    type_code: TYPE_CE.code,
    type_libelle: TYPE_CE.libelle,
    famille: TYPE_CE.famille,
    famille_libelle: TYPE_CE.famille_libelle,
    hubspot_contact_id: null,
    nom_fichier: "0421_CE.gdoc",
    generation_possible: true,
    donnees_manquantes: [],
    regeneration: null,
    retribution: null,
    sources_indisponibles: [],
    ...modifications,
  };
}

function documentGenere(modifications: Partial<Document> = {}): Document {
  return {
    id: 9,
    etude_id: 42,
    type_document_id: TYPE_CE.id,
    type_code: TYPE_CE.code,
    etude_numero: "0421",
    drive_file_id: "drive-9",
    lien_drive: "https://drive.google.com/open?id=drive-9",
    nom_fichier: "0421_CE.gdoc",
    statut: "brouillon",
    statut_libelle: "Brouillon",
    transitions_possibles: ["envoye"],
    origine: "genere",
    origine_libelle: "Généré",
    pdf_drive_file_id: null,
    lien_pdf: null,
    created_at: "2026-09-26T10:00:00Z",
    updated_at: "2026-09-26T10:00:00Z",
    ...modifications,
  };
}

const FENETRE: FenetreRetribution = {
  etude_id: 42,
  taux: [
    { hubspot_contact_id: "101", taux_pourcent: null, nb_jeh: 4, inhabituel: false },
    { hubspot_contact_id: "102", taux_pourcent: 45, nb_jeh: null, inhabituel: true },
  ],
  pas_pourcent: 1,
  seuil_usuel_min_pourcent: 50,
  seuil_usuel_max_pourcent: 60,
  message_inhabituel:
    "Un taux inférieur à 50 % ou supérieur à 60 % est inhabituel : vérifiez-le avant de confirmer.",
};

type Route = [string, (url: string, init?: RequestInit) => Response];

/** Routes de l'écran. `/generation/simulation` et `/generation/retribution` sont déclarées
 *  AVANT `/generation` : la première correspondance d'URL gagne. */
function routes({
  types = [TYPE_CE, TYPE_AVENANT, TYPE_PC, TYPE_RM, TYPE_SANS_TEMPLATE],
  simulation = () => reponseJson(apercu()),
  generation = () => reponseJson(documentGenere(), 201),
  retribution,
  pdf,
}: {
  types?: TypeDocument[];
  simulation?: (url: string, init?: RequestInit) => Response;
  generation?: (url: string, init?: RequestInit) => Response;
  retribution?: (url: string, init?: RequestInit) => Response;
  pdf?: (url: string, init?: RequestInit) => Response;
} = {}): Route[] {
  return [
    ["/api/v1/types-document", () => reponseJson(types)],
    [
      "/api/v1/etudes/intervenants",
      () =>
        reponseJson({
          items: [
            { hubspot_contact_id: "101", nom: "Camille Martin" },
            { hubspot_contact_id: "102", nom: "Paul Durand" },
          ],
          sources_indisponibles: [],
        }),
    ],
    ["/generation/simulation", simulation],
    ["/generation/retribution", retribution ?? (() => reponseJson(FENETRE))],
    ["/api/v1/generation", generation],
    ["/pdf", pdf ?? (() => reponseJson(documentGenere()))],
  ];
}

function rendre(routesUtilisees: Route[] = routes()) {
  const simulation = simulerApi(MEMBRE_MANAGE, routesUtilisees);
  rendrePage(<GenerationEtude etudeId="42" intervenants={INTERVENANTS} />, "/etudes/42");
  return simulation;
}

/** Choisit un type puis lance la vérification, comme l'écran l'impose. */
async function verifier(codeEtLibelle: string) {
  fireEvent.change(await screen.findByLabelText("Type de document"), {
    target: { value: codeEtLibelle },
  });
  fireEvent.click(screen.getByRole("button", { name: "Vérifier avant de générer" }));
}

function corpsEnvoye(init: RequestInit | undefined): Record<string, unknown> {
  return JSON.parse(String(init?.body)) as Record<string, unknown>;
}

describe("choix du document à générer", () => {
  it("ne propose que les types non archivés dotés d'un template (GEN-03)", async () => {
    rendre();
    const select = (await screen.findByLabelText("Type de document")) as HTMLSelectElement;

    const libelles = [...select.options].map((option) => option.text);
    expect(libelles).toContain("CE — Convention d'étude");
    // Un type sans template n'a rien à copier : le serveur refuserait la génération.
    expect(libelles.every((libelle) => !libelle.startsWith("FA"))).toBe(true);
    // Un avenant ne se génère que depuis son document d'origine.
    expect(libelles.every((libelle) => !libelle.startsWith("AV"))).toBe(true);
  });

  it("demande l'intervenant pour un document intervenant, et lui seul (MET-16)", async () => {
    rendre();
    const select = await screen.findByLabelText("Type de document");

    expect(screen.queryByLabelText("Intervenant de l'étude")).toBeNull();
    fireEvent.change(select, { target: { value: String(TYPE_RM.id) } });
    const intervenant = (await screen.findByLabelText(
      "Intervenant de l'étude",
    )) as HTMLSelectElement;
    // Les intervenants de CETTE étude, nommés depuis HubSpot — le nom arrive avec la
    // réponse du CRM, jamais d'une liste stockée ici (MET-18).
    await waitFor(() =>
      expect([...intervenant.options].map((option) => option.text)).toEqual([
        "Choisir un intervenant…",
        "Camille Martin",
        "Paul Durand",
      ]),
    );

    // Un autre type fait disparaître le champ, et la personne retenue part avec lui.
    fireEvent.change(select, { target: { value: String(TYPE_CE.id) } });
    expect(screen.queryByLabelText("Intervenant de l'étude")).toBeNull();
  });

  it("n'envoie l'intervenant que pour la famille qui l'attend (MET-16)", async () => {
    const simulation = rendre();
    fireEvent.change(await screen.findByLabelText("Type de document"), {
      target: { value: String(TYPE_RM.id) },
    });
    fireEvent.change(await screen.findByLabelText("Intervenant de l'étude"), {
      target: { value: "101" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Vérifier avant de générer" }));

    await waitFor(() =>
      expect(
        simulation.appels.some((appel) => appel.url.includes("/generation/simulation")),
      ).toBe(true),
    );
  });

  it("jette l'aperçu dès que le type change : on ne génère pas autre chose", async () => {
    rendre();
    await verifier(String(TYPE_CE.id));

    expect(await screen.findByRole("button", { name: "Générer le document" })).toBeDefined();
    fireEvent.change(screen.getByLabelText("Type de document"), {
      target: { value: String(TYPE_AVENANT.id) },
    });
    expect(screen.queryByRole("button", { name: "Générer le document" })).toBeNull();
  });
});

describe("données manquantes (GEN-04)", () => {
  const MANQUANTES = apercu({
    generation_possible: false,
    donnees_manquantes: [
      {
        cle: "client_nom",
        source: "client.nom",
        libelle: "Nom du client",
        origine: "hubspot",
        origine_libelle: "HubSpot",
        message: "Renseignez le nom du contact « Client.e » dans HubSpot.",
      },
      {
        cle: "phase_1",
        source: "phases[1].titre",
        libelle: "Titre de la phase n° 1",
        origine: "phasage",
        origine_libelle: "Phasage technique",
        message: "Déposez le phasage technique et appliquez son analyse.",
      },
    ],
  });

  it("les liste avec leur provenance et la phrase du serveur, sans rien reformuler", async () => {
    rendre(routes({ simulation: () => reponseJson(MANQUANTES) }));
    await verifier(String(TYPE_CE.id));

    expect(await screen.findByText("HubSpot")).toBeDefined();
    expect(screen.getByText("Phasage technique")).toBeDefined();
    expect(screen.getByText("Nom du client")).toBeDefined();
    expect(
      screen.getByText("Renseignez le nom du contact « Client.e » dans HubSpot."),
    ).toBeDefined();
    expect(
      screen.getByText("Déposez le phasage technique et appliquez son analyse."),
    ).toBeDefined();
  });

  it("met la génération hors de portée tant qu'il en reste une", async () => {
    rendre(routes({ simulation: () => reponseJson(MANQUANTES) }));
    await verifier(String(TYPE_CE.id));

    const bouton = (await screen.findByRole("button", {
      name: "Générer le document",
    })) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
  });

  it("affiche de la même façon un refus survenu après la vérification", async () => {
    // L'aperçu était favorable, mais les données ont changé entre-temps : le refus porte la
    // même liste, et ce n'est pas une panne.
    rendre(
      routes({
        generation: () =>
          reponseErreur("conflict", 409, {
            raison: "donnees_manquantes",
            donnees_manquantes: [
              {
                cle: "taux_retribution",
                source: "intervenant.taux_retribution",
                libelle: "Taux de rétribution",
                origine: "retribution",
                origine_libelle: "Rétribution des intervenants",
                message: "Générez d'abord la proposition commerciale.",
              },
            ],
          }),
      }),
    );
    await verifier(String(TYPE_CE.id));
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    expect(await screen.findByText("Taux de rétribution")).toBeDefined();
    expect(screen.getByText("Générez d'abord la proposition commerciale.")).toBeDefined();
    expect(
      screen.getByText("Les données ont changé depuis la vérification. Aucun fichier n'a été créé."),
    ).toBeDefined();
    expect(screen.getByRole("button", { name: "Relancer la vérification" })).toBeDefined();
  });

  it("relancer la vérification après un refus rend la main au nouvel aperçu", async () => {
    // Les données ont été corrigées dans HubSpot : la revérification est favorable, le refus
    // de la tentative précédente ne doit plus bloquer la génération.
    rendre(
      routes({
        generation: () =>
          reponseErreur("conflict", 409, {
            raison: "donnees_manquantes",
            donnees_manquantes: MANQUANTES.donnees_manquantes,
          }),
      }),
    );
    await verifier(String(TYPE_CE.id));
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));
    fireEvent.click(await screen.findByRole("button", { name: "Relancer la vérification" }));

    await waitFor(() => expect(screen.queryByText(/La génération a été refusée/)).toBeNull());
    const bouton = screen.getByRole("button", { name: "Générer le document" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(false);
  });
});

describe("régénération (GEN-06)", () => {
  it("annonce le remplacement d'un brouillon, et génère sans confirmation", async () => {
    const simulation = rendre(
      routes({
        simulation: () =>
          reponseJson(
            apercu({
              regeneration: {
                document: {
                  id: 7,
                  nom_fichier: "0421_CE.gdoc",
                  statut: "brouillon",
                  statut_libelle: "Brouillon",
                  lien_drive: "https://drive.google.com/open?id=drive-7",
                },
                issue: "remplacement",
                confirmation_requise: false,
                avenant: null,
                message:
                  "Le brouillon existant sera remplacé et son fichier mis à la corbeille du Drive.",
              },
            }),
          ),
      }),
    );
    await verifier(String(TYPE_CE.id));

    expect(
      await screen.findByText(
        "Le brouillon existant sera remplacé et son fichier mis à la corbeille du Drive.",
      ),
    ).toBeDefined();
    // Aucune suggestion d'avenant, et le bouton reste celui d'une génération ordinaire.
    fireEvent.click(screen.getByRole("button", { name: "Générer le document" }));

    await waitFor(() => {
      const appel = simulation.appels.find(
        (candidat) => candidat.methode === "POST" && candidat.url.endsWith("/api/v1/generation"),
      );
      expect(appel).toBeDefined();
    });
  });

  it("suggère l'avenant avant de proposer de passer outre, puis confirme (GEN-06)", async () => {
    const corps: Record<string, unknown>[] = [];
    const simulation = rendre(
      routes({
        simulation: () =>
          reponseJson(
            apercu({
              regeneration: {
                document: {
                  id: 7,
                  nom_fichier: "0421_CE.gdoc",
                  statut: "signe",
                  statut_libelle: "Signé",
                  lien_drive: "https://drive.google.com/open?id=drive-7",
                },
                issue: "confirmation",
                confirmation_requise: true,
                avenant: { id: TYPE_AVENANT.id, code: "AV", libelle: "Avenant" },
                message:
                  "Ce document est signé : il sera conservé. Passez plutôt par un avenant.",
              },
            }),
          ),
        generation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(documentGenere(), 201);
        },
      }),
    );
    await verifier(String(TYPE_CE.id));

    expect(
      await screen.findByText(
        "Ce document est signé : il sera conservé. Passez plutôt par un avenant.",
      ),
    ).toBeDefined();
    expect(screen.getByText("Signé")).toBeDefined();
    // L'avenant suggéré est OUTILLÉ : le bouton change le type choisi.
    const suggestion = screen.getByRole("button", { name: /générer plutôt un avenant/i });
    expect(suggestion).toBeDefined();

    // Passer outre est le second choix, et il porte la confirmation.
    fireEvent.click(screen.getByRole("button", { name: "Générer malgré tout" }));
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      confirmation: true,
    });
    expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(true);
  });

  it("la suggestion vérifie l'avenant du document conservé, aperçu remis à zéro", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(
            corps.length === 1
              ? apercu({
                  regeneration: {
                    document: {
                      id: 7,
                      nom_fichier: "0421_CE.gdoc",
                      statut: "signe",
                      statut_libelle: "Signé",
                      lien_drive: "https://drive.google.com/open?id=drive-7",
                    },
                    issue: "confirmation",
                    confirmation_requise: true,
                    avenant: { id: TYPE_AVENANT.id, code: "AV", libelle: "Avenant" },
                    message: "Ce document est signé : il sera conservé.",
                  },
                })
              : apercu({ type_document_id: TYPE_AVENANT.id, type_code: "AV" }),
          );
        },
      }),
    );
    await verifier(String(TYPE_CE.id));

    fireEvent.click(await screen.findByRole("button", { name: /générer plutôt un avenant/i }));
    // L'avenant part rattaché au document signé que la régénération aurait conservé.
    await waitFor(() => expect(corps).toHaveLength(2));
    expect(corps[1]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_AVENANT.id,
      document_parent_id: 7,
    });
    expect(screen.queryByLabelText("Type de document")).toBeNull();
    expect(await screen.findByRole("button", { name: "Générer le document" })).toBeDefined();
    expect(screen.queryByRole("button", { name: "Générer malgré tout" })).toBeNull();
  });

  it("n'envoie pas d'intervenant pour l'avenant d'un récapitulatif : il est repris", async () => {
    const TYPE_ARM = type({
      ...TYPE_RM,
      id: 6,
      code: "ARM",
      libelle: "Avenant de récapitulatif de mission",
      types_parents_ids: [TYPE_RM.id],
    });
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        types: [TYPE_RM, TYPE_ARM],
        simulation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(
            apercu({
              type_document_id: TYPE_RM.id,
              famille: "intervenant",
              hubspot_contact_id: "101",
              regeneration: {
                document: {
                  id: 8,
                  nom_fichier: "0421_RM.gdoc",
                  statut: "signe",
                  statut_libelle: "Signé",
                  lien_drive: "https://drive.google.com/open?id=drive-8",
                },
                issue: "confirmation",
                confirmation_requise: true,
                avenant: { id: TYPE_ARM.id, code: "ARM", libelle: TYPE_ARM.libelle },
                message: "Ce récapitulatif est signé : il sera conservé.",
              },
            }),
          );
        },
      }),
    );
    fireEvent.change(await screen.findByLabelText("Type de document"), {
      target: { value: String(TYPE_RM.id) },
    });
    fireEvent.change(await screen.findByLabelText("Intervenant de l'étude"), {
      target: { value: "101" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Vérifier avant de générer" }));

    fireEvent.click(await screen.findByRole("button", { name: /générer plutôt un avenant/i }));
    await waitFor(() => expect(corps).toHaveLength(2));
    expect(corps[1]).toEqual({ etude_id: 42, type_document_id: TYPE_ARM.id, document_parent_id: 8 });
    expect(screen.queryByLabelText("Intervenant de l'étude")).toBeNull();
  });
});

describe("documents de l'étude et avenants (§5.3)", () => {
  const CE_SIGNEE = documentGenere({
    id: 7,
    nom_fichier: "0421_CE.gdoc",
    statut: "signe",
    statut_libelle: "Signé",
    transitions_possibles: [],
    types_avenant_possibles: [{ id: TYPE_AVENANT.id, code: "AV", libelle: "Avenant" }],
  });
  const AV_1 = documentGenere({
    id: 12,
    type_document_id: TYPE_AVENANT.id,
    type_code: "AV",
    nom_fichier: "0421_AV1.gdoc",
    document_parent_id: 7,
    rang_avenant: 1,
  });
  const AV_2 = documentGenere({
    id: 11,
    type_document_id: TYPE_AVENANT.id,
    type_code: "AV",
    nom_fichier: "0421_AV2.gdoc",
    document_parent_id: 7,
    rang_avenant: 2,
  });
  const PC_BROUILLON = documentGenere({ id: 3, type_code: "PC", nom_fichier: "0421_PC.gdoc" });

  function routesDocuments(recolte?: Record<string, unknown>[]): Route[] {
    return [
      [
        "/api/v1/documents?",
        () =>
          reponseJson({ items: [PC_BROUILLON, AV_2, CE_SIGNEE, AV_1], total: 4, limit: 200, offset: 0 }),
      ],
      ...routes({
        simulation: (_url, init) => {
          recolte?.push(corpsEnvoye(init));
          return reponseJson(apercu({ type_document_id: TYPE_AVENANT.id, type_code: "AV" }));
        },
      }),
    ];
  }

  it("range les avenants sous leur document d'origine, avec leur rang", async () => {
    rendre(routesDocuments());
    await screen.findByText("0421_AV1.gdoc");

    const lignes = screen.getAllByRole("row").slice(1);
    expect(lignes.map((ligne) => ligne.textContent)).toEqual([
      expect.stringContaining("0421_PC.gdoc"),
      expect.stringContaining("0421_CE.gdoc"),
      expect.stringContaining("AV10421_AV1.gdoc"),
      expect.stringContaining("AV20421_AV2.gdoc"),
    ]);
  });

  it("« + » n'apparaît que sur un document qui peut recevoir un avenant", async () => {
    rendre(routesDocuments());
    await screen.findByText("0421_AV1.gdoc");

    expect(screen.getByLabelText("Actions sur 0421_CE.gdoc")).toBeDefined();
    expect(screen.queryByLabelText("Actions sur 0421_PC.gdoc")).toBeNull();
    expect(screen.queryByLabelText("Actions sur 0421_AV1.gdoc")).toBeNull();
  });

  it("« Faire un avenant » vérifie aussitôt l'avenant rattaché au document", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(routesDocuments(corps));

    fireEvent.click(await screen.findByLabelText("Actions sur 0421_CE.gdoc"));
    fireEvent.click(screen.getByRole("button", { name: "Faire un avenant" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_AVENANT.id,
      document_parent_id: 7,
    });
    expect(screen.queryByLabelText("Type de document")).toBeNull();
    expect(await screen.findByRole("button", { name: "Générer le document" })).toBeDefined();
  });

  it("propose un choix par type quand plusieurs avenants sont possibles", async () => {
    const corps: Record<string, unknown>[] = [];
    const routesPlusieurs = routesDocuments(corps);
    routesPlusieurs[0] = [
      "/api/v1/documents?",
      () =>
        reponseJson({
          items: [
            {
              ...CE_SIGNEE,
              types_avenant_possibles: [
                { id: TYPE_AVENANT.id, code: "AV", libelle: "Avenant" },
                { id: 20, code: "AVX", libelle: "Avenant exceptionnel" },
              ],
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
        }),
    ];
    rendre(routesPlusieurs);

    fireEvent.click(await screen.findByLabelText("Actions sur 0421_CE.gdoc"));
    expect(screen.getByRole("button", { name: "Faire un avenant AV" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Faire un avenant AVX" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({ type_document_id: 20, document_parent_id: 7 });
  });
});

describe("fenêtre de rétribution (GEN-08)", () => {
  function routesRetribution(recolte?: Record<string, unknown>[]): Route[] {
    return routes({
      simulation: () =>
        reponseJson(
          apercu({
            type_document_id: TYPE_PC.id,
            type_code: TYPE_PC.code,
            type_libelle: TYPE_PC.libelle,
            famille: TYPE_PC.famille,
            famille_libelle: TYPE_PC.famille_libelle,
            retribution: FENETRE,
          }),
        ),
      retribution: (_url, init) => {
        recolte?.push(corpsEnvoye(init));
        return reponseJson({
          ...FENETRE,
          taux: [
            { hubspot_contact_id: "101", taux_pourcent: 55, nb_jeh: 4, inhabituel: false },
            { hubspot_contact_id: "102", taux_pourcent: 45, nb_jeh: null, inhabituel: true },
          ],
        });
      },
    });
  }

  it("un contrôle par intervenant, pré-rempli, avec ses JEH", async () => {
    rendre(routesRetribution());
    await verifier(String(TYPE_PC.id));

    const camille = (await screen.findByLabelText("Camille Martin", {}, { timeout: 2000 })) as HTMLInputElement;
    const paul = screen.getByLabelText("Paul Durand") as HTMLInputElement;
    // Pré-remplie avec les taux déjà enregistrés, et vide là où aucun ne l'est.
    expect(camille.value).toBe("");
    expect(paul.value).toBe("45");
    expect(screen.getByText("4 JEH sur l'étude")).toBeDefined();
    expect(screen.getByText(/aucune phase ne cite cette personne/i)).toBeDefined();
  });

  it("avertit d'un taux hors des seuils servis sans bloquer la confirmation", async () => {
    const recolte: Record<string, unknown>[] = [];
    rendre(routesRetribution(recolte));
    await verifier(String(TYPE_PC.id));

    // 45 % est déjà hors seuils : l'avertissement du serveur s'affiche tel quel.
    expect(await screen.findByText(FENETRE.message_inhabituel)).toBeDefined();

    fireEvent.change(await screen.findByLabelText("Camille Martin"), {
      target: { value: "30" },
    });
    const bouton = screen.getByRole("button", {
      name: "Enregistrer les taux",
    }) as HTMLButtonElement;
    // Inhabituel n'est pas invalide : la confirmation reste possible.
    expect(bouton.disabled).toBe(false);
    expect(screen.getAllByText(FENETRE.message_inhabituel)).toHaveLength(2);

    fireEvent.click(bouton);
    await waitFor(() => expect(recolte).toHaveLength(1));
    expect(recolte[0]).toEqual({
      etude_id: 42,
      taux: [
        { hubspot_contact_id: "101", taux_pourcent: 30 },
        { hubspot_contact_id: "102", taux_pourcent: 45 },
      ],
      confirmation: true,
    });
  });

  it("n'envoie pas un contrôle laissé vide : l'intervenant garde son taux enregistré", async () => {
    const recolte: Record<string, unknown>[] = [];
    rendre(routesRetribution(recolte));
    await verifier(String(TYPE_PC.id));

    // Camille reste vide, Paul passe de 45 à 55.
    fireEvent.change(await screen.findByLabelText("Paul Durand"), { target: { value: "55" } });
    await screen.findByLabelText("Camille Martin");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer les taux" }));

    await waitFor(() => expect(recolte).toHaveLength(1));
    expect(recolte[0]?.["taux"]).toEqual([{ hubspot_contact_id: "102", taux_pourcent: 55 }]);
  });

  it("relance la vérification après confirmation : ce qui manquait est recalculé", async () => {
    const simulation = rendre(routesRetribution());
    await verifier(String(TYPE_PC.id));

    fireEvent.change(await screen.findByLabelText("Camille Martin"), { target: { value: "55" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer les taux" }));

    await waitFor(() =>
      expect(
        simulation.appels.filter((appel) => appel.url.includes("/generation/simulation")),
      ).toHaveLength(2),
    );
  });

  it("garde la fenêtre affichée pendant la revérification et dit que les taux sont enregistrés", async () => {
    const simulation = rendre(routesRetribution());
    await verifier(String(TYPE_PC.id));

    fireEvent.change(await screen.findByLabelText("Camille Martin"), { target: { value: "55" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer les taux" }));

    // La revérification a eu lieu sans démonter la fenêtre : son message reste lisible.
    await waitFor(() =>
      expect(simulation.appels.filter((a) => a.url.includes("/generation/simulation"))).toHaveLength(
        2,
      ),
    );
    expect(await screen.findByText("Taux enregistrés.")).toBeDefined();
  });

  it("refuse un taux saisi hors de 0 à 100 au lieu de l'ignorer", async () => {
    const recolte: Record<string, unknown>[] = [];
    rendre(routesRetribution(recolte));
    await verifier(String(TYPE_PC.id));

    fireEvent.change(await screen.findByLabelText("Camille Martin"), { target: { value: "150" } });
    fireEvent.change(screen.getByLabelText("Paul Durand"), { target: { value: "55" } });

    expect(screen.getByText("Saisissez un nombre entier de 0 à 100.")).toBeDefined();
    const bouton = screen.getByRole("button", { name: "Enregistrer les taux" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    expect(recolte).toHaveLength(0);
  });

  it("n'est pas servie pour un type d'une autre famille", async () => {
    rendre();
    await verifier(String(TYPE_CE.id));

    await screen.findByRole("button", { name: "Générer le document" });
    expect(screen.queryByText("Rétribution des intervenants")).toBeNull();
  });
});

describe("document généré et export PDF (GEN-03, GEN-05)", () => {
  it("montre le document produit, puis son PDF à côté de lui", async () => {
    const simulation = rendre(
      routes({
        pdf: () =>
          reponseJson(
            documentGenere({
              pdf_drive_file_id: "drive-pdf",
              lien_pdf: "https://drive.google.com/open?id=drive-pdf",
            }),
          ),
      }),
    );
    await verifier(String(TYPE_CE.id));
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    // Le document est référencé au statut « Brouillon », avec son lien Drive.
    expect(await screen.findByText("Document généré")).toBeDefined();
    const lien = screen.getAllByRole("link", { name: /0421_CE\.gdoc/ })[0] as HTMLAnchorElement;
    expect(lien.href).toBe("https://drive.google.com/open?id=drive-9");

    // L'export est À LA DEMANDE : rien n'a été produit avant le clic.
    expect(simulation.appels.some((appel) => appel.url.includes("/pdf"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Exporter en PDF" }));

    const pdf = (await screen.findByRole("link", { name: /ouvrir le pdf/i })) as HTMLAnchorElement;
    expect(pdf.href).toBe("https://drive.google.com/open?id=drive-pdf");
    // Un document corrigé à la main se réexporte : le bouton reste disponible.
    expect(screen.getByRole("button", { name: "Réexporter en PDF" })).toBeDefined();
  });

  it("retire l'aperçu une fois le document généré : un second clic ne le remplace pas", async () => {
    rendre();
    await verifier(String(TYPE_CE.id));
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    expect(await screen.findByText("Document généré")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Générer le document" })).toBeNull();
    expect(screen.getByRole("button", { name: "Vérifier avant de générer" })).toBeDefined();
  });

  it("dit ce qui s'est passé quand l'export échoue, sans perdre le document", async () => {
    rendre(
      routes({
        pdf: () => reponseErreur("conflict", 409, { raison: "document_absent_du_drive" }),
      }),
    );
    await verifier(String(TYPE_CE.id));
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));
    fireEvent.click(await screen.findByRole("button", { name: "Exporter en PDF" }));

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(screen.getByText("Document généré")).toBeDefined();
  });
});
