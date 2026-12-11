/**
 * Génération des documents depuis la fiche d'une étude — ADM-06, GEN-03 à GEN-07.
 *
 * Propriétés que cet écran doit tenir :
 *   • ce qui manque se lit AVANT le clic qui génère, avec la provenance et la phrase
 *     d'action rédigées par le serveur — et la génération reste hors de portée ;
 *   • les deux issues d'une régénération ne se ressemblent pas : un brouillon est remplacé
 *     sans rien demander, un document signé exige une confirmation qui suggère l'avenant ;
 *   • le taux de rétribution ne s'y règle pas : il manque comme une autre donnée (GEN-08) ;
 *   • l'export PDF se demande sur un document généré, et son lien s'affiche à côté de lui ;
 *   • un type choisi puis changé jette l'aperçu : on ne génère jamais autre chose que ce
 *     qui a été vérifié.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GenerationEtude } from "./GenerationEtude";
import { DocumentsEtude } from "./etude/DocumentsEtude";
import { choisir, coche, inactif, optionsDe, valeurAffichee } from "@etic-insa/ui/test/controles";
import {
  ETUDE,
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
  typeDocument as type,
} from "../test/rendu";
import type { ApercuGeneration, Document, TypeDocument } from "../types/api";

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

/** Les intervenants de l'étude, tels que le serveur les propose dans sa demande. */
const INTERVENANTS = ["101", "102"];

/** L'aperçu d'un RM : la demande d'intervenant, répondue ou non. */
function apercuRm(contact: string | null, modifications: Partial<ApercuGeneration> = {}) {
  return apercu({
    type_document_id: TYPE_RM.id,
    type_code: TYPE_RM.code,
    famille: "intervenant",
    generation_possible: contact !== null,
    demandes: [
      { sorte: "intervenant", hubspot_contact_id: contact, modifiable: true, options: INTERVENANTS },
    ],
    ...modifications,
  });
}

/** La cible que le serveur sert : le type, et les désignations répondues de ses demandes. */
function cibleServie(modifications: Partial<ApercuGeneration>): ApercuGeneration["cible"] {
  const demandes = modifications.demandes ?? [];
  const intervenant = demandes.find((demande) => demande.sorte === "intervenant");
  const livrable = demandes.find((demande) => demande.sorte === "livrable");
  const signataire = demandes.find((demande) => demande.sorte === "signataire");
  return {
    type_document_id: modifications.type_document_id ?? TYPE_CE.id,
    hubspot_contact_id: intervenant?.sorte === "intervenant" ? intervenant.hubspot_contact_id : null,
    livrable_id: livrable?.sorte === "livrable" ? livrable.livrable_id : null,
    signataire_contact_id:
      signataire?.sorte === "signataire" ? signataire.signataire_contact_id : null,
    document_parent_id: null,
  };
}

function apercu(modifications: Partial<ApercuGeneration> = {}): ApercuGeneration {
  return {
    etude_id: 42,
    cible: cibleServie(modifications),
    incoherences_ouvertes: [],
    type_document_id: TYPE_CE.id,
    type_code: TYPE_CE.code,
    type_code_affiche: TYPE_CE.code,
    type_libelle: TYPE_CE.libelle,
    famille: TYPE_CE.famille,
    famille_libelle: TYPE_CE.famille_libelle,
    nom_fichier: "0421_CE.gdoc",
    demandes: [],
    generation_possible: true,
    generation_forcable: false,
    donnees_manquantes: [],
    regeneration: null,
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
    nom_standard: "0421 - CE - Convention d'étude",
    statut: "brouillon",
    statut_libelle: "Brouillon",
    transitions_possibles: ["envoye"],
    supprimable: true,
    motif_non_supprimable: null,
    origine: "genere",
    origine_libelle: "Généré",
    pdf_drive_file_id: null,
    lien_pdf: null,
    created_at: "2026-09-26T10:00:00Z",
    updated_at: "2026-09-26T10:00:00Z",
    ...modifications,
  };
}

type Route = [string, (url: string, init?: RequestInit) => Response];

/** Routes de l'écran. `/generation/simulation` est déclarée AVANT `/generation` : la première
 *  correspondance d'URL gagne. */
function routes({
  types = [TYPE_CE, TYPE_AVENANT, TYPE_PC, TYPE_RM, TYPE_SANS_TEMPLATE],
  simulation = () => reponseJson(apercu()),
  generation = () => reponseJson(documentGenere(), 201),
  correction = () => reponseJson({ apercu: apercu(), incoherences_creees: [] }),
  acompte = () => reponseJson(apercu()),
  typeClient = () => reponseJson(apercu()),
  recettes = () => reponseJson(apercu()),
  syntheseCc = () => reponseJson(apercu()),
  pdf,
}: {
  types?: TypeDocument[];
  simulation?: (url: string, init?: RequestInit) => Response;
  generation?: (url: string, init?: RequestInit) => Response;
  correction?: (url: string, init?: RequestInit) => Response;
  acompte?: (url: string, init?: RequestInit) => Response;
  typeClient?: (url: string, init?: RequestInit) => Response;
  recettes?: (url: string, init?: RequestInit) => Response;
  syntheseCc?: (url: string, init?: RequestInit) => Response;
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
    ["/generation/correction", correction],
    ["/generation/acompte", acompte],
    ["/generation/type-client", typeClient],
    ["/generation/recettes", recettes],
    ["/generation/synthese-cc", syntheseCc],
    ["/api/v1/generation", generation],
    ["/pdf", pdf ?? (() => reponseJson(documentGenere()))],
  ];
}

function rendre(routesUtilisees: Route[] = routes()) {
  const simulation = simulerApi(MEMBRE_MANAGE, routesUtilisees);
  rendrePage(<GenerationEtude etudeId="42" />, "/etudes/42");
  return simulation;
}

/** Le libellé d'un type dans la liste des types. */
function libelleType(typeDocument: TypeDocument) {
  return `${typeDocument.code_affiche} - ${typeDocument.libelle}`;
}

/** Choisit un type puis lance la vérification, comme l'écran l'impose. */
async function verifier(typeChoisi: TypeDocument) {
  await choisir(await screen.findByLabelText("Type de document"), libelleType(typeChoisi));
  fireEvent.click(screen.getByRole("button", { name: "Vérifier" }));
}

function corpsEnvoye(init: RequestInit | undefined): Record<string, unknown> {
  return JSON.parse(String(init?.body)) as Record<string, unknown>;
}

describe("choix du document à générer", () => {
  it("ne propose que les types non archivés dotés d'un template (GEN-03)", async () => {
    rendre();
    const select = await screen.findByLabelText("Type de document");

    const libelles = await optionsDe(select);
    expect(libelles).toContain("CE - Convention d'étude");
    // Un type sans template n'a rien à copier : le serveur refuserait la génération.
    expect(libelles.every((libelle) => !libelle.startsWith("FA"))).toBe(true);
    // Un avenant ne se génère que depuis son document d'origine.
    expect(libelles.every((libelle) => !libelle.startsWith("AV"))).toBe(true);
  });

  it("garde le type de l'adresse, sauf s'il n'est pas générable", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<GenerationEtude etudeId="42" />, `/etudes/42/documents/nouveau?type=${TYPE_CE.id}`);
    const select = await screen.findByLabelText("Type de document");
    await waitFor(() => expect(valeurAffichee(select)).toBe(libelleType(TYPE_CE)));
  });

  it("ne vérifie pas un type de l'adresse que la liste ne propose pas", async () => {
    const corps: Record<string, unknown>[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        simulation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(apercu());
        },
      }),
    );
    rendrePage(
      <GenerationEtude etudeId="42" />,
      `/etudes/42/documents/nouveau?type=${TYPE_SANS_TEMPLATE.id}`,
    );

    const select = await screen.findByLabelText("Type de document");
    // Aucun type n'est retenu : le déclencheur garde son invite.
    expect(valeurAffichee(select)).toBe("Choisir un type…");
    const verifierBouton = screen.getByRole("button", { name: "Vérifier" });
    expect(inactif(verifierBouton)).toBe(true);
    fireEvent.click(verifierBouton);
    expect(corps).toHaveLength(0);
  });

  it("demande l'intervenant parce que l'aperçu le demande, et lui seul (MET-16)", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          return reponseJson(
            apercuRm(typeof envoye["hubspot_contact_id"] === "string" ? "101" : null),
          );
        },
      }),
    );
    await verifier(TYPE_RM);

    // Rien n'est demandé avant l'aperçu : c'est le serveur qui décide.
    expect(corps[0]).toEqual({ etude_id: 42, type_document_id: TYPE_RM.id });
    const intervenant = await screen.findByLabelText("Intervenant de l'étude");
    // Les intervenants que le serveur propose, nommés depuis HubSpot — le nom arrive avec la
    // réponse du CRM, jamais d'une liste stockée ici (MET-18).
    await waitFor(async () =>
      expect(await optionsDe(intervenant)).toEqual(["Camille Martin", "Paul Durand"]),
    );
    expect(screen.getByText("Choix à faire ci-dessous")).toBeDefined();
    const bouton = screen.getByRole("button", { name: "Générer le document" }) as HTMLButtonElement;
    expect(inactif(bouton)).toBe(true);

    // Répondre relance la vérification sur la cible complétée.
    await choisir(intervenant, "Camille Martin");
    await waitFor(() => expect(corps).toHaveLength(2));
    // La cible servie par l'aperçu, complétée de la réponse.
    expect(corps[1]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_RM.id,
      hubspot_contact_id: "101",
      livrable_id: null,
      signataire_contact_id: null,
      document_parent_id: null,
    });
    await waitFor(() =>
      expect(
        inactif(screen.getByRole("button", { name: "Générer le document" })),
      ).toBe(false),
    );
  });

  it("ne demande rien quand l'aperçu ne demande rien (MET-16)", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(apercu());
        },
      }),
    );
    await verifier(TYPE_CE);

    expect(await screen.findByRole("button", { name: "Générer le document" })).toBeDefined();
    expect(screen.queryByLabelText("Intervenant de l'étude")).toBeNull();
    expect(corps[0]).toEqual({ etude_id: 42, type_document_id: TYPE_CE.id });
  });

  it("propose le livrable que l'aperçu demande, et l'envoie (MET-20)", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          return reponseJson(
            apercu({
              generation_possible: envoye["livrable_id"] !== undefined,
              demandes: [
                {
                  sorte: "livrable",
                  livrable_id: (envoye["livrable_id"] as string | undefined) ?? null,
                  options: [
                    { id: "aaaa0001", numero: "L1", nom: "Maquettes" },
                    { id: "aaaa0002", numero: "L2", nom: "Site" },
                  ],
                },
              ],
            }),
          );
        },
      }),
    );
    await verifier(TYPE_CE);

    const livrable = await screen.findByLabelText("Livrable");
    expect(await optionsDe(livrable)).toEqual(["L1 · Maquettes", "L2 · Site"]);
    await choisir(livrable, "L2 · Site");
    await waitFor(() => expect(corps).toHaveLength(2));
    expect(corps[1]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      hubspot_contact_id: null,
      livrable_id: "aaaa0002",
      signataire_contact_id: null,
      document_parent_id: null,
    });
  });

  it("fait choisir le signataire, sans présélection, et l'envoie", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          const choisi = (envoye["signataire_contact_id"] as string | undefined) ?? null;
          return reponseJson(
            apercu({
              generation_possible: choisi !== null,
              demandes: [
                {
                  sorte: "signataire",
                  signataire_contact_id: choisi,
                  options: [
                    {
                      hubspot_contact_id: "11",
                      nom_complet: "Alice MARTIN",
                      email: "alice@client.fr",
                    },
                    { hubspot_contact_id: "12", nom_complet: "Bruno DURAND", email: null },
                  ],
                },
              ],
            }),
          );
        },
      }),
    );
    await verifier(TYPE_CE);

    const signataire = await screen.findByLabelText("Signataire");
    expect(await optionsDe(signataire)).toEqual([
      "Alice MARTIN (alice@client.fr)",
      "Bruno DURAND",
    ]);
    await choisir(signataire, "Bruno DURAND");
    await waitFor(() => expect(corps).toHaveLength(2));
    expect(corps[1]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      hubspot_contact_id: null,
      livrable_id: null,
      signataire_contact_id: "12",
      document_parent_id: null,
    });
  });

  it("jette l'aperçu dès que le type change : on ne génère pas autre chose", async () => {
    rendre();
    await verifier(TYPE_CE);

    expect(await screen.findByRole("button", { name: "Générer le document" })).toBeDefined();
    await choisir(screen.getByLabelText("Type de document"), libelleType(TYPE_PC));
    expect(screen.queryByRole("button", { name: "Générer le document" })).toBeNull();
  });
});

describe("type de client (GEN-14)", () => {
  function apercuTypeClient(typeClient: "particulier" | "entreprise", enregistre: boolean) {
    return apercu({
      generation_possible: typeClient === "particulier",
      donnees_manquantes:
        typeClient === "particulier"
          ? []
          : [
              {
                cle: "siret",
                source: "hubspot.entreprise.siret",
                libelle: "Entreprise - propriété HubSpot « siret »",
                origine: "hubspot",
                origine_libelle: "HubSpot",
                message: "Aucune entreprise n'est associée à la transaction.",
                destination: null,
              },
            ],
      demandes: [{ sorte: "type_client", type_client: typeClient, enregistre }],
    });
  }

  it("pré-remplit le choix du serveur et enregistre l'autre, aperçu recalculé", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuTypeClient("particulier", false)),
        typeClient: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          return reponseJson(apercuTypeClient(envoye["type_client"] as "entreprise", true));
        },
      }),
    );
    await verifier(TYPE_CE);

    const particulier = (await screen.findByRole("radio", {
      name: "Particulier",
    })) as HTMLInputElement;
    expect(coche(particulier)).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "Entreprise" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      hubspot_contact_id: null,
      livrable_id: null,
      signataire_contact_id: null,
      document_parent_id: null,
      type_client: "entreprise",
    });
    // L'aperçu rendu par l'enregistrement remplace l'affiché : le SIRET manque désormais.
    expect(await screen.findByText(/Aucune entreprise n'est associée/)).toBeDefined();
    expect(
      coche(screen.getByRole("radio", { name: "Entreprise" })),
    ).toBe(true);
  });
});

describe("lignes de recette de l'échéancier (GEN-13)", () => {
  it("pré-remplit le choix du serveur et enregistre le contraire, aperçu recalculé", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () =>
          reponseJson(
            apercu({ demandes: [{ sorte: "recettes", recettes: true, enregistre: false }] }),
          ),
        recettes: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          return reponseJson(
            apercu({
              demandes: [{ sorte: "recettes", recettes: Boolean(envoye["recettes"]), enregistre: true }],
            }),
          );
        },
      }),
    );
    await verifier(TYPE_CE);

    const interrupteur = await screen.findByRole("switch", { name: "Recettes dans l'échéancier" });
    expect(interrupteur.getAttribute("aria-checked")).toBe("true");
    fireEvent.click(interrupteur);

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      hubspot_contact_id: null,
      livrable_id: null,
      signataire_contact_id: null,
      document_parent_id: null,
      recettes: false,
    });
    await waitFor(() =>
      expect(
        screen
          .getByRole("switch", { name: "Recettes dans l'échéancier" })
          .getAttribute("aria-checked"),
      ).toBe("false"),
    );
  });
});

describe("synthèse d'une convention cadre (GEN-20)", () => {
  const CONSIGNE = "Ne détaille pas le BC, décris uniquement l'objectif de la CC.";

  function apercuSynthese(description: string | null, objectifs: string[]) {
    const enregistre = description !== null;
    return apercu({
      generation_possible: enregistre,
      demandes: [
        { sorte: "synthese_cc", description, objectifs, enregistre, consignes: [CONSIGNE] },
      ],
    });
  }

  it("affiche les consignes, un champ par objectif, et enregistre la saisie", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuSynthese(null, [])),
        syntheseCc: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          return reponseJson(
            apercuSynthese(envoye["description"] as string, envoye["objectifs"] as string[]),
          );
        },
      }),
    );
    await verifier(TYPE_CE);

    expect(await screen.findByText(CONSIGNE)).toBeDefined();
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect((enregistrer as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "Moderniser les outils " },
    });
    fireEvent.change(screen.getByLabelText("Objectif 1"), { target: { value: "Auditer" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un objectif" }));
    fireEvent.change(screen.getByLabelText("Objectif 2"), { target: { value: "Prototyper" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({
      etude_id: 42,
      description: "Moderniser les outils",
      objectifs: ["Auditer", "Prototyper"],
    });
    expect(await screen.findByText("Enregistré")).toBeDefined();
    expect((screen.getByLabelText("Objectif 2") as HTMLInputElement).value).toBe("Prototyper");
  });
});

describe("acompte d'une PC, CE ou BC (GEN-18)", () => {
  /** L'aperçu d'une CE : la fenêtre d'acompte, enregistrée ou seulement proposée. */
  function apercuAcompte(actif: boolean, pourcentage: number, enregistre: boolean) {
    const acompteHt = actif ? (13000 * pourcentage) / 100 : 0;
    return apercu({
      generation_possible: enregistre,
      donnees_manquantes: enregistre
        ? []
        : [
            {
              cle: "acompte",
              source: "acompte.montant_ht",
              libelle: "Acompte - montant HT",
              origine: "acompte",
              origine_libelle: "Acompte",
              message: "L'acompte n'est pas encore enregistré.",
              destination: null,
            },
          ],
      demandes: [
        {
          sorte: "acompte",
          actif,
          pourcentage,
          enregistre,
          montants: {
            total_ht: 13000,
            acompte_ht: acompteHt,
            solde_ht: 13000 - acompteHt,
            acompte_ttc: acompteHt * 1.2,
            solde_ttc: (13000 - acompteHt) * 1.2,
            pourcentage_reel: actif ? 41.54 : 0,
            frais_ht: actif ? 1000 : 0,
            jeh: actif ? [{ nb_jeh: 11, prix_jeh: 400 }] : [],
          },
          sans_montants: null,
        },
      ],
    });
  }

  it("propose le défaut, enregistre le choix et affiche l'aperçu que rend le serveur", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuAcompte(true, 30, false)),
        acompte: (_url, init) => {
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          return reponseJson(
            apercuAcompte(envoye["actif"] as boolean, envoye["pourcentage"] as number, true),
          );
        },
      }),
    );
    await verifier(TYPE_CE);

    const interrupteur = (await screen.findByRole("switch", { name: "Acompte" })) as HTMLInputElement;
    expect(coche(interrupteur)).toBe(true);
    const champ = screen.getByLabelText("Pourcentage visé du montant total HT") as HTMLInputElement;
    expect(champ.value).toBe("30");
    expect(
      inactif(screen.getByRole("button", { name: "Générer le document" })),
    ).toBe(true);

    fireEvent.change(champ, { target: { value: "40" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      hubspot_contact_id: null,
      livrable_id: null,
      signataire_contact_id: null,
      document_parent_id: null,
      actif: true,
      pourcentage: 40,
    });
    // L'aperçu rendu par l'enregistrement remplace l'affiché, sans seconde vérification.
    expect(await screen.findByText("Enregistré")).toBeDefined();
    // Le pourcentage réel et la composition : les frais, puis un nombre entier de JEH.
    expect(
      screen.getByText(
        /Acompte : 5\s200\s€ HT.*soit 41,54\s%\s: 1\s000\s€ de frais \+ 11 JEH à 400\s€/,
      ),
    ).toBeDefined();
    await waitFor(() =>
      expect(
        inactif(screen.getByRole("button", { name: "Générer le document" })),
      ).toBe(false),
    );
  });

  it("désactivé, il n'envoie que le choix et le solde porte le total", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuAcompte(true, 30, true)),
        acompte: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(apercuAcompte(false, 30, true));
        },
      }),
    );
    await verifier(TYPE_CE);

    fireEvent.click(await screen.findByRole("switch", { name: "Acompte" }));
    expect(screen.queryByLabelText("Pourcentage visé du montant total HT")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({ actif: false, pourcentage: 30 });
    expect(await screen.findByText(/Solde : 13\s000\s€ HT/)).toBeDefined();
    expect(screen.queryByText(/Acompte :/)).toBeNull();
  });

  it.each([
    ["1", 1],
    ["30,25", 30.25],
    ["99", 99],
  ])("enregistre un acompte à %s", async (_libelle, pourcentage) => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuAcompte(true, 30, true)),
        acompte: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(apercuAcompte(true, pourcentage, true));
        },
      }),
    );
    await verifier(TYPE_CE);

    fireEvent.change(await screen.findByLabelText("Pourcentage visé du montant total HT"), {
      target: { value: String(pourcentage) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({ actif: true, pourcentage });
  });

  it.each([["vidé"], ["à 12,345"], ["à 0"]])(
    "décoché après un champ %s, renvoie le pourcentage enregistré",
    async (cas) => {
      const corps: Record<string, unknown>[] = [];
      rendre(
        routes({
          simulation: () => reponseJson(apercuAcompte(true, 30, true)),
          acompte: (_url, init) => {
            corps.push(corpsEnvoye(init));
            return reponseJson(apercuAcompte(false, 30, true));
          },
        }),
      );
      await verifier(TYPE_CE);

      const champ = (await screen.findByLabelText(
        "Pourcentage visé du montant total HT",
      )) as HTMLInputElement;
      const saisies: Record<string, string> = { vidé: "", "à 12,345": "12.345", "à 0": "0" };
      fireEvent.change(champ, { target: { value: saisies[cas] } });
      fireEvent.click(screen.getByRole("switch", { name: "Acompte" }));
      fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

      await waitFor(() => expect(corps).toHaveLength(1));
      expect(corps[0]).toMatchObject({ actif: false, pourcentage: 30 });
    },
  );

  it("décoché avec une valeur valide saisie, l'envoie", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuAcompte(true, 30, true)),
        acompte: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(apercuAcompte(false, 25, true));
        },
      }),
    );
    await verifier(TYPE_CE);

    fireEvent.change(await screen.findByLabelText("Pourcentage visé du montant total HT"), {
      target: { value: "25" },
    });
    fireEvent.click(screen.getByRole("switch", { name: "Acompte" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({ actif: false, pourcentage: 25 });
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
        destination: null,
      },
      {
        cle: "phase_1",
        source: "phases[1].titre",
        libelle: "Titre de la phase n° 1",
        origine: "phasage",
        origine_libelle: "Phasage technique",
        message: "Déposez le phasage technique et appliquez son analyse.",
        destination: { libelle: "Ouvrir l'analyse", onglet: "phasage" },
      },
    ],
  });

  it("mène à l'onglet de l'étude où la donnée se corrige, s'il existe", async () => {
    rendre(routes({ simulation: () => reponseJson(MANQUANTES) }));
    await verifier(TYPE_CE);

    const lien = await screen.findByRole("link", { name: "Ouvrir l'analyse" });
    expect(lien.getAttribute("href")).toMatch(/^\/etudes\/\d+\/phasage$/);
    expect(screen.getAllByRole("link", { name: /Ouvrir|Corriger|Régler/ })).toHaveLength(1);
  });

  it("les liste avec leur provenance et la phrase du serveur, sans rien reformuler", async () => {
    rendre(routes({ simulation: () => reponseJson(MANQUANTES) }));
    await verifier(TYPE_CE);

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
    await verifier(TYPE_CE);

    const bouton = (await screen.findByRole("button", {
      name: "Générer le document",
    })) as HTMLButtonElement;
    expect(inactif(bouton)).toBe(true);
    // Le serveur ne la dit pas forçable : rien ne permet de passer outre.
    expect(screen.queryByRole("button", { name: "Générer quand même" })).toBeNull();
  });

  it("force la génération quand le serveur le permet, et récapitule ce qui manque (GEN-21)", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson({ ...MANQUANTES, generation_forcable: true }),
        generation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(
            {
              ...documentGenere(),
              avertissements: [],
              balises_non_remplacees: MANQUANTES.donnees_manquantes,
            },
            201,
          );
        },
      }),
    );
    await verifier(TYPE_CE);

    fireEvent.click(await screen.findByRole("button", { name: "Générer quand même" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({ forcer: true });
    expect(await screen.findByText(/Informations non remplies/)).toBeDefined();
    const tableau = screen.getByRole("table");
    expect(within(tableau).getByText("Nom du client")).toBeDefined();
    expect(within(tableau).getByText("{{client_nom}}")).toBeDefined();
    expect(
      within(tableau).getByText("Déposez le phasage technique et appliquez son analyse."),
    ).toBeDefined();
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
                message: "Réglez-le dans la carte HubSpot.",
              },
            ],
          }),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    expect(await screen.findByText("Taux de rétribution")).toBeDefined();
    expect(screen.getByText("Réglez-le dans la carte HubSpot.")).toBeDefined();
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
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));
    fireEvent.click(await screen.findByRole("button", { name: "Relancer la vérification" }));

    await waitFor(() => expect(screen.queryByText(/La génération a été refusée/)).toBeNull());
    const bouton = screen.getByRole("button", { name: "Générer le document" }) as HTMLButtonElement;
    expect(inactif(bouton)).toBe(false);
  });

  it("revérifie sur un refus de confirmation : la demande vient du serveur (GEN-06)", async () => {
    // Le document est passé à « signé » depuis la vérification : la génération le refuse, et
    // c'est l'aperçu rafraîchi qui porte la demande de confirmation — l'écran n'en fabrique pas.
    const simulations: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          simulations.push(corpsEnvoye(init));
          return reponseJson(
            simulations.length === 1
              ? apercu()
              : apercu({
                  regeneration: {
                    document: {
                      id: 7,
                      nom_fichier: "0421_CE.gdoc",
                      statut: "signe",
                      statut_libelle: "Signé",
                      lien_drive: "https://drive.google.com/open?id=drive-7",
                    },
                    issue: "confirmation",
                    message: "Ce document est signé : il sera conservé.",
                  },
                  demandes: [{ sorte: "confirmation", document_id: 7, avenant: null }],
                }),
          );
        },
        generation: () =>
          reponseErreur("validation_error", 422, {
            errors: [
              {
                loc: ["body", "confirmation"],
                type: "confirmation_requise",
                msg: "Ce document a été signé depuis la vérification.",
              },
            ],
          }),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    await waitFor(() => expect(simulations).toHaveLength(2));
    expect(simulations[1]).toEqual({ etude_id: 42, ...apercu().cible });
    expect(await screen.findByRole("checkbox", { name: /Régénérer quand même/ })).toBeDefined();
    expect(
      inactif(screen.getByRole("button", { name: "Générer le document" })),
    ).toBe(true);
  });

  it.each([
    "brouillon_modifie",
    "brouillon_concurrent",
    "avenant_concurrent",
    "numero_intervenant_concurrent",
  ])("revérifie sur le conflit %s : l'étude a bougé depuis l'aperçu", async (raison) => {
    const simulations: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          simulations.push(corpsEnvoye(init));
          return reponseJson(apercu());
        },
        generation: () => reponseErreur("conflict", 409, { raison }),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    await waitFor(() => expect(simulations).toHaveLength(2));
    expect(simulations[1]).toEqual({ etude_id: 42, ...apercu().cible });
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
                message:
                  "Le brouillon existant sera remplacé et son fichier mis à la corbeille du Drive.",
              },
            }),
          ),
      }),
    );
    await verifier(TYPE_CE);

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
                message:
                  "Ce document est signé : il sera conservé. Passez plutôt par un avenant.",
              },
              demandes: [
                {
                  sorte: "confirmation",
                  document_id: 7,
                  avenant: { id: TYPE_AVENANT.id, code: "AV", code_affiche: "AV", libelle: "Avenant" },
                },
              ],
            }),
          ),
        generation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(documentGenere(), 201);
        },
      }),
    );
    await verifier(TYPE_CE);

    expect(
      await screen.findByText(
        "Ce document est signé : il sera conservé. Passez plutôt par un avenant.",
      ),
    ).toBeDefined();
    expect(screen.getByText("Signé")).toBeDefined();
    // L'avenant suggéré est OUTILLÉ : le bouton change le type choisi.
    const suggestion = screen.getByRole("button", { name: /générer plutôt un avenant/i });
    expect(suggestion).toBeDefined();

    // Passer outre est le second choix : il faut le cocher, et il porte la confirmation.
    const generer = screen.getByRole("button", { name: "Générer le document" }) as HTMLButtonElement;
    expect(inactif(generer)).toBe(true);
    fireEvent.click(screen.getByRole("checkbox", { name: /Régénérer quand même/ }));
    expect(inactif(generer)).toBe(false);
    fireEvent.click(generer);
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      type_document_id: TYPE_CE.id,
      hubspot_contact_id: null,
      livrable_id: null,
      signataire_contact_id: null,
      document_parent_id: null,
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
                    message: "Ce document est signé : il sera conservé.",
                  },
                  demandes: [
                    {
                      sorte: "confirmation",
                      document_id: 7,
                      avenant: { id: TYPE_AVENANT.id, code: "AV", code_affiche: "AV", libelle: "Avenant" },
                    },
                  ],
                })
              : apercu({ type_document_id: TYPE_AVENANT.id, type_code: "AV" }),
          );
        },
      }),
    );
    await verifier(TYPE_CE);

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
    expect(screen.queryByRole("checkbox", { name: /Régénérer quand même/ })).toBeNull();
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
          const envoye = corpsEnvoye(init);
          corps.push(envoye);
          if (envoye["document_parent_id"] === 8) {
            // L'ARM : le serveur reprend l'intervenant du RM, sans le laisser changer.
            return reponseJson(
              apercu({
                type_document_id: TYPE_ARM.id,
                type_code: "ARM",
                demandes: [
                  {
                    sorte: "intervenant",
                    hubspot_contact_id: "101",
                    modifiable: false,
                    options: INTERVENANTS,
                  },
                ],
              }),
            );
          }
          const repondu = typeof envoye["hubspot_contact_id"] === "string";
          // Le document de même type ne se cherche qu'une fois l'intervenant désigné.
          if (!repondu) return reponseJson(apercuRm(null));
          return reponseJson(
            apercuRm("101", {
              demandes: [
                {
                  sorte: "intervenant",
                  hubspot_contact_id: "101",
                  modifiable: true,
                  options: INTERVENANTS,
                },
                {
                  sorte: "confirmation",
                  document_id: 8,
                  avenant: {
                    id: TYPE_ARM.id,
                    code: "ARM",
                    code_affiche: "ARM",
                    libelle: TYPE_ARM.libelle,
                  },
                },
              ],
              regeneration: {
                document: {
                  id: 8,
                  nom_fichier: "0421_RM.gdoc",
                  statut: "signe",
                  statut_libelle: "Signé",
                  lien_drive: "https://drive.google.com/open?id=drive-8",
                },
                issue: "confirmation",
                message: "Ce récapitulatif est signé : il sera conservé.",
              },
            }),
          );
        },
      }),
    );
    await verifier(TYPE_RM);
    await choisir(await screen.findByLabelText("Intervenant de l'étude"), "Camille Martin");
    await waitFor(() => expect(corps).toHaveLength(2));

    fireEvent.click(await screen.findByRole("button", { name: /générer plutôt un avenant/i }));
    await waitFor(() => expect(corps).toHaveLength(3));
    expect(corps[2]).toEqual({ etude_id: 42, type_document_id: TYPE_ARM.id, document_parent_id: 8 });
    // L'intervenant repris se lit, ne se choisit pas.
    expect(await screen.findByText("Intervenant :")).toBeDefined();
    expect(screen.queryByLabelText("Intervenant de l'étude")).toBeNull();
  });
});

describe("photos absentes (GEN-19)", () => {
  const MESSAGE_PHOTO =
    "Marie Durand n'a pas de photo : ajoutez-la sur sa fiche ETIC Members, ou générez sans.";
  const demandeSansPhoto = {
    sorte: "sans_photo" as const,
    photos: [
      {
        cle: "chef_projet.photo",
        source: null,
        libelle: "Chef de projet - photo",
        origine: "annuaire",
        origine_libelle: "ETIC Members",
        message: MESSAGE_PHOTO,
        destination: null,
      },
    ],
  };
  const caseSansPhoto = () => screen.getByRole("checkbox", { name: /Générer sans cette photo/ });
  const boutonGenerer = () => screen.getByRole("button", { name: "Générer le document" });
  const boutonVerifier = () => screen.getByRole("button", { name: "Vérifier" });

  it("liste les photos, et n'envoie sans_photo qu'avec l'accord coché", async () => {
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercu({ demandes: [demandeSansPhoto] })),
        generation: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson(documentGenere(), 201);
        },
      }),
    );
    await verifier(TYPE_CE);

    expect(await screen.findByText(MESSAGE_PHOTO)).toBeDefined();
    expect(inactif(boutonGenerer())).toBe(true);
    fireEvent.click(caseSansPhoto());
    expect(inactif(boutonGenerer())).toBe(false);
    fireEvent.click(boutonGenerer());

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toEqual({
      etude_id: 42,
      ...apercu().cible,
      confirmation: false,
      sans_photo: true,
    });
  });

  it("l'accord ne survit pas à une nouvelle vérification", async () => {
    rendre(
      routes({ simulation: () => reponseJson(apercu({ demandes: [demandeSansPhoto] })) }),
    );
    await verifier(TYPE_CE);

    fireEvent.click(await screen.findByRole("checkbox", { name: /Générer sans cette photo/ }));
    expect(inactif(boutonGenerer())).toBe(false);
    fireEvent.click(boutonVerifier());
    await waitFor(() => expect(coche(caseSansPhoto())).toBe(false));
    expect(inactif(boutonGenerer())).toBe(true);
  });

  it("revérifie sur un refus sans_photo, sans bandeau d'erreur générique", async () => {
    // La photo a été retirée de la fiche depuis la vérification : l'aperçu rafraîchi porte
    // la demande, et le refus ne s'affiche pas comme une panne.
    const simulations: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: (_url, init) => {
          simulations.push(corpsEnvoye(init));
          return reponseJson(
            simulations.length === 1 ? apercu() : apercu({ demandes: [demandeSansPhoto] }),
          );
        },
        generation: () =>
          reponseErreur("validation_error", 422, {
            errors: [
              {
                loc: ["body", "sans_photo"],
                type: "confirmation_requise",
                msg: "Une photo manque.",
              },
            ],
            photos: demandeSansPhoto.photos,
          }),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    await waitFor(() => expect(simulations).toHaveLength(2));
    expect(simulations[1]).toEqual({ etude_id: 42, ...apercu().cible });
    expect(await screen.findByText(MESSAGE_PHOTO)).toBeDefined();
    expect(screen.queryByText("Une photo manque.")).toBeNull();
    expect(inactif(boutonGenerer())).toBe(true);
  });

  it("affiche l'avertissement d'une photo non posée sur le document produit", async () => {
    const message = "La photo de Marie Durand n'a pas pu être posée : l'image du template reste.";
    rendre(
      routes({
        generation: () =>
          reponseJson(
            { ...documentGenere(), avertissements: [{ code: "photo_non_posee", message }] },
            201,
          ),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    expect(await screen.findByText(message)).toBeDefined();
  });
});

describe("documents de l'étude et avenants (§5.3)", () => {
  const CE_SIGNEE = documentGenere({
    id: 7,
    nom_fichier: "0421_CE.gdoc",
    statut: "signe",
    statut_libelle: "Signé",
    transitions_possibles: [],
    supprimable: false,
    motif_non_supprimable: "Un document signé ne se supprime pas : corrigez-le par un avenant.",
    types_avenant_possibles: [{ id: TYPE_AVENANT.id, code: "AV", code_affiche: "AV", libelle: "Avenant" }],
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

  /** L'onglet « Documents » de la fiche de l'étude 42, à l'adresse `recherche`. */
  function rendreDocuments(
    routesUtilisees: Route[],
    { recherche = "", importOuvert = false } = {},
  ) {
    simulerApi(MEMBRE_MANAGE, routesUtilisees);
    return rendrePage(
      <DocumentsEtude
        etude={ETUDE}
        actif
        demandesImport={importOuvert ? 1 : 0}
      />,
      `/etudes/42/documents${recherche}`,
      "etudes/:id/:onglet?",
    );
  }

  /** Le tiroir ouvert, une fois son titre affiché. */
  async function tiroirDe(titre: string) {
    const tiroir = within(await screen.findByRole("dialog"));
    expect(await tiroir.findByRole("heading", { name: titre })).toBeDefined();
    return tiroir;
  }

  /** Ouvre le menu « … » d'un document et rend ses entrées. */
  async function menuDe(nomFichier: string) {
    fireEvent.click(await screen.findByRole("button", { name: `Actions pour ${nomFichier}` }));
    return (await screen.findAllByRole("menuitem")).map((entree) => entree.textContent);
  }

  it("range les avenants sous leur document d'origine, avec leur rang", async () => {
    rendreDocuments(routesDocuments());
    await screen.findByText("0421_AV1.gdoc");

    const lignes = screen.getAllByRole("row").slice(1);
    expect(lignes.map((ligne) => ligne.textContent)).toEqual([
      expect.stringContaining("0421_PC.gdoc"),
      expect.stringContaining("0421_CE.gdoc"),
      expect.stringContaining("AV10421_AV1.gdoc"),
      expect.stringContaining("AV20421_AV2.gdoc"),
    ]);
  });

  it("dit l'échec de lecture des documents au lieu d'un avenant introuvable", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/documents?", () => reponseErreur("internal_error", 500)],
      ...routes(),
    ]);
    rendrePage(
      <GenerationEtude etudeId="42" />,
      `/etudes/42/documents/nouveau?avenant-de=7&type=${TYPE_AVENANT.id}`,
    );

    // Une panne serveur est réessayée une fois avant d'être dite.
    expect(await screen.findByRole("button", { name: "Réessayer" })).toBeDefined();
    expect(screen.queryByText(/document d'origine est introuvable/)).toBeNull();
  });

  it("ouvre le détail du document que l'adresse désigne (retour de la génération)", async () => {
    rendreDocuments(routesDocuments(), { recherche: "?document=7" });

    const tiroir = await tiroirDe("0421_CE.gdoc");
    // Ses avenants y sont listés, chacun ouvrable à son tour.
    expect(tiroir.getByRole("button", { name: "0421_AV1.gdoc" })).toBeDefined();
  });

  it("ouvre le tiroir d'un clic sur la ligne, l'adresse le désigne, Échap le ferme", async () => {
    const { router } = rendreDocuments(routesDocuments());
    await screen.findByText("0421_PC.gdoc");

    const ligne = screen.getAllByRole("row").find((r) => r.textContent?.includes("0421_PC.gdoc"));
    fireEvent.click(within(ligne!).getByText("PC"));
    await waitFor(() => expect(router.state.location.search).toBe("?document=3"));
    await tiroirDe("0421_PC.gdoc");

    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    await waitFor(() => expect(router.state.location.search).toBe(""));
  });

  it("ouvre le tiroir par « Voir le détail » du menu de la ligne", async () => {
    const { router } = rendreDocuments(routesDocuments());

    await menuDe("0421_AV2.gdoc");
    fireEvent.click(screen.getByRole("menuitem", { name: "Voir le détail" }));
    await waitFor(() => expect(router.state.location.search).toBe("?document=11"));
    await tiroirDe("0421_AV2.gdoc");
  });

  it("dit introuvable un document de l'adresse qui n'est pas de l'étude", async () => {
    rendreDocuments(routesDocuments(), { recherche: "?document=999" });

    await tiroirDe("Document introuvable");
  });

  it("importe dans l'étude, préremplie", async () => {
    rendreDocuments(routesDocuments(), { importOuvert: true });

    const dialogue = within(await screen.findByRole("dialog"));
    expect((dialogue.getByRole("combobox", { name: "Étude" }) as HTMLInputElement).value).toBe(
      "0421 - Site vitrine",
    );
  });

  it("« Faire un avenant » n'est offert que sur un document qui peut en recevoir un", async () => {
    rendreDocuments(routesDocuments());
    await screen.findByText("0421_AV1.gdoc");

    expect(await menuDe("0421_CE.gdoc")).toContain("Faire un avenant");
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
    expect(await menuDe("0421_PC.gdoc")).not.toContain("Faire un avenant");
  });

  it("« Faire un avenant » mène à la génération de l'avenant rattaché au document", async () => {
    const { router } = rendreDocuments(routesDocuments());

    await menuDe("0421_CE.gdoc");
    fireEvent.click(screen.getByRole("menuitem", { name: "Faire un avenant" }));

    await waitFor(() =>
      expect(router.state.location.pathname).toBe("/etudes/42/documents/nouveau"),
    );
    expect(router.state.location.search).toBe(`?avenant-de=7&type=${TYPE_AVENANT.id}`);
  });

  it("l'avenant demandé par l'adresse se vérifie aussitôt, sur son document d'origine", async () => {
    const corps: Record<string, unknown>[] = [];
    simulerApi(MEMBRE_MANAGE, routesDocuments(corps));
    rendrePage(
      <GenerationEtude etudeId="42" />,
      `/etudes/42/documents/nouveau?avenant-de=7&type=${TYPE_AVENANT.id}`,
    );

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
                { id: TYPE_AVENANT.id, code: "AV", code_affiche: "AV", libelle: "Avenant" },
                { id: 20, code: "AVX", code_affiche: "AVX", libelle: "Avenant exceptionnel" },
              ],
            },
          ],
          total: 1,
          limit: 200,
          offset: 0,
        }),
    ];
    const { router } = rendreDocuments(routesPlusieurs);

    expect(await menuDe("0421_CE.gdoc")).toEqual(
      expect.arrayContaining(["Faire un avenant", "Faire un avenant exceptionnel"]),
    );
    fireEvent.click(screen.getByRole("menuitem", { name: "Faire un avenant exceptionnel" }));

    await waitFor(() => expect(router.state.location.search).toBe("?avenant-de=7&type=20"));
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
    await verifier(TYPE_CE);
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
    // Un document corrigé à la main se réexporte : le bouton reste disponible, et son aide dit
    // qu'il remplace le PDF précédent.
    const exporter = screen.getByRole("button", { name: "Exporter en PDF" });
    fireEvent.focus(exporter);
    expect(await screen.findByText("Remplace le PDF précédent.")).toBeDefined();
  });

  it("retire l'aperçu une fois le document généré : un second clic ne le remplace pas", async () => {
    rendre();
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    expect(await screen.findByText("Document généré")).toBeDefined();
    expect(screen.queryByRole("button", { name: "Générer le document" })).toBeNull();
    // Le résultat ramène aux documents de l'étude, le nouveau désigné ; ou repart d'un choix.
    expect(
      screen.getByRole("link", { name: "Voir dans les documents de l'étude" }),
    ).toHaveProperty("href", expect.stringContaining("/etudes/42/documents?document=9"));
    fireEvent.click(screen.getByRole("button", { name: "Générer un autre document" }));
    expect(await screen.findByRole("button", { name: "Vérifier" })).toBeDefined();
  });

  it("nomme la diapositive à reprendre, export compris (GEN-12)", async () => {
    const message =
      "Diapositive 4 (phase 2) : le texte ne tient pas dans son cadre, même à 10 pt. Il n'est " +
      "pas coupé : reprenez cette diapositive à la main.";
    rendre(
      routes({
        generation: () =>
          reponseJson(
            { ...documentGenere(), avertissements: [{ code: "texte_deborde", message }] },
            201,
          ),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));

    expect(await screen.findByText(message)).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Exporter en PDF" }));
    expect(await screen.findByRole("button", { name: "Exporter en PDF" })).toBeDefined();
    expect(screen.getByText(message)).toBeDefined();
  });

  it("dit ce qui s'est passé quand l'export échoue, sans perdre le document", async () => {
    rendre(
      routes({
        pdf: () => reponseErreur("conflict", 409, { raison: "document_absent_du_drive" }),
      }),
    );
    await verifier(TYPE_CE);
    fireEvent.click(await screen.findByRole("button", { name: "Générer le document" }));
    fireEvent.click(await screen.findByRole("button", { name: "Exporter en PDF" }));

    expect(await screen.findByRole("alert")).toBeDefined();
    expect(screen.getByText("Document généré")).toBeDefined();
  });
});

describe("correction des phases et des livrables (GEN-17)", () => {
  const PHASE = {
    numero: 1,
    titre: "Réalisation",
    description: null,
    offerte: false,
    optionnelle: false,
    nb_jeh: 30,
    semaine_debut: 1,
    semaine_fin: 6,
    intervenants: [{ hubspot_contact_id: "101", nb_jeh: 30 }],
  };
  const apercuPc = (nbJeh: number) =>
    apercu({
      type_document_id: TYPE_PC.id,
      type_code: TYPE_PC.code,
      demandes: [
        { sorte: "phases", phases: [{ ...PHASE, nb_jeh: nbJeh }], intervenants: ["101"] },
        {
          sorte: "livrables",
          livrables: [
            {
              id: "aaaa0001",
              nom: "Site",
              format: null,
              fonctionnalites: null,
              utilisation: null,
              ressources: null,
              limites: null,
              phase: 1,
            },
          ],
          phases: [{ numero: 1, titre: "Réalisation" }],
        },
      ],
    });

  it("enregistre la correction avant la génération, puis la refuse sur un contenu incohérent", async () => {
    const motif = "Corrigez le prix dans HubSpot, ou les phases dans la fenêtre.";
    const incoherence = {
      nature: "contenu_incoherent" as const,
      nature_libelle: "Prix des phases différent de HubSpot",
      comparaison: [{ libelle: "Prix total", etic_docs: "2 050 €", hubspot: "12 300 €" }],
      message: motif,
      details: {},
    };
    const corps: Record<string, unknown>[] = [];
    rendre(
      routes({
        simulation: () => reponseJson(apercuPc(30)),
        correction: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson({
            apercu: {
              ...apercuPc(5),
              generation_possible: false,
              incoherences_ouvertes: [incoherence],
            },
            incoherences_creees: [incoherence],
          });
        },
      }),
    );
    await verifier(TYPE_PC);

    fireEvent.click(await screen.findByRole("button", { name: "Corriger" }));
    expect(screen.getByText("Enregistrer modifie le JSON d'étude.")).toBeDefined();
    fireEvent.change(screen.getByLabelText("JEH"), { target: { value: "5" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({
      etude_id: 42,
      type_document_id: TYPE_PC.id,
      // Le document d'origine de l'aperçu, que l'aperçu recalculé reprend (aucun pour une PC).
      document_parent_id: null,
      confirmation: true,
      // Un seul intervenant : pas de saisie, le serveur lui donne tous les JEH (PHA-05).
      phases: [{ nb_jeh: 5, intervenants: [] }],
      livrables: [{ id: "aaaa0001", nom: "Site", phase: 1 }],
    });
    // Annoncée par la correction, puis servie par l'aperçu recalculé, qui dit pourquoi la
    // génération est refusée — jamais déguisée en donnée manquante.
    expect(await screen.findAllByText("Prix des phases différent de HubSpot")).toHaveLength(2);
    expect(screen.getByText("Incohérence à corriger")).toBeDefined();
    expect(
      screen.getByText("Ce document ne peut pas être généré tant que l'étude est incohérente"),
    ).toBeDefined();
    expect(screen.queryByText(/donnée.* à compléter/)).toBeNull();
    expect(
      inactif(screen.getByRole("button", { name: "Générer le document" })),
    ).toBe(true);
  });

  it("relance l'aperçu sur un intervenant ajouté dans HubSpot : l'éditeur l'ajoute, saisie gardée", async () => {
    // Paul (102) devient intervenant pendant que la fenêtre est ouverte : le serveur refuse la
    // correction sans rien écrire, l'aperçu relancé le sert à l'éditeur, qui garde la saisie.
    const apresAjout = () => {
      const base = apercuPc(30);
      return {
        ...base,
        demandes: base.demandes.map((demande) =>
          demande.sorte === "phases" ? { ...demande, intervenants: INTERVENANTS } : demande,
        ),
      };
    };
    let simulations = 0;
    const simulation = rendre(
      routes({
        simulation: () => {
          simulations += 1;
          return reponseJson(simulations === 1 ? apercuPc(30) : apresAjout());
        },
        correction: () =>
          reponseErreur("conflict", 409, {
            raison: "correction_incoherente",
            ecarts: ["repartition_a_saisir"],
          }),
      }),
    );
    await verifier(TYPE_PC);

    fireEvent.click(await screen.findByRole("button", { name: "Corriger" }));
    expect(screen.queryByText("Répartition des JEH")).toBeNull();
    fireEvent.change(screen.getByLabelText("Titre"), { target: { value: "Réalisation revue" } });
    fireEvent.change(screen.getByLabelText("Description"), { target: { value: "Plus court." } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));

    expect(await screen.findByText("Répartition des JEH")).toBeDefined();
    expect(((await screen.findByLabelText("Paul Durand")) as HTMLInputElement).value).toBe("");
    expect((screen.getByLabelText("Titre") as HTMLInputElement).value).toBe("Réalisation revue");
    expect((screen.getByLabelText("Description") as HTMLTextAreaElement).value).toBe(
      "Plus court.",
    );
    expect(
      screen.getByText(
        "Un intervenant a été ajouté à la transaction : saisissez sa part des JEH.",
      ),
    ).toBeDefined();
    expect(screen.getByText("Refus : conflict.")).toBeDefined();
    expect(simulation.appels.filter((a) => a.url.includes("/generation/simulation"))).toHaveLength(
      2,
    );
  });

  it("garde l'aperçu sur un autre refus de la correction : étude devenue incohérente", async () => {
    const simulation = rendre(
      routes({
        simulation: () => reponseJson(apercuPc(30)),
        correction: () => reponseErreur("conflict", 409, { raison: "etude_incoherente" }),
      }),
    );
    await verifier(TYPE_PC);

    fireEvent.click(await screen.findByRole("button", { name: "Corriger" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));

    expect(await screen.findByText("Refus : conflict.")).toBeDefined();
    expect(screen.getByRole("button", { name: "Enregistrer la correction" })).toBeDefined();
    expect(simulation.appels.filter((a) => a.url.includes("/generation/simulation"))).toHaveLength(
      1,
    );
  });

  it("corrige les éléments client et leurs phases dans le même éditeur (GEN-16)", async () => {
    const corps: Record<string, unknown>[] = [];
    const avecElements = () => {
      const base = apercuPc(30);
      return {
        ...base,
        demandes: [
          ...base.demandes,
          {
            sorte: "elements_client" as const,
            elements_client: [
              {
                nom: "Charte",
                format: null,
                fonctionnalites: null,
                utilisation: null,
                ressources: null,
                phases: [],
              },
            ],
            phases: [{ numero: 1, titre: "Réalisation" }],
          },
        ],
      };
    };
    rendre(
      routes({
        simulation: () => reponseJson(avecElements()),
        correction: (_url, init) => {
          corps.push(corpsEnvoye(init));
          return reponseJson({ apercu: avecElements(), incoherences_creees: [] });
        },
      }),
    );
    await verifier(TYPE_PC);

    expect(await screen.findByText("Phases, livrables et éléments client")).toBeDefined();
    expect(screen.getByText("1 phase, 1 livrable, 1 élément client")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Corriger" }));
    expect(screen.getByText("Rattachez-le à au moins une phase.")).toBeDefined();
    fireEvent.click(screen.getByRole("checkbox", { name: "1. Réalisation" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({ elements_client: [{ nom: "Charte", phases: [1] }] });
  });
});

describe("saisies non enregistrées et actions en vol", () => {
  /** Une réponse tenue en suspens : l'action reste en vol jusqu'à `liberer`. */
  function reponseTenue() {
    let liberer: (reponse: Response) => void = () => undefined;
    const promesse = new Promise<Response>((resoudre) => {
      liberer = resoudre;
    });
    return { route: () => promesse as unknown as Response, liberer: (r: Response) => liberer(r) };
  }

  const boutonGenerer = () =>
    screen.getByRole("button", { name: "Générer le document" }) as HTMLButtonElement;
  const boutonVerifier = () =>
    screen.getByRole("button", { name: "Vérifier" }) as HTMLButtonElement;

  const apercuTypeClient = (typeClient: "particulier" | "entreprise") =>
    apercu({ demandes: [{ sorte: "type_client", type_client: typeClient, enregistre: true }] });

  const apercuAcompte = (pourcentage: number) =>
    apercu({
      demandes: [
        {
          sorte: "acompte",
          actif: true,
          pourcentage,
          enregistre: true,
          montants: null,
          sans_montants: null,
        },
      ],
    });

  const apercuLivrables = () =>
    apercu({
      demandes: [
        {
          sorte: "livrables",
          livrables: [
            {
              id: "aaaa0001",
              nom: "Site",
              format: null,
              fonctionnalites: null,
              utilisation: null,
              ressources: null,
              limites: null,
              phase: null,
            },
          ],
          phases: [],
        },
      ],
    });

  it("gèle « Générer » et « Vérifier à nouveau » pendant l'enregistrement du type de client", async () => {
    const tenue = reponseTenue();
    rendre(
      routes({
        simulation: () => reponseJson(apercuTypeClient("entreprise")),
        typeClient: tenue.route,
      }),
    );
    await verifier(TYPE_CE);
    await waitFor(() => expect(inactif(boutonGenerer())).toBe(false));

    fireEvent.click(screen.getByRole("radio", { name: "Particulier" }));
    await waitFor(() => expect(inactif(boutonGenerer())).toBe(true));
    expect(inactif(boutonVerifier())).toBe(true);

    tenue.liberer(reponseJson(apercuTypeClient("particulier")));
    await waitFor(() => expect(inactif(boutonGenerer())).toBe(false));
    expect(inactif(boutonVerifier())).toBe(false);
  });

  it("gèle « Vérifier à nouveau » pendant l'enregistrement de l'acompte", async () => {
    const tenue = reponseTenue();
    rendre(routes({ simulation: () => reponseJson(apercuAcompte(30)), acompte: tenue.route }));
    await verifier(TYPE_CE);

    fireEvent.change(await screen.findByLabelText("Pourcentage visé du montant total HT"), {
      target: { value: "40" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(inactif(boutonVerifier())).toBe(true));

    tenue.liberer(reponseJson(apercuAcompte(40)));
    await waitFor(() => expect(inactif(boutonGenerer())).toBe(false));
    expect(inactif(boutonVerifier())).toBe(false);
  });

  it("après un refus, le type de client revient à la valeur enregistrée", async () => {
    rendre(
      routes({
        simulation: () => reponseJson(apercuTypeClient("entreprise")),
        typeClient: () => reponseErreur("hubspot_unavailable", 502),
      }),
    );
    await verifier(TYPE_CE);

    fireEvent.click(await screen.findByRole("radio", { name: "Particulier" }));
    await screen.findByRole("alert");
    expect(coche(screen.getByRole("radio", { name: "Entreprise" }))).toBe(
      true,
    );
    expect(coche(screen.getByRole("radio", { name: "Particulier" }))).toBe(
      false,
    );
  });

  it("refuse de générer tant qu'un acompte modifié n'est pas enregistré", async () => {
    rendre(routes({ simulation: () => reponseJson(apercuAcompte(30)) }));
    await verifier(TYPE_CE);
    await waitFor(() => expect(inactif(boutonGenerer())).toBe(false));

    const champ = screen.getByLabelText("Pourcentage visé du montant total HT");
    fireEvent.change(champ, { target: { value: "40" } });
    expect(inactif(boutonGenerer())).toBe(true);
    expect(screen.getByText("Enregistrez d'abord vos modifications.")).toBeDefined();

    // Un pourcentage hors bornes dit pourquoi « Enregistrer » ne répond pas.
    const enregistrer = () =>
      screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    for (const hors of ["0", "0.5", "99.5", "99.99", "100", "30.123"]) {
      fireEvent.change(champ, { target: { value: hors } });
      expect(screen.getByText("De 1 % à 99 %, au centième.")).toBeDefined();
      expect(enregistrer().disabled).toBe(true);
    }
    // La plage du serveur : de 1 % à 99 % inclus, au centième.
    for (const dedans of ["1", "30.25", "99"]) {
      fireEvent.change(champ, { target: { value: dedans } });
      expect(screen.queryByText("De 1 % à 99 %, au centième.")).toBeNull();
      expect(enregistrer().disabled).toBe(false);
    }
    fireEvent.change(champ, { target: { value: "0" } });

    // Revenir à la valeur enregistrée lève le motif.
    fireEvent.change(champ, { target: { value: "30" } });
    expect(inactif(boutonGenerer())).toBe(false);
    expect(screen.queryByText("Enregistrez d'abord vos modifications.")).toBeNull();
  });

  it("refuse de générer tant qu'une correction est ouverte", async () => {
    rendre(routes({ simulation: () => reponseJson(apercuLivrables()) }));
    await verifier(TYPE_CE);
    await waitFor(() => expect(inactif(boutonGenerer())).toBe(false));

    fireEvent.click(screen.getByRole("button", { name: "Corriger" }));
    expect(inactif(boutonGenerer())).toBe(true);
    expect(screen.getByText("Enregistrez d'abord vos modifications.")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(inactif(boutonGenerer())).toBe(false);
  });

  it("l'accord de régénération ne survit pas à une nouvelle vérification", async () => {
    rendre(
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
                message: "Ce document est signé : il sera conservé.",
              },
              demandes: [{ sorte: "confirmation", document_id: 7, avenant: null }],
            }),
          ),
      }),
    );
    await verifier(TYPE_CE);

    fireEvent.click(await screen.findByRole("checkbox", { name: /Régénérer quand même/ }));
    expect(inactif(boutonGenerer())).toBe(false);
    fireEvent.click(boutonVerifier());
    await waitFor(() =>
      expect(
        coche(screen.getByRole("checkbox", { name: /Régénérer quand même/ })),
      ).toBe(false),
    );
    expect(inactif(boutonGenerer())).toBe(true);
  });
});
