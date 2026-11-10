/**
 * Phasage depuis la fiche d'une étude — ADM-06, PHA-01 à PHA-06.
 *
 * Propriétés que cet écran doit tenir :
 *   • une étude sans analyse n'est pas une étude en défaut : elle est invitée à
 *     déposer, pas avertie d'une erreur ; une convention cadre suit le même
 *     parcours, réduit à sa CC, sa synthèse et son type de client ;
 *   • rien ne pousse : une analyse `en_cours` est INTERROGÉE, et l'interrogation
 *     s'arrête dès que l'état n'attend plus le serveur ;
 *   • ce qui manque et ce qui s'écarte se lit tel que le serveur le rédige —
 *     jamais un chemin de champ brut ; seul un écart qui compare deux valeurs
 *     les montre côte à côte, et chacun dit quoi faire ;
 *   • un contrôle de cohérence qui n'a PAS pu avoir lieu ne se confond pas avec
 *     un contrôle sans écart ;
 *   • les issues de l'attente sont des actions distinctes, et seule la reprise
 *     de zéro abandonne le travail fait ;
 *   • la répartition des JEH entre plusieurs intervenants ne part que si chaque
 *     phase tombe juste, et un refus du serveur se lit ;
 *   • l'aperçu montre ce qui sera écrit, et la confirmation dit ce qu'elle
 *     remplace.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { PhasageEtude } from "./PhasageEtude";
import { NATURES_DEPOT } from "../lib/phasage";
import { choisir, coche, inactif, optionsDe, valeurAffichee } from "../test/controles";
import {
  intervalleInterrogation,
  INTERVALLE_LENT_MS,
  INTERVALLE_RAPIDE_MS,
  DUREE_RAPIDE_MS,
} from "../hooks/usePhasage";
import {
  ANALYSE,
  ETAT_PHASAGE_VIDE,
  JSON_ETUDE,
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";
import type {
  AnalysePhasage,
  ApercuPhasage,
  ChangementsPhasage,
  DocumentAnalysable,
  EcartPhasage,
  EtatPhasage,
  ManquePhasage,
  RepartitionPhasage,
  ResultatAnalyse,
} from "../types/api";

/** Aperçu complet : c'est le payload que l'application écrirait. */
const APERCU = {
  changements: null,
  avertissement_phases_gratuites: null as string | null,
  json_etude: {
    ...JSON_ETUDE.payload,
    synthese: { description: "Refonte du site vitrine", objectifs: "Doubler le trafic", limites: null },
    phases: [
      {
        numero: 1,
        titre: "Cadrage et maquettes",
        description: null,
        nb_jeh: 4,
        prix_jeh: 450,
        prix_phase: 1800,
        date_debut: "2026-10-01",
        date_fin: "2026-10-15",
        semaine_debut: 1,
        semaine_fin: 2,
        intervenants: [{ hubspot_contact_id: "101", nb_jeh: 4 }],
        offerte: false,
        optionnelle: false,
      },
    ],
    livrables: [
      {
        nom: "Maquettes Figma",
        fonctionnalites: null,
        utilisation: null,
        ressources: null,
        format: "Figma",
        phase: 1,
        id: "0a1b2c3d",
      },
    ],
    elements_client: [
      { nom: "Chartes graphiques", fonctionnalites: null, utilisation: null, ressources: null, format: null },
    ],
    totaux: {
      prix_total: 1800,
      nb_jeh_total: 4,
      nb_jeh_factures: 4,
      jeh_par_intervenant: [{ hubspot_contact_id: "101", nb_jeh: 4 }],
    },
  },
} satisfies ApercuPhasage;

/** La convention d'étude, un document de l'étude que l'analyse peut lire. */
const DOCUMENT_CE = {
  id: 31,
  nature: "CE",
  nature_libelle: "Convention d'étude",
  nom_fichier: "CE - Refonte du site",
  lien_drive: "https://docs.google.com/presentation/d/ce-31",
  statut: "brouillon",
  statut_libelle: "Généré",
  created_at: "2026-09-02T09:00:00Z",
} satisfies DocumentAnalysable;

/** Ce que le document a donné d'une analyse incomplète : la phase 2 n'a pas de JEH. */
const RESULTAT_INCOMPLET = {
  synthese: { description: "Refonte du site vitrine", objectifs: null, limites: null },
  phases: [
    {
      numero: 1,
      titre: "Cadrage",
      description: null,
      nb_jeh: 4,
      prix_jeh: null,
      semaine_debut: 1,
      semaine_fin: 2,
      date_debut: null,
      date_fin: null,
      offerte: false,
      optionnelle: false,
    },
    {
      numero: 2,
      titre: "Développement",
      description: "Le site",
      nb_jeh: null,
      prix_jeh: null,
      semaine_debut: 3,
      semaine_fin: 6,
      date_debut: null,
      date_fin: null,
      offerte: false,
      optionnelle: false,
    },
  ],
  livrables: [],
  elements_client: [],
} satisfies ResultatAnalyse;

const MANQUE_JEH_PHASE_2 = {
  champ: "phases[1].nb_jeh",
  element_libelle: "Phase 2 — nombre de JEH",
  raison: "Le document n'indique pas le nombre de JEH de cette phase.",
  bloquant: true,
  cible: { type: "phase", rang: 1 },
} satisfies ManquePhasage;

const MANQUE_DESCRIPTION_PHASE_1 = {
  champ: "phases[0].description",
  element_libelle: "Phase 1 — description",
  raison: "Aucune description pour cette phase.",
  bloquant: false,
  cible: { type: "phase", rang: 0 },
} satisfies ManquePhasage;

const MANQUE_OBJECTIFS = {
  champ: "synthese.objectifs",
  element_libelle: "Synthèse — objectifs",
  raison: "Le document n'énonce pas d'objectifs.",
  bloquant: false,
  cible: { type: "synthese", rang: null },
} satisfies ManquePhasage;

/** Ce que l'application changera : une phase ajoutée, une modifiée, un livrable retiré, deux
 *  phases inchangées, des montants à écrire dans HubSpot et un montant imprimé qui diffère. */
const CHANGEMENTS = {
  differences: [
    {
      bloc: "phases",
      libelle: "Phases",
      ajoutes: [
        { libelle: "Phase 3 — Recette", champs: [{ champ: "nb_jeh", libelle: "JEH", avant: null, apres: "2" }] },
      ],
      modifies: [
        {
          libelle: "Phase 1 — Cadrage",
          champs: [{ champ: "prix_jeh", libelle: "Prix du JEH", avant: "400,00 €", apres: "450,00 €" }],
        },
      ],
      retires: [],
      inchanges: 2,
    },
    {
      bloc: "livrables",
      libelle: "Livrables",
      ajoutes: [],
      modifies: [],
      retires: [
        { libelle: "Ancien livrable", champs: [{ champ: "format", libelle: "Format", avant: null, apres: "PDF" }] },
      ],
      inchanges: 0,
    },
    { bloc: "synthese", libelle: "Synthèse", ajoutes: [], modifies: [], retires: [], inchanges: 0 },
  ],
  proprietes_hubspot: [
    {
      propriete: "montant_total_sans_frais",
      libelle: "Montant total sans frais",
      actuelle: null,
      nouvelle: "2 250,00 €",
    },
    { propriete: "date_de_fin", libelle: "Date de fin", actuelle: "01/03/2027", nouvelle: "31/03/2027" },
    {
      propriete: "garantie",
      libelle: "Durée de la garantie (en mois)",
      actuelle: "1 mois",
      nouvelle: "3 mois",
    },
  ],
  avertissement_montant: "Le document imprime 9 000 € ; le total calculé est de 2 250,00 €.",
} satisfies ChangementsPhasage;

/** Deux intervenants sur la transaction : la phase 1 est pré-remplie, la phase 2 est à saisir.
 *  Le contact 102 n'a pas de nom connu dans HubSpot. */
const REPARTITION = {
  intervenants: ["101", "102"],
  phases: [
    {
      numero: 1,
      titre: "Cadrage",
      nb_jeh: 4,
      intervenants: [
        { hubspot_contact_id: "101", nb_jeh: 2 },
        { hubspot_contact_id: "102", nb_jeh: 2 },
      ],
    },
    {
      numero: 2,
      titre: "Développement",
      nb_jeh: 6,
      intervenants: [
        { hubspot_contact_id: "101", nb_jeh: 0 },
        { hubspot_contact_id: "102", nb_jeh: 0 },
      ],
    },
  ],
} satisfies RepartitionPhasage;

const ECART_REPARTITION = {
  ecart: "repartition_a_saisir",
  ecart_libelle: "Répartition des JEH à saisir",
  comparaison: [],
  consigne: "La transaction compte 2 intervenants : saisissez les JEH de chacun, phase par phase.",
} satisfies EcartPhasage;

function analyse(modifications: Partial<AnalysePhasage> = {}): AnalysePhasage {
  return { ...ANALYSE, ...modifications };
}

function etat(modifications: Partial<EtatPhasage> = {}): EtatPhasage {
  return { ...ETAT_PHASAGE_VIDE, ...modifications };
}

interface Action {
  url: string;
  corps: unknown;
}

/**
 * Serveur simulé du phasage.
 *
 * `etats` est servi dans l'ordre, le dernier valant pour toutes les lectures
 * suivantes : c'est ce qui permet de suivre une analyse qui change d'état entre
 * deux interrogations. Les routes d'action sont déclarées AVANT la route
 * générique, que `simulerApi` capturerait sinon (première correspondance gagne).
 */
function simulerPhasage(etats: EtatPhasage[], echec?: { url: string; reponse: Response }) {
  const lectures: string[] = [];
  const actions: Action[] = [];

  function action(url: string, init?: RequestInit): Response {
    const corps = init?.body;
    actions.push({
      url,
      corps: corps instanceof FormData ? corps : corps ? JSON.parse(String(corps)) : null,
    });
    if (echec && url.includes(echec.url)) return echec.reponse.clone();
    return reponseJson(etats[etats.length - 1]?.analyse ?? ANALYSE);
  }

  const { appels } = simulerApi(MEMBRE_MANAGE, [
    ["/api/v1/phasage/42/document", (url, init) => action(url, init)],
    ["/api/v1/phasage/42/reverifier", (url, init) => action(url, init)],
    ["/api/v1/phasage/42/completer", (url, init) => action(url, init)],
    ["/api/v1/phasage/42/repartir", (url, init) => action(url, init)],
    ["/api/v1/phasage/42/corriger", (url, init) => action(url, init)],
    ["/api/v1/phasage/42/appliquer", (url, init) => action(url, init)],
    ["/api/v1/phasage/42/abandonner", (url, init) => action(url, init)],
    [
      "/api/v1/etudes/intervenants",
      () =>
        reponseJson({
          items: [{ hubspot_contact_id: "101", nom: "Camille Martin (HubSpot)" }],
          sources_indisponibles: [],
        }),
    ],
    [
      "/api/v1/phasage",
      (url, init) => {
        if (init?.method === "POST") return action(url, init);
        const courant = etats[Math.min(lectures.length, etats.length - 1)] ?? ETAT_PHASAGE_VIDE;
        lectures.push(url);
        return reponseJson(courant);
      },
    ],
  ]);

  return { appels, actions, lectures };
}

function rendre() {
  return rendrePage(<PhasageEtude etudeId="42" />, "/etudes/42", "/etudes/:id");
}
function pdf(nom = "phasage.pdf") {
  return new File(["%PDF-1.7 contenu"], nom, { type: "application/pdf" });
}

/** Choisit le fichier d'un dépôt et sa nature — obligatoire, sans valeur présélectionnée. */
/** Le champ caché de la zone de dépôt (`FileDropZone`) : son choix se lit après coup. */
function champFichier() {
  return document.querySelector<HTMLInputElement>('input[type="file"]')!;
}

async function choisirDocument(fichier: File, nature: string | null = "phasage") {
  fireEvent.change(champFichier(), { target: { files: [fichier] } });
  await screen.findByText(fichier.name);
  if (nature !== null) {
    const libelle = NATURES_DEPOT.find((element) => element.valeur === nature)!.libelle;
    await choisir(screen.getByLabelText("Nature du document"), libelle);
  }
}

describe("phasage d'une étude", () => {
  it("exige la nature du document : aucune n'est présélectionnée, l'envoi est refusé sans elle", async () => {
    // Une étude BC : le serveur dit les natures qu'elle admet, seules proposées.
    const { actions } = simulerPhasage([etat({ natures: ["phasage", "PC", "BC"] })]);
    rendre();

    await screen.findByText(/Aucune analyse n'a encore eu lieu/);
    const nature = screen.getByLabelText("Nature du document");
    expect(valeurAffichee(nature)).toBe("Choisir…");
    expect(await optionsDe(nature)).toEqual([
      "Phasage technique",
      "Proposition commerciale",
      "Bon de commande",
    ]);

    await choisirDocument(pdf(), null);
    const bouton = screen.getByRole<HTMLButtonElement>("button", {
      name: "Déposer le document",
    });
    expect(inactif(bouton)).toBe(true);
    fireEvent.click(bouton);
    expect(actions).toHaveLength(0);

    await choisir(nature, "Bon de commande");
    expect(valeurAffichee(nature)).toBe("Bon de commande");
    expect(inactif(bouton)).toBe(false);
    fireEvent.click(bouton);
    await waitFor(() => expect(actions).toHaveLength(1));
    const corps = actions[0]?.corps as FormData;
    expect(corps.get("nature")).toBe("BC");
  });

  it("lance l'analyse d'un document de l'étude, sans dépôt de fichier", async () => {
    const { actions } = simulerPhasage([etat({ documents_analysables: [DOCUMENT_CE] })]);
    rendre();

    await screen.findByText("Analyser un document de l'étude");
    expect(screen.getByText(/Convention d'étude · Généré/)).toBeTruthy();
    fireEvent.change(screen.getAllByLabelText("Contexte de l'étude (facultatif)").at(-1)!, {
      target: { value: "La phase 3 est offerte." },
    });
    fireEvent.click(screen.getByRole("button", { name: `Analyser ${DOCUMENT_CE.nom_fichier}` }));

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/document");
    // Un JSON, pas un multipart : aucun fichier ne part. Pas de reprise sans analyse ouverte.
    expect(actions[0]?.corps).toEqual({
      document_id: 31,
      contexte: "La phase 3 est offerte.",
      reprise: false,
    });
  });

  it("confirme la reprise avant de remplacer une analyse ouverte par un document", async () => {
    const { actions } = simulerPhasage([
      etat({
        depot_possible: false,
        documents_analysables: [DOCUMENT_CE],
        analyse: analyse({ etat: "prete", etat_libelle: "Prête à appliquer", apercu: APERCU }),
      }),
    ]);
    rendre();

    fireEvent.click(
      await screen.findByRole("button", { name: `Analyser ${DOCUMENT_CE.nom_fichier}` }),
    );
    // Rien ne part avant la confirmation.
    const confirmation = await screen.findByRole("alertdialog", {
      name: "Remplacer l'analyse ouverte",
    });
    expect(confirmation.textContent).toMatch(/la remplace, sans rien écrire dans le JSON/);
    expect(actions).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Remplacer l'analyse" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/document");
    expect(actions[0]?.corps).toMatchObject({ document_id: 31, reprise: true });
  });

  it("dit le refus du serveur sur un document, avec son message", async () => {
    simulerPhasage([etat({ documents_analysables: [DOCUMENT_CE] })], {
      url: "/phasage/42/document",
      reponse: reponseErreur("conflict", 409, { raison: "document_absent_du_drive" }),
    });
    rendre();

    fireEvent.click(
      await screen.findByRole("button", { name: `Analyser ${DOCUMENT_CE.nom_fichier}` }),
    );
    await screen.findByText("Refus : conflict.");
  });

  it("montre la source de l'analyse en cours", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          source: "CE",
          source_libelle: "Convention d'étude",
          document_id: 31,
          etat: "en_cours",
        }),
      }),
    ]);
    rendre();

    await screen.findByText(/Convention d'étude :/);
  });

  it("invite à déposer quand l'étude n'a jamais eu d'analyse", async () => {
    const { actions } = simulerPhasage([etat()]);
    rendre();

    await screen.findByText(/Aucune analyse n'a encore eu lieu/);

    await choisirDocument(pdf());
    fireEvent.click(screen.getByRole("button", { name: "Déposer le document" }));

    await waitFor(() => {
      expect(actions).toHaveLength(1);
    });
    const corps = actions[0]?.corps as FormData;
    expect(corps.get("etude_id")).toBe("42");
    expect(corps.get("nature")).toBe("phasage");
    expect((corps.get("fichier") as File).name).toBe("phasage.pdf");
    // Un premier dépôt n'est pas une reprise : l'envoyer en ferait une.
    expect(corps.get("reprise")).toBeNull();
    // Sans contexte saisi, le champ facultatif ne part pas.
    expect(corps.has("contexte")).toBe(false);
  });

  it("choisit le PDF dans une zone de dépôt, refuse un autre type et permet d'en changer", async () => {
    const { actions } = simulerPhasage([etat()]);
    rendre();

    await screen.findByText(/Aucune analyse n'a encore eu lieu/);
    // Pas de contrôle natif (« Choose File ») : la zone de la bibliothèque et son bouton.
    expect(screen.getByRole("button", { name: "Choisir un fichier" })).toBeTruthy();

    fireEvent.change(champFichier(), {
      target: { files: [new File(["texte"], "phasage.docx", { type: "application/msword" })] },
    });
    expect(await screen.findByText(/phasage\.docx\s*: type de fichier non accepté/)).toBeTruthy();

    await choisirDocument(pdf());
    fireEvent.click(screen.getByRole("button", { name: "Changer de fichier" }));
    expect(screen.queryByText("phasage.pdf")).toBeNull();
    expect(screen.getByRole("button", { name: "Choisir un fichier" })).toBeTruthy();
    expect(actions).toHaveLength(0);
  });

  it("joint au dépôt le contexte saisi, sans ses blancs de bord", async () => {
    const { actions } = simulerPhasage([etat()]);
    rendre();

    await screen.findByText(/Aucune analyse n'a encore eu lieu/);
    await choisirDocument(pdf());
    fireEvent.change(screen.getByLabelText("Contexte de l'étude (facultatif)"), {
      target: { value: "  La phase 3 est offerte au client.\n" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Déposer le document" }));

    await waitFor(() => {
      expect(actions).toHaveLength(1);
    });
    const corps = actions[0]?.corps as FormData;
    expect(corps.get("contexte")).toBe("La phase 3 est offerte au client.");
  });

  it("interroge l'état tant que l'analyse travaille, et s'arrête ensuite", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      // Mise `en_cours` à l'instant : la cadence rapprochée s'applique.
      const juste = new Date().toISOString();
      const { lectures } = simulerPhasage([
        etat({ analyse: analyse({ etat: "en_cours", updated_at: juste }) }),
        etat({ analyse: analyse({ etat: "en_cours", updated_at: juste }) }),
        etat({ analyse: analyse({ etat: "incomplete", etat_libelle: "Informations manquantes" }) }),
      ]);
      rendre();

      await vi.waitFor(() => expect(screen.getByText(/L'analyse est en cours/)).toBeTruthy());
      expect(lectures).toHaveLength(1);

      await vi.advanceTimersByTimeAsync(INTERVALLE_RAPIDE_MS + 100);
      await vi.waitFor(() => expect(lectures).toHaveLength(2));

      await vi.advanceTimersByTimeAsync(INTERVALLE_RAPIDE_MS + 100);
      await vi.waitFor(() => expect(lectures).toHaveLength(3));

      // L'analyse attend désormais l'utilisateur : plus rien n'est interrogé.
      await vi.advanceTimersByTimeAsync(INTERVALLE_RAPIDE_MS * 5);
      expect(lectures).toHaveLength(3);
    } finally {
      vi.useRealTimers();
    }
  });

  it("choisit une cadence qui se détend sans jamais lâcher l'analyse", () => {
    const enCours = analyse({ etat: "en_cours", updated_at: "2026-09-20T09:00:00Z" });
    const debut = Date.parse("2026-09-20T09:00:00Z");
    // Deux minutes de cadence rapprochée depuis la mise `en_cours`, quel que soit le nombre de
    // rendus ou d'interrogations entre-temps.
    expect(intervalleInterrogation(enCours, debut + 30_000)).toBe(INTERVALLE_RAPIDE_MS);
    expect(intervalleInterrogation(enCours, debut + DUREE_RAPIDE_MS - 1)).toBe(
      INTERVALLE_RAPIDE_MS,
    );
    expect(intervalleInterrogation(enCours, debut + DUREE_RAPIDE_MS)).toBe(INTERVALLE_LENT_MS);
    // Un état qui attend l'utilisateur, ou terminal, n'est plus interrogé.
    expect(intervalleInterrogation(analyse({ etat: "en_attente" }), debut)).toBe(false);
    expect(intervalleInterrogation(analyse({ etat: "appliquee" }), debut)).toBe(false);
    expect(intervalleInterrogation(null, debut)).toBe(false);
  });

  it("dit ce qui manque en « À compléter » : bloquants d'abord, facultatifs repliés", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          resultat: RESULTAT_INCOMPLET,
          manques: [MANQUE_JEH_PHASE_2, MANQUE_DESCRIPTION_PHASE_1, MANQUE_OBJECTIFS],
        }),
      }),
    ]);
    rendre();

    await screen.findByText("À compléter");
    expect(screen.getByText("1 pour appliquer · 2 facultatifs")).toBeTruthy();
    // Le bloquant est nommé par son élément ; le chemin brut ne sort jamais.
    expect(screen.getByText("Phase 2 — nombre de JEH")).toBeTruthy();
    expect(screen.queryByText(/phases\[/)).toBeNull();
    // Les facultatifs sont repliés sous leur compte.
    const replie = screen.getByRole("button", { name: /Facultatifs/ });
    expect(replie.textContent).toContain("2");
    expect(replie.getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByText("Phase 1 — description")).toBeNull();
    fireEvent.click(replie);
    expect(await screen.findByText("Phase 1 — description")).toBeTruthy();
    expect(screen.getByText("Synthèse — objectifs")).toBeTruthy();
  });

  it("n'applique pas une analyse incomplète : le bouton reste désactivé", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          resultat: RESULTAT_INCOMPLET,
          manques: [MANQUE_JEH_PHASE_2],
        }),
      }),
    ]);
    rendre();

    const bouton = await screen.findByRole<HTMLButtonElement>("button", {
      name: "Confirmer et appliquer au JSON d'étude",
    });
    expect(inactif(bouton)).toBe(true);
    // Le bouton dit pourquoi.
    expect(screen.getByText("Complétez d'abord ce qui est nécessaire pour appliquer.")).toBeTruthy();
    fireEvent.click(bouton);
    expect(actions).toHaveLength(0);
    // L'aperçu part du résultat : la phase sans JEH s'y lit.
    expect(screen.getByText("Développement")).toBeTruthy();
  });

  it("ouvre la correction de la seule phase de la ligne, et l'envoie", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          resultat: RESULTAT_INCOMPLET,
          manques: [MANQUE_JEH_PHASE_2],
        }),
      }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Compléter Phase 2 — nombre de JEH" }));

    // Seule la phase 2 est ouverte : ni la phase 1, ni les livrables.
    await screen.findByText("Phase 2", { selector: "p" });
    expect(screen.queryByText("Phase 1", { selector: "p" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Ajouter un livrable" })).toBeNull();
    // Sans JEH, l'envoi est retenu.
    const enregistrer = screen.getByRole<HTMLButtonElement>("button", { name: "Enregistrer" });
    expect(enregistrer.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("JEH"), { target: { value: "3" } });
    expect(enregistrer.disabled).toBe(false);
    fireEvent.click(enregistrer);

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/corriger");
    const corps = actions[0]?.corps as { phases: { origine: number; nb_jeh: number | null }[] };
    // La phase 1, non ouverte, repart telle quelle — son JEH connu — ; la phase 2 porte 3.
    expect(corps.phases.map((phase) => [phase.origine, phase.nb_jeh])).toEqual([
      [1, 4],
      [2, 3],
    ]);
  });

  it("ouvre la correction de la synthèse, pré-remplie, et l'envoie seule", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          resultat: RESULTAT_INCOMPLET,
          manques: [MANQUE_JEH_PHASE_2, MANQUE_OBJECTIFS],
        }),
      }),
    ]);
    rendre();

    // Les facultatifs sont repliés : on les déplie d'abord.
    fireEvent.click(await screen.findByRole("button", { name: /Facultatifs/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Compléter Synthèse — objectifs" }));

    expect(screen.getByLabelText<HTMLTextAreaElement>("Description").value).toBe(
      "Refonte du site vitrine",
    );
    fireEvent.change(screen.getByLabelText("Objectifs"), { target: { value: " Doubler le trafic " } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/corriger");
    // La synthèse seule, remplacée en entier : un champ vide part à null.
    expect(actions[0]?.corps).toEqual({
      synthese: {
        description: "Refonte du site vitrine",
        objectifs: "Doubler le trafic",
        limites: null,
      },
    });
  });

  it("propose de passer en « Offerte » une phase mise à 0 JEH, sans la refuser", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          resultat: RESULTAT_INCOMPLET,
          manques: [MANQUE_JEH_PHASE_2],
        }),
      }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Compléter Phase 2 — nombre de JEH" }));
    await screen.findByText("Phase 2", { selector: "p" });
    fireEvent.change(screen.getByLabelText("JEH"), { target: { value: "0" } });

    expect(screen.getByText("Phase à 0 € : si elle est gratuite, passez-la en « Offerte ».")).toBeTruthy();
    const enregistrer = screen.getByRole<HTMLButtonElement>("button", { name: "Enregistrer" });
    expect(enregistrer.disabled).toBe(false);
  });

  it("avertit d'une phase à 0 € dans une analyse prête, qui reste applicable", async () => {
    const message =
      "La phase 2 est à 0 € : si elle est gratuite, marquez-la offerte. Sinon, donnez ses JEH et son prix.";
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: { ...APERCU, avertissement_phases_gratuites: message },
        }),
      }),
    ]);
    rendre();

    expect(await screen.findByText(message)).toBeTruthy();
    const bouton = screen.getByRole<HTMLButtonElement>("button", {
      name: "Confirmer et appliquer au JSON d'étude",
    });
    expect(inactif(bouton)).toBe(false);
  });

  it("montre une analyse prête avec ses facultatifs repliés, et reste applicable", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: APERCU,
          manques: [MANQUE_OBJECTIFS],
        }),
      }),
    ]);
    rendre();

    await screen.findByText("À compléter");
    expect(screen.getByRole("button", { name: /Facultatifs/ }).textContent).toContain("1");
    const bouton = screen.getByRole<HTMLButtonElement>("button", {
      name: "Confirmer et appliquer au JSON d'étude",
    });
    expect(inactif(bouton)).toBe(false);
  });

  it("présente l'aperçu dans l'ordre : à compléter, ce qui change, HubSpot, avertissement", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: { ...APERCU, changements: CHANGEMENTS },
          manques: [MANQUE_OBJECTIFS],
        }),
      }),
    ]);
    rendre();

    const titres = (
      await screen.findAllByRole("heading", { level: 2 })
    ).map((titre) => titre.textContent);
    const ordre = ["À compléter", "Ce qui change", "Mis à jour dans HubSpot"].map((titre) =>
      titres.indexOf(titre),
    );
    expect(ordre.every((rang) => rang >= 0)).toBe(true);
    expect([...ordre].sort((a, b) => a - b)).toEqual(ordre);

    // Ce qui change : ajout, modification (ancienne → nouvelle), retrait, inchangés repliés.
    expect(screen.getByText("Phase 3 — Recette")).toBeTruthy();
    expect(screen.getByText("Ajout")).toBeTruthy();
    expect(screen.getByText("Modification")).toBeTruthy();
    expect(screen.getByText("Retrait")).toBeTruthy();
    expect(screen.getByText("2 250,00 €")).toBeTruthy();
    expect(screen.getByText("Phases : 2 inchangés")).toBeTruthy();

    // Mis à jour dans HubSpot : une ligne par propriété, chacune marquée.
    expect(screen.getByText("Montant total sans frais")).toBeTruthy();
    expect(screen.getByText(/vide →/)).toBeTruthy();
    expect(screen.getByText("Durée de la garantie (en mois)")).toBeTruthy();
    expect(screen.getByText("3 mois")).toBeTruthy();
    const hubspot = screen
      .getByRole("heading", { name: "Mis à jour dans HubSpot" })
      .closest<HTMLElement>("[data-slot='card']");
    expect(within(hubspot!).getAllByRole("listitem")).toHaveLength(
      CHANGEMENTS.proprietes_hubspot.length,
    );

    // L'avertissement sur le montant n'empêche rien.
    expect(screen.getByText(/Le document imprime 9 000 €/)).toBeTruthy();
    expect(
      inactif(screen.getByRole("button", { name: "Confirmer et appliquer au JSON d'étude" })),
    ).toBe(false);
  });

  it("ne met côte à côte que deux valeurs comparables, et dit quoi faire de chaque écart", async () => {
    const consigneIntervenant =
      "Associez chaque intervenant à la transaction dans HubSpot avec le libellé « Intervenant.e », puis revérifiez.";
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "en_attente",
          etat_libelle: "En attente de correction",
          ecarts: [
            {
              ecart: "aucun_intervenant",
              ecart_libelle: "Aucun intervenant sur la transaction",
              comparaison: [],
              consigne: consigneIntervenant,
            },
            {
              ecart: "total_jeh",
              ecart_libelle: "Nombre total de JEH",
              comparaison: [{ libelle: "Nombre total de JEH", etic_docs: "12", hubspot: "10" }],
              consigne: "Le phasage compte 2 JEH de plus que la transaction : corrigez « Nombre de JEH ».",
            },
          ],
          issues: ["reverifier", "completer"],
        }),
      }),
    ]);
    rendre();

    await screen.findByText("À régler avant d'appliquer l'analyse");
    expect(screen.getByText("Aucun intervenant sur la transaction")).toBeTruthy();
    expect(screen.getByText(consigneIntervenant)).toBeTruthy();
    // Un seul tableau : celui du total, le seul écart qui compare deux valeurs.
    expect(screen.getAllByRole("table")).toHaveLength(1);
    expect(screen.getByText("12")).toBeTruthy();
    expect(screen.getByText("10")).toBeTruthy();
    expect(screen.getByText(/2 JEH de plus que la transaction/)).toBeTruthy();
  });

  it("distingue un contrôle sans écart d'un contrôle qui n'a pas pu avoir lieu", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "en_attente",
          etat_libelle: "En attente de correction",
          ecarts: [],
          erreur: {
            code: "hubspot_indisponible",
            message: "HubSpot n'a pas répondu : la cohérence n'a pas pu être contrôlée.",
          },
        }),
      }),
    ]);
    rendre();

    await screen.findByText(/HubSpot n'a pas répondu/);
    expect(screen.getByText(/n'a pas pu avoir lieu/)).toBeTruthy();
    expect(screen.queryByText("À régler avant d'appliquer l'analyse")).toBeNull();
  });

  it("propose les issues de l'attente, et chacune agit distinctement", async () => {
    const enAttente = etat({
      analyse: analyse({
        etat: "en_attente",
        etat_libelle: "En attente de correction",
        ecarts: [
          {
            ecart: "total_jeh",
            ecart_libelle: "Nombre total de JEH",
            comparaison: [{ libelle: "Nombre total de JEH", etic_docs: "12", hubspot: "10" }],
            consigne: "Corrigez « Nombre de JEH » dans HubSpot puis revérifiez.",
          },
        ],
        issues: ["reverifier", "completer"],
      }),
    });
    const { actions } = simulerPhasage([enAttente]);
    rendre();

    await screen.findByText("Sortir de l'attente");
    // Un seul intervenant (ou aucun) : pas de répartition à saisir.
    expect(screen.queryByText("Répartir les JEH")).toBeNull();

    // 1 — revérifier : aucun appel au fournisseur d'IA.
    fireEvent.click(screen.getByRole("button", { name: "Revérifier la cohérence" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/reverifier");

    // 2 — compléter le contexte : il part tel quel, borné à 4000 caractères.
    const zone = screen.getByLabelText("Contexte de l'étude");
    expect(zone.getAttribute("maxlength")).toBe("4000");
    const relance = screen.getByRole("button", { name: "Relancer l'analyse" });
    expect(inactif(relance)).toBe(true);
    fireEvent.change(zone, { target: { value: "La phase 2 court du 3 au 28 mars." } });
    fireEvent.click(screen.getByRole("button", { name: "Relancer l'analyse" }));
    await waitFor(() => expect(actions).toHaveLength(2));
    expect(actions[1]?.url).toContain("/phasage/42/completer");
    expect(actions[1]?.corps).toEqual({ contexte: "La phase 2 court du 3 au 28 mars." });

    // 3 — reprendre de zéro : un nouveau PDF, et l'analyse ouverte est abandonnée, après
    // confirmation.
    await choisirDocument(pdf("phasage-corrige.pdf"));
    fireEvent.click(screen.getByRole("button", { name: "Abandonner et repartir de ce document" }));
    fireEvent.click(await screen.findByRole("button", { name: "Abandonner et repartir" }));
    await waitFor(() => expect(actions).toHaveLength(3));
    const corps = actions[2]?.corps as FormData;
    expect(corps.get("reprise")).toBe("true");
    expect((corps.get("fichier") as File).name).toBe("phasage-corrige.pdf");
  });

  it("montre l'aperçu d'une analyse prête et ce que la confirmation remplacera", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          nb_appels_ia: 1,
          modele: "claude-test",
          apercu: APERCU,
        }),
      }),
    ]);
    rendre();

    await screen.findByText("Cadrage et maquettes");
    // Les intervenants sont nommés depuis HubSpot ; les semaines de la phase se lisent.
    expect((await screen.findAllByText(/Camille Martin \(HubSpot\)/)).length).toBeGreaterThan(0);
    expect(screen.getByText("S1–S2")).toBeTruthy();
    // Pas de répartition à saisir : un seul intervenant fait tous les JEH.
    expect(screen.queryByRole("button", { name: "Modifier la répartition des JEH" })).toBeNull();
    expect(screen.getByText("Refonte du site vitrine")).toBeTruthy();
    expect(screen.getByText("Maquettes Figma")).toBeTruthy();
    expect(screen.getByText("Chartes graphiques")).toBeTruthy();
    expect(screen.getAllByText("4").length).toBeGreaterThan(0);
    expect(screen.getByText(/remplace intégralement/)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Confirmer et appliquer au JSON d'étude" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/appliquer");
  });

  it("dit le prix du JEH par défaut appliqué aux phases que le phasage ne chiffre pas", async () => {
    const message =
      "Prix du JEH par défaut (450,00 €) appliqué à la phase 1, dont le phasage ne donne pas le prix.";
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: APERCU,
          prix_jeh_defaut: { prix_jeh: 450, phases: [1], message },
        }),
      }),
    ]);
    rendre();

    expect(await screen.findByText(message)).toBeTruthy();
  });

  it("rend lisible un refus d'application et relit l'état derrière", async () => {
    const { actions, lectures } = simulerPhasage(
      [
        etat({
          analyse: analyse({ etat: "prete", etat_libelle: "Prête à appliquer", apercu: APERCU }),
        }),
        etat({
          analyse: analyse({ etat: "en_attente", etat_libelle: "En attente de correction" }),
        }),
      ],
      {
        url: "/phasage/42/appliquer",
        reponse: reponseErreur("conflict", 409, { raison: "analyse_non_prete" }),
      },
    );
    rendre();

    await screen.findByText("Cadrage et maquettes");
    fireEvent.click(screen.getByRole("button", { name: "Confirmer et appliquer au JSON d'étude" }));

    await waitFor(() => expect(actions).toHaveLength(1));
    // Un refus relit l'état : le serveur a remis l'analyse en attente.
    await waitFor(() => expect(lectures.length).toBeGreaterThan(1));
    await screen.findByText("Sortir de l'attente");
  });

  it("ouvre le PDF déposé depuis l'analyse", async () => {
    simulerPhasage([etat({ analyse: analyse({ etat: "abandonnee", etat_libelle: "Abandonnée" }) })]);
    rendre();

    const lien = await screen.findByRole("link", { name: /phasage-technique\.pdf/ });
    expect(lien.getAttribute("href")).toBe("https://drive.google.com/open?id=drive-phasage");
  });

  it("dit combien de temps a pris l'analyse (NFR-10)", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({ etat: "incomplete", etat_libelle: "Incomplète", duree_analyse_s: 83.4 }),
      }),
    ]);
    rendre();

    expect(await screen.findByText(/analysé en 1 min 23 s/)).toBeTruthy();
  });

  it("n'affiche pas de durée pour une analyse en cours", async () => {
    simulerPhasage([etat({ analyse: analyse() })]);
    rendre();

    await screen.findByRole("link", { name: /phasage-technique\.pdf/ });
    expect(screen.queryByText(/analysé en/)).toBeNull();
  });

  it("propose une nouvelle analyse quand la précédente est appliquée", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "appliquee",
          etat_libelle: "Appliquée",
          applique_le: "2026-09-21T10:00:00Z",
        }),
      }),
    ]);
    rendre();

    await screen.findByText(/Analyse appliquée le/);
    expect(screen.getByRole("button", { name: "Déposer le document" })).toBeTruthy();
    // Une analyse fermée ne s'abandonne plus.
    expect(screen.queryByRole("button", { name: "Abandonner l'analyse" })).toBeNull();
  });

  it("n'annonce pas une correction HubSpot quand ce qui manque vient du document", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          manques: [MANQUE_JEH_PHASE_2],
        }),
      }),
    ]);
    rendre();

    // Les trois issues restent proposées, mais la première dit ce qu'elle peut
    // vraiment : un recontrôle ne lève pas un manque du document.
    await screen.findByText("Revérifier le résultat conservé");
    expect(screen.queryByText("Corriger HubSpot, puis revérifier")).toBeNull();
    expect(screen.getByText(/complétez le contexte/)).toBeTruthy();
    expect(screen.getByRole("button", { name: "Relancer l'analyse" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Abandonner et repartir de ce document" })).toBeTruthy();
  });

  it("prévient qu'une analyse encore en cours abandonnée ne sera pas retenue", async () => {
    simulerPhasage([etat({ analyse: analyse({ etat: "en_cours" }) })]);
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Abandonner l'analyse" }));
    expect(screen.getByText(/son résultat ne sera pas retenu/)).toBeTruthy();
  });

  it("n'envoie la répartition des JEH que si chaque phase tombe juste", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "en_attente",
          etat_libelle: "En attente de correction",
          ecarts: [ECART_REPARTITION],
          issues: ["repartir"],
          repartition: REPARTITION,
        }),
      }),
    ]);
    rendre();

    await screen.findByText("Répartir les JEH");
    // Seule la répartition reste à faire : rien à corriger dans HubSpot.
    expect(screen.getByText(/reste à répartir les JEH/)).toBeTruthy();
    const envoi = screen.getByRole("button", { name: "Enregistrer la répartition" });
    // Phase 2 encore vide : 0 / 6.
    expect(envoi.hasAttribute("disabled")).toBe(true);

    // Les intervenants sont nommés depuis HubSpot, ou par leur identifiant à défaut.
    const camille = await screen.findByLabelText("Camille Martin (HubSpot) · Phase 2");
    const autre = screen.getByLabelText("Contact HubSpot 102 · Phase 2");
    // Pré-remplissage de la phase 1.
    expect((screen.getByLabelText("Camille Martin (HubSpot) · Phase 1") as HTMLInputElement).value).toBe("2");

    fireEvent.change(camille, { target: { value: "4" } });
    fireEvent.change(autre, { target: { value: "1" } });
    expect(screen.getByText("5 / 6")).toBeTruthy();
    expect(envoi.hasAttribute("disabled")).toBe(true);

    fireEvent.change(autre, { target: { value: "2" } });
    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.click(envoi);

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/repartir");
    expect(actions[0]?.corps).toEqual({
      phases: [
        [
          { hubspot_contact_id: "101", nb_jeh: 2 },
          { hubspot_contact_id: "102", nb_jeh: 2 },
        ],
        [
          { hubspot_contact_id: "101", nb_jeh: 4 },
          { hubspot_contact_id: "102", nb_jeh: 2 },
        ],
      ],
    });
  });

  it("affiche le refus du serveur sur une répartition", async () => {
    const message = "Phase 2 : 5 JEH répartis sur 6.";
    const { actions } = simulerPhasage(
      [
        etat({
          analyse: analyse({
            etat: "en_attente",
            etat_libelle: "En attente de correction",
            ecarts: [ECART_REPARTITION],
            issues: ["repartir"],
            repartition: {
              ...REPARTITION,
              phases: [
                REPARTITION.phases[0],
                {
                  ...REPARTITION.phases[1],
                  intervenants: [
                    { hubspot_contact_id: "101", nb_jeh: 6 },
                    { hubspot_contact_id: "102", nb_jeh: 0 },
                  ],
                },
              ],
            },
          }),
        }),
      ],
      {
        url: "/phasage/42/repartir",
        reponse: reponseJson(
          {
            error: {
              code: "validation_error",
              message,
              details: { errors: [{ loc: ["body", "phases"], type: "value_error", msg: message }] },
            },
          },
          422,
        ),
      },
    );
    rendre();

    const envoi = await screen.findByRole("button", { name: "Enregistrer la répartition" });
    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.click(envoi);

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(await screen.findByText(message)).toBeTruthy();
  });

  it("corrige l'aperçu d'une analyse prête, répartition des JEH comprise (PHA-06, GEN-17)", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: APERCU,
          repartition: {
            ...REPARTITION,
            phases: [REPARTITION.phases[0]],
          },
        }),
      }),
    ]);
    rendre();

    await screen.findByText("Cadrage et maquettes");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Corriger les phases, les livrables et les éléments client",
      }),
    );

    fireEvent.change(screen.getAllByLabelText("Titre")[0]!, { target: { value: "Cadrage" } });
    const camille = await screen.findByLabelText("Camille Martin (HubSpot)");
    fireEvent.change(camille, { target: { value: "3" } });
    // 3 JEH répartis sur 4 : l'analyse refuse une phase qui ne tombe pas juste (PHA-05).
    const envoi = screen.getByRole("button", { name: "Enregistrer la correction" });
    expect(screen.getByText("Reste 1 JEH à répartir.")).toBeTruthy();
    expect(envoi.hasAttribute("disabled")).toBe(true);
    fireEvent.change(screen.getByLabelText("Contact HubSpot 102"), { target: { value: "1" } });

    fireEvent.change(screen.getAllByLabelText("Nom")[0]!, { target: { value: "Maquettes" } });
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un livrable" }));
    fireEvent.change(screen.getAllByLabelText("Nom")[1]!, { target: { value: "Guide" } });
    // GEN-16 : un élément client ajouté, rattaché à la phase 1 par sa case.
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un élément" }));
    const noms = screen.getAllByLabelText("Nom");
    fireEvent.change(noms[noms.length - 1]!, { target: { value: "Accès" } });
    // Celui de l'aperçu n'a pas de phase non plus : les deux le disent.
    expect(screen.getAllByText("Rattachez-le à au moins une phase.")).toHaveLength(2);
    const cases = screen.getAllByRole("checkbox", { name: "1. Cadrage" });
    fireEvent.click(cases[cases.length - 1]!);
    expect(screen.getAllByText("Rattachez-le à au moins une phase.")).toHaveLength(1);

    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.click(envoi);
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/corriger");
    const corps = actions[0]?.corps as {
      phases: { titre: string; intervenants: unknown[] }[];
      livrables: { id: string | null; nom: string; phase: number | null }[];
      elements_client: { nom: string; phases: number[] }[];
    };
    expect(corps.phases[0]?.titre).toBe("Cadrage");
    expect(corps.phases[0]?.intervenants).toEqual([
      { hubspot_contact_id: "101", nb_jeh: 3 },
      { hubspot_contact_id: "102", nb_jeh: 1 },
    ]);
    // L'identifiant du livrable repart tel quel, jamais affiché ; l'ajouté n'en a pas.
    expect(corps.livrables).toMatchObject([
      { id: "0a1b2c3d", nom: "Maquettes", phase: 1 },
      { id: null, nom: "Guide", phase: null },
    ]);
    expect(screen.queryByText("0a1b2c3d")).toBeNull();
    expect(corps.elements_client[corps.elements_client.length - 1]).toEqual(
      expect.objectContaining({ nom: "Accès", phases: [1] }),
    );
  });

  it("envoie l'intervenant à 0 JEH : la correction cite chaque intervenant", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: APERCU,
          repartition: { ...REPARTITION, phases: [REPARTITION.phases[0]] },
        }),
      }),
    ]);
    rendre();

    await screen.findByText("Cadrage et maquettes");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Corriger les phases, les livrables et les éléments client",
      }),
    );
    // Tout à Camille : l'autre intervenant reste cité, à 0 JEH (décision du 2026-10-21).
    fireEvent.change(await screen.findByLabelText("Camille Martin (HubSpot)"), {
      target: { value: "4" },
    });
    fireEvent.change(screen.getByLabelText("Contact HubSpot 102"), { target: { value: "0" } });
    const noms = screen.getAllByLabelText("Nom");
    fireEvent.change(noms[0]!, { target: { value: "Maquettes" } });
    const cases = screen.getAllByRole("checkbox", { name: /^1\. / });
    fireEvent.click(cases[cases.length - 1]!);

    const envoi = screen.getByRole("button", { name: "Enregistrer la correction" });
    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.click(envoi);
    await waitFor(() => expect(actions).toHaveLength(1));
    const corps = actions[0]?.corps as { phases: { intervenants: unknown[] }[] };
    expect(corps.phases[0]?.intervenants).toEqual([
      { hubspot_contact_id: "101", nb_jeh: 4 },
      { hubspot_contact_id: "102", nb_jeh: 0 },
    ]);
  });

  it("ajoute et retire des phases dans l'aperçu, rattachements suivis (2026-10-27)", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({ etat: "prete", etat_libelle: "Prête à appliquer", apercu: APERCU }),
      }),
    ]);
    rendre();

    await screen.findByText("Cadrage et maquettes");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Corriger les phases, les livrables et les éléments client",
      }),
    );
    // La seule phase ne se retire pas : un phasage sans phase n'en est pas un.
    expect(screen.queryByRole("button", { name: "Retirer la phase 1" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Ajouter une phase" }));
    expect(screen.getByText("ajoutée")).toBeTruthy();
    const titres = screen.getAllByLabelText("Titre");
    fireEvent.change(titres[1]!, { target: { value: "Recette" } });
    fireEvent.change(screen.getAllByLabelText("JEH")[1]!, { target: { value: "2" } });
    // Une phase ajoutée n'a pas de dates du document : ses semaines sont requises.
    const envoi = screen.getByRole("button", { name: "Enregistrer la correction" });
    expect(screen.getByText("Donnez la semaine de début et la semaine de fin.")).toBeTruthy();
    fireEvent.change(screen.getAllByLabelText("Semaine de début")[1]!, { target: { value: "3" } });
    fireEvent.change(screen.getAllByLabelText("Semaine de fin")[1]!, { target: { value: "4" } });
    // Le livrable passe à la phase 2, l'élément client est rattaché aux deux.
    await choisir(screen.getAllByLabelText("Phase")[0]!, "2. Recette");
    for (const nom of ["1. Cadrage et maquettes", "2. Recette"]) {
      fireEvent.click(screen.getByRole("checkbox", { name: nom }));
    }

    // Retirer la phase 1 : la phase ajoutée devient la 1, et les rattachements la suivent.
    fireEvent.click(screen.getByRole("button", { name: "Retirer la phase 1" }));
    expect(screen.getAllByLabelText("Titre")).toHaveLength(1);
    expect(coche(screen.getByRole("checkbox", { name: "1. Recette" }))).toBe(true);

    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.click(envoi);
    await waitFor(() => expect(actions).toHaveLength(1));
    const corps = actions[0]?.corps as {
      phases: { origine: number | null; titre: string }[];
      livrables: { phase: number | null }[];
      elements_client: { phases: number[] }[];
    };
    expect(corps.phases).toMatchObject([{ origine: null, titre: "Recette" }]);
    expect(corps.livrables[0]?.phase).toBe(1);
    expect(corps.elements_client[0]?.phases).toEqual([1]);
  });

  it("précise une analyse prête à Claude en langage naturel", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({ etat: "prete", etat_libelle: "Prête à appliquer", apercu: APERCU }),
      }),
    ]);
    rendre();

    // Compléter le contexte : le même geste que dans l'attente, replié sous le résultat.
    fireEvent.click(await screen.findByRole("button", { name: "Compléter le contexte" }));
    const confirmer = () =>
      screen.getByRole("button", { name: "Confirmer et appliquer au JSON d'étude" });
    const zone = await screen.findByLabelText("Contexte de l'étude");
    fireEvent.change(zone, { target: { value: "Scinde la phase 1 en deux." } });
    // Un contexte écrit et pas envoyé serait perdu par la confirmation.
    expect(inactif(confirmer())).toBe(true);

    // Une correction ouverte retient la relance : le nouveau résultat la perdrait.
    fireEvent.click(
      screen.getByRole("button", {
        name: "Corriger les phases, les livrables et les éléments client",
      }),
    );
    const relance = screen.getByRole("button", { name: "Relancer l'analyse" });
    expect(inactif(relance)).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(inactif(relance)).toBe(false);

    fireEvent.click(relance);
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/completer");
    expect(actions[0]?.corps).toEqual({ contexte: "Scinde la phase 1 en deux." });
  });

  it("pré-remplit le contexte de l'étude, sans le tenir pour une saisie en cours", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: APERCU,
          contexte: "La phase 2 est offerte.",
        }),
      }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Compléter le contexte" }));
    const zone = await screen.findByLabelText<HTMLTextAreaElement>("Contexte de l'étude");
    expect(zone.value).toBe("La phase 2 est offerte.");
    // Inchangé, il ne retient pas la confirmation : rien ne serait perdu.
    const confirmer = screen.getByRole("button", {
      name: "Confirmer et appliquer au JSON d'étude",
    });
    expect(inactif(confirmer)).toBe(false);
    // Le contexte se relit aussi dans le suivi, replié.
    fireEvent.click(screen.getByRole("button", { name: "Suivi de l'analyse" }));
    expect(await screen.findByText("La phase 2 est offerte.", { selector: "p" })).toBeTruthy();

    fireEvent.change(zone, { target: { value: "La phase 2 est offerte. Jeanne fait 5 JEH." } });
    fireEvent.click(screen.getByRole("button", { name: "Relancer l'analyse" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.corps).toEqual({ contexte: "La phase 2 est offerte. Jeanne fait 5 JEH." });
  });

  it("ne confirme pas sous une correction ouverte : elle serait perdue", async () => {
    simulerPhasage([
      etat({
        analyse: analyse({ etat: "prete", etat_libelle: "Prête à appliquer", apercu: APERCU }),
      }),
    ]);
    rendre();

    await screen.findByText("Cadrage et maquettes");
    const confirmer = () =>
      screen.getByRole("button", { name: "Confirmer et appliquer au JSON d'étude" });
    expect(inactif(confirmer())).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Compléter le contexte" }));
    fireEvent.click(
      screen.getByRole("button", {
        name: "Corriger les phases, les livrables et les éléments client",
      }),
    );
    expect(inactif(confirmer())).toBe(true);
    // Sur la confirmation et sur la relance avec un contexte : toutes deux la perdraient.
    expect(screen.getAllByText("Enregistrez d'abord vos modifications.")).toHaveLength(2);

    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(inactif(confirmer())).toBe(false);
  });

  it("abandonne une analyse ouverte après confirmation", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({ etat: "incomplete", etat_libelle: "Informations manquantes" }),
      }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Abandonner l'analyse" }));
    expect(actions).toHaveLength(0);

    fireEvent.click(await screen.findByRole("button", { name: "Abandonner" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/abandonner");
  });

  it("confirme en deux temps « Abandonner et repartir de ce document » avant d'abandonner", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "incomplete",
          etat_libelle: "Informations manquantes",
          issues: ["reverifier", "completer"],
        }),
      }),
    ]);
    rendre();

    await screen.findByText("Sortir de l'attente");
    await choisirDocument(pdf("phasage-corrige.pdf"));
    fireEvent.click(screen.getByRole("button", { name: "Abandonner et repartir de ce document" }));
    // Premier temps, une fois le PDF contrôlé : la question, aucun appel.
    expect(
      await screen.findByText(/L'analyse ouverte est abandonnée et une nouvelle part sur ce document/),
    ).toBeTruthy();
    expect(actions).toHaveLength(0);

    // « Annuler » ferme la question, toujours sans appel.
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(actions).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Abandonner et repartir de ce document" }));

    fireEvent.click(await screen.findByRole("button", { name: "Abandonner et repartir" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    const corps = actions[0]?.corps as FormData;
    expect(corps.get("reprise")).toBe("true");
    expect((corps.get("fichier") as File).name).toBe("phasage-corrige.pdf");
  });

  it("corrige le prix du JEH de chaque phase, au centime, sur l'aperçu d'une analyse", async () => {
    const { actions } = simulerPhasage([
      etat({
        analyse: analyse({
          etat: "prete",
          etat_libelle: "Prête à appliquer",
          apercu: {
            ...APERCU,
            json_etude: {
              ...APERCU.json_etude,
              phases: [
                ...APERCU.json_etude.phases,
                { ...APERCU.json_etude.phases[0]!, numero: 2, titre: "Recette", prix_jeh: 450 },
              ],
            },
          },
          // La phase 2 a reçu le prix par défaut : son champ part vide.
          prix_jeh_defaut: { prix_jeh: 450, phases: [2], message: "Prix par défaut appliqué." },
        }),
      }),
    ]);
    rendre();

    await screen.findByText("Cadrage et maquettes");
    fireEvent.click(
      screen.getByRole("button", {
        name: "Corriger les phases, les livrables et les éléments client",
      }),
    );
    const prix = screen.getAllByLabelText("Prix du JEH (€)") as HTMLInputElement[];
    expect(prix.map((champ) => champ.value)).toEqual(["450", ""]);
    expect(prix[1]?.placeholder).toContain("Par défaut");

    const envoi = screen.getByRole("button", { name: "Enregistrer la correction" });
    // 0 = offert (GEN-16) : admis, avec le conseil de marquer la phase offerte.
    fireEvent.change(prix[0]!, { target: { value: "0" } });
    expect(screen.getByText("Phase à 0 € : si elle est gratuite, passez-la en « Offerte ».")).toBeTruthy();
    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.change(prix[0]!, { target: { value: "5000.01" } });
    expect(screen.getByText(/de 0 à 5000 €/)).toBeTruthy();
    expect(envoi.hasAttribute("disabled")).toBe(true);
    // Une saisie illisible n'est pas prise pour un champ vide (le prix par défaut).
    fireEvent.change(prix[0]!, { target: { value: "450 €x" } });
    expect(envoi.hasAttribute("disabled")).toBe(true);

    // La virgule décimale est lue.
    fireEvent.change(prix[0]!, { target: { value: "412,5" } });
    expect(envoi.hasAttribute("disabled")).toBe(false);
    fireEvent.click(envoi);
    await waitFor(() => expect(actions).toHaveLength(1));
    const corps = actions[0]?.corps as { phases: { prix_jeh?: number | null }[] };
    // Seul le prix modifié part ; omis, celui de la phase 2 reste le prix en place.
    expect(corps.phases[0]?.prix_jeh).toBe(412.5);
    expect(corps.phases[1]).not.toHaveProperty("prix_jeh");
  });
});

/* -- Convention cadre (§5.6) ----------------------------------------------- */

/** La convention cadre signée d'une étude CC, seul document qu'elle analyse. */
const DOCUMENT_CC = {
  id: 51,
  nature: "CC",
  nature_libelle: "Convention cadre",
  nom_fichier: "CC - Accompagnement numérique",
  lien_drive: "https://docs.google.com/document/d/cc-51",
  statut: "signe",
  statut_libelle: "Signé",
  created_at: "2026-04-13T09:00:00Z",
} satisfies DocumentAnalysable;

/** L'aperçu d'une CC : sa synthèse et son type de client, ses deux dates pour HubSpot. */
const APERCU_CC = {
  avertissement_phases_gratuites: null,
  changements: {
    differences: [
      {
        bloc: "synthese",
        libelle: "Synthèse",
        ajoutes: [],
        modifies: [
          {
            libelle: "Synthèse",
            champs: [
              {
                champ: "description",
                libelle: "Description",
                avant: null,
                apres: "Accompagner la transformation numérique",
              },
            ],
          },
        ],
        retires: [],
        inchanges: 0,
      },
      { bloc: "type_client", libelle: "Type de client", ajoutes: [], modifies: [], retires: [], inchanges: 1 },
    ],
    proprietes_hubspot: [
      {
        propriete: "date_signature",
        libelle: "Date de signature",
        actuelle: "07/04/2026",
        nouvelle: "13/04/2026",
      },
      { propriete: "date_de_fin", libelle: "Date de fin", actuelle: null, nouvelle: "13/04/2028" },
    ],
    avertissement_montant: null,
  },
  json_etude: {
    ...APERCU.json_etude,
    synthese: {
      description: "Accompagner la transformation numérique",
      objectifs: "Auditer les outils\nPrototyper une application",
      limites: null,
    },
    type_client: "entreprise",
    phases: [],
    livrables: [],
    elements_client: [],
  },
} satisfies ApercuPhasage;

/** Une analyse de CC prête : aucun manque ne la retient, les objectifs absents compris. */
function analyseCc(modifications: Partial<AnalysePhasage> = {}): AnalysePhasage {
  return analyse({
    source: "CC",
    source_libelle: "Convention cadre",
    document_id: DOCUMENT_CC.id,
    fichier: DOCUMENT_CC.nom_fichier,
    etat: "prete",
    etat_libelle: "Prête à appliquer",
    apercu: APERCU_CC,
    ...modifications,
  });
}

function etatCc(modifications: Partial<EtatPhasage> = {}): EtatPhasage {
  return etat({
    phasage_attendu: false,
    natures: ["CC"],
    documents_analysables: [DOCUMENT_CC],
    ...modifications,
  });
}

describe("analyse d'une convention cadre", () => {
  it("ne propose au dépôt que la convention cadre, et la CC de l'étude à analyser", async () => {
    const { actions } = simulerPhasage([etatCc()]);
    rendre();

    await screen.findByText(/Aucune analyse n'a encore eu lieu/);
    expect(screen.queryByText(/phasage technique/i)).toBeNull();
    expect(await optionsDe(screen.getByLabelText("Nature du document"))).toEqual([
      "Convention cadre",
    ]);
    expect(screen.getByText(DOCUMENT_CC.nom_fichier)).toBeTruthy();

    await choisirDocument(pdf("cc.pdf"), "CC");
    fireEvent.click(screen.getByRole("button", { name: "Déposer le document" }));
    await waitFor(() => expect(actions).toHaveLength(1));
    const depot = actions[0]?.corps as FormData;
    expect(depot.get("nature")).toBe("CC");

    fireEvent.click(screen.getByRole("button", { name: `Analyser ${DOCUMENT_CC.nom_fichier}` }));
    await waitFor(() => expect(actions).toHaveLength(2));
    expect(actions[1]?.url).toContain("/phasage/42/document");
    expect(actions[1]?.corps).toMatchObject({ document_id: DOCUMENT_CC.id, reprise: false });
  });

  it("montre la synthèse et le type de client, sans phase ni montant, et les dates marquées", async () => {
    simulerPhasage([etatCc({ analyse: analyseCc(), depot_possible: false })]);
    rendre();

    expect(
      await screen.findByRole("heading", { name: "Analyse de la convention cadre" }),
    ).toBeTruthy();
    const objectifs = screen.getAllByRole("listitem").map((ligne) => ligne.textContent);
    expect(objectifs).toContain("Auditer les outils");
    expect(objectifs).toContain("Prototyper une application");
    expect(screen.getByText("Entreprise")).toBeTruthy();
    expect(screen.queryByText(/concorde avec la transaction/)).toBeNull();

    // Ni phases, ni livrables, ni totaux, ni montants.
    const titres = screen.getAllByRole("heading").map((titre) => titre.textContent);
    expect(titres).not.toContain("Phases");
    expect(titres).not.toContain("Totaux");
    expect(screen.queryByText(/Prix total/)).toBeNull();
    expect(screen.queryByText(/Montant/)).toBeNull();

    // Ce qui change, et les deux dates écrites dans HubSpot, une ligne chacune.
    expect(screen.getByText("Ce qui change")).toBeTruthy();
    expect(screen.getByText("Date de signature")).toBeTruthy();
    expect(screen.getByText("Date de fin")).toBeTruthy();
    const hubspot = screen
      .getByRole("heading", { name: "Mis à jour dans HubSpot" })
      .closest<HTMLElement>("[data-slot='card']");
    expect(within(hubspot!).getAllByRole("listitem")).toHaveLength(2);
    expect(screen.getByText(/la synthèse et le type de client par ce qui/)).toBeTruthy();
  });

  it("affiche les manques facultatifs d'une CC sans retenir l'application", async () => {
    const { actions } = simulerPhasage([
      etatCc({
        analyse: analyseCc({
          manques: [MANQUE_OBJECTIFS],
          apercu: {
            ...APERCU_CC,
            json_etude: {
              ...APERCU_CC.json_etude,
              synthese: { ...APERCU_CC.json_etude.synthese, objectifs: null },
            },
          },
        }),
        depot_possible: false,
      }),
    ]);
    rendre();

    await screen.findByText("À compléter");
    fireEvent.click(screen.getByRole("button", { name: /Facultatifs/ }));
    expect(await screen.findByText("Synthèse — objectifs")).toBeTruthy();
    const appliquer = screen.getByRole<HTMLButtonElement>("button", {
      name: "Confirmer et appliquer au JSON d'étude",
    });
    expect(inactif(appliquer)).toBe(false);
    fireEvent.click(appliquer);
    await waitFor(() => expect(actions.map((action) => action.url)).toEqual([
      expect.stringContaining("/phasage/42/appliquer"),
    ]));
  });

  it("corrige la description, les objectifs et le type de client, envoyés entiers", async () => {
    const { actions } = simulerPhasage([etatCc({ analyse: analyseCc(), depot_possible: false })]);
    rendre();

    fireEvent.click(
      await screen.findByRole("button", { name: "Corriger la synthèse et le type de client" }),
    );
    const description = screen.getByLabelText<HTMLTextAreaElement>("Description");
    expect(description.value).toBe("Accompagner la transformation numérique");
    // La borne du serveur : au-delà, la correction serait refusée.
    expect(description.maxLength).toBe(20_000);
    expect(screen.getByLabelText<HTMLInputElement>("Objectif 1").value).toBe("Auditer les outils");
    expect(screen.getByLabelText<HTMLInputElement>("Objectif 2").value).toBe(
      "Prototyper une application",
    );
    expect(coche(screen.getByRole("radio", { name: "Entreprise" }))).toBe(true);
    // Une correction ouverte retient la confirmation.
    expect(
      inactif(screen.getByRole("button", { name: "Confirmer et appliquer au JSON d'étude" })),
    ).toBe(true);

    // Retirer le premier objectif, en ajouter un : un objectif vide n'est pas envoyé.
    fireEvent.click(screen.getByRole("button", { name: "Retirer l'objectif 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Ajouter un objectif" }));
    const envoi = screen.getByRole<HTMLButtonElement>("button", {
      name: "Enregistrer la correction",
    });
    expect(inactif(envoi)).toBe(true);
    // Un objectif tient sur une ligne : le retour à la ligne collé est retiré.
    fireEvent.change(screen.getByLabelText("Objectif 2"), {
      target: { value: "Former\nles équipes " },
    });
    expect(screen.getByLabelText<HTMLInputElement>("Objectif 2").value).not.toContain("\n");
    fireEvent.change(screen.getByLabelText("Objectif 2"), {
      target: { value: "Former les équipes " },
    });
    // Une description vidée part absente ; le type de client peut ne pas être précisé.
    fireEvent.change(description, { target: { value: "  " } });
    fireEvent.click(screen.getByRole("radio", { name: "Non précisé" }));
    expect(inactif(envoi)).toBe(false);
    fireEvent.click(envoi);

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.url).toContain("/phasage/42/corriger");
    expect(actions[0]?.corps).toEqual({
      convention_cadre: {
        description: null,
        objectifs: ["Prototyper une application", "Former les équipes"],
        type_client: null,
      },
    });
  });

  it("corrige une CC jusqu'à n'avoir aucun objectif, et choisit le particulier", async () => {
    const { actions } = simulerPhasage([etatCc({ analyse: analyseCc(), depot_possible: false })]);
    rendre();

    fireEvent.click(
      await screen.findByRole("button", { name: "Corriger la synthèse et le type de client" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Retirer l'objectif 2" }));
    fireEvent.click(screen.getByRole("button", { name: "Retirer l'objectif 1" }));
    expect(screen.queryByLabelText("Objectif 1")).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "Particulier" }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la correction" }));

    await waitFor(() => expect(actions).toHaveLength(1));
    expect(actions[0]?.corps).toEqual({
      convention_cadre: {
        description: "Accompagner la transformation numérique",
        objectifs: [],
        type_client: "particulier",
      },
    });
  });
});
