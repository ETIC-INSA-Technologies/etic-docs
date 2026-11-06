/**
 * Explorateur de documents — ADM-01, ADM-02, DATA-03.
 *
 * Deux défauts qu'aucun test ne couvrait, et qui ont tous deux existé :
 *   • la pagination réécrivait l'URL sans `offset` : l'explorateur restait bloqué
 *     page 1, visible seulement au-delà de 25 documents ;
 *   • le sélecteur de type se vidait quand le référentiel était indisponible,
 *     laissant croire que le filtre était réinitialisé alors qu'il restait actif.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DocumentsPage } from "./DocumentsPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";
import { libelleStatut } from "../lib/libelles";
import type { ApercuSignature, Document, SignatureDocument } from "../types/api";

function document(id: number, surcharge: Partial<Document> = {}): Document {
  return {
    id,
    etude_id: 7,
    type_document_id: 1,
    drive_file_id: `drive-${id}`,
    nom_fichier: `document-${id}.pdf`,
    statut: "brouillon",
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:00Z",
    lien_drive: `https://drive.google.com/open?id=drive-${id}`,
    type_code: "CE",
    etude_numero: "0421",
    transitions_possibles: ["envoye"],
    // Faux par défaut : « Supprimer » n'apparaît que là où un test le demande (DATA-04).
    supprimable: false,
    // Origine d'un document de l'explorateur : importé par un membre par défaut. Seul un
    // document `genere` s'exporte en PDF (GEN-05).
    origine: "importe",
    // Un auteur nommé par défaut : la colonne « Ajouté par » ne montre de tiret qu'à la demande.
    cree_par: "m-auteur",
    cree_par_nom: "Membre Auteur",
    lien_pdf: null,
    pdf_drive_file_id: null,
    ...surcharge,
    // Les libellés suivent la valeur, comme le serveur les calcule.
    statut_libelle: libelleStatut(surcharge.statut ?? "brouillon"),
    origine_libelle: (surcharge.origine ?? "importe") === "genere" ? "Généré" : "Importé",
  };
}

const TYPES = [
  {
    id: 1,
    code: "CE",
    code_affiche: "CE",
    libelle: "Convention d'étude",
    famille: "contractuel",
    role_destinataire: "signataire",
    famille_libelle: "Contractuel",
    role_destinataire_libelle: "Signataire des documents légaux",
    template_drive_file_id: null,
    generable: false,
    archive: false,
    cible: "etude",
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
  },
];

/** Type qui a l'intervenant pour cible (MET-16) : le seul qui fasse apparaître le champ
 *  intervenant à l'import. La cible servie est ce qui compte, jamais le code. */
const TYPE_RM = {
  ...TYPES[0],
  id: 3,
  code: "RM",
  code_affiche: "RM",
  libelle: "Récapitulatif de mission",
  cible: "intervenant",
  famille: "intervenant",
  famille_libelle: "Intervenant",
  role_destinataire: "intervenant",
  role_destinataire_libelle: "Intervenant.e",
};

/** Référentiel des tests qui touchent à l'intervenant : une CE et un RM, aucun archivé. */
const TYPES_AVEC_RM = [...TYPES, TYPE_RM];

/** Options du filtre et du formulaire : identifiant de contact HubSpot et nom LU dans
 *  HubSpot (MET-18 — jamais stocké par ETIC Docs). */
const INTERVENANTS = {
  items: [
    { hubspot_contact_id: "102", nom: "Adam Durand", nb_etudes: 2 },
    { hubspot_contact_id: "101", nom: "Zoé Martin", nb_etudes: 1 },
  ],
  sources_indisponibles: [],
};

/** 30 documents : au-delà de la page de 25, donc la pagination est réellement offerte. */
function pageDocuments(url: string) {
  const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
  return reponseJson({
    items: [document(offset + 1)],
    total: 30,
    limit: 25,
    offset,
  });
}

describe("explorateur de documents", () => {
  it("nomme le membre qui a ajouté chaque document, un tiret sans nom connu", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        () =>
          reponseJson({
            items: [
              document(1, { cree_par: "m-1", cree_par_nom: "Ada Lovelace" }),
              document(2, { cree_par: "m-2", cree_par_nom: null }),
            ],
            total: 2,
            limit: 25,
            offset: 0,
          }),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const premiere = (await screen.findByText("document-1.pdf")).closest("tr")!;
    expect(within(premiere).getByText("Ada Lovelace")).toBeDefined();
    const seconde = screen.getByText("document-2.pdf").closest("tr")!;
    expect(within(seconde).getByText("—")).toBeDefined();
    expect(screen.getByRole("columnheader", { name: "Ajouté par" })).toBeDefined();
  });

  it("garde l'offset quand on change de page (ADM-01)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(screen.getByRole("button", { name: /suivant/i }));

    // La requête suivante DOIT porter l'offset : sans la garde, `majFiltre` le
    // supprimait et la page 2 relisait la page 1.
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.url.includes("/api/v1/documents") && appel.url.includes("offset=25"),
        ),
      ).toBe(true),
    );
  });

  it("ramène en première page quand un filtre change (ADM-01)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?offset=25");

    await screen.findByText("document-26.pdf");
    fireEvent.change(screen.getByLabelText("Étude"), { target: { value: "0421" } });

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) =>
            appel.url.includes("etude_numero=0421") && !appel.url.includes("offset=25"),
        ),
      ).toBe(true),
    );
  });

  it("retombe en saisie libre quand le référentiel des types est indisponible", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseErreur("external_service_unavailable", 502)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=CE");

    // Le filtre reste actif côté requête : l'interface doit le montrer, pas
    // afficher un sélecteur vide qui laisserait croire à une réinitialisation.
    // Délai large : la politique de cache rejoue **une** fois les 5xx avant de
    // conclure à l'indisponibilité (NFR-06). C'est ce comportement réel qu'on veut
    // traverser, pas une version raccourcie pour le test.
    await waitFor(
      () => {
        const champ = screen.getByLabelText("Type de document") as HTMLInputElement;
        expect(champ.tagName).toBe("INPUT");
        expect(champ.value).toBe("CE");
      },
      { timeout: 5000 },
    );
  });

  it("propose l'import à un manage et envoie un multipart (ADM-02)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudesParNumero],
      [
        "/api/v1/documents",
        (url, init) => (init?.method === "POST" ? reponseJson(document(99), 201) : pageDocuments(url)),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    fireEvent.change(modale.getByLabelText("Étude de rattachement"), {
      target: { value: "0421" },
    });
    await modale.findByText(/Étude 0421/);
    remplirTypeEtFichier(modale);
    fireEvent.click(modale.getByRole("button", { name: "Importer" }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "POST" && appel.url.includes("/api/v1/documents"),
        ),
      ).toBe(true),
    );
  });
});

/** Deux études distinctes : le faux `/etudes` répond selon le `numero` demandé, comme le
 *  serveur — et, SANS `numero`, rend la première étude venue, comme le serveur aussi. */
type EtudeMinimale = { id: number; numero: string; hubspot_deal_id: string };
const ETUDES_PAR_NUMERO: Record<string, EtudeMinimale> = {
  "0421": { id: 7, numero: "0421", hubspot_deal_id: "DEAL-0421" },
  "0422": { id: 8, numero: "0422", hubspot_deal_id: "DEAL-0422" },
};

function etudesParNumero(url: string) {
  // `/etudes/intervenants` est servi par la même racine que la liste des études : le faux
  // serveur les distingue comme le vrai, sinon les options du filtre recevraient des études.
  if (url.includes("/etudes/intervenants")) return reponseJson(INTERVENANTS);
  const numero = new URL(url, "http://test").searchParams.get("numero");
  const trouvee = numero === null ? ETUDES_PAR_NUMERO["0421"] : ETUDES_PAR_NUMERO[numero];
  const items = trouvee
    ? [
        {
          ...trouvee,
          type_contrat: "CE",
          type_contrat_libelle: "Convention d'étude",
          titre: null,
          convention_cadre_id: null,
          created_at: "2026-09-01T10:00:00Z",
          updated_at: "2026-09-01T10:00:00Z",
        },
      ]
    : [];
  return reponseJson({ items, total: items.length, limit: 1, offset: 0 });
}

async function ouvrirImport() {
  fireEvent.click(await screen.findByRole("button", { name: "Importer un document" }));
  // Le libellé « Type de document » existe aussi dans les filtres : on reste
  // à l'intérieur de la boîte de dialogue.
  return within(screen.getByRole("dialog"));
}

/** Tout sauf l'étude : type, statut (ADM-02, décision §15.3) et fichier. */
function remplirTypeEtFichier(modale: ReturnType<typeof within>) {
  fireEvent.change(modale.getByLabelText("Type de document"), { target: { value: "1" } });
  fireEvent.change(modale.getByLabelText("Statut du document"), { target: { value: "signe" } });
  fireEvent.change(modale.getByLabelText("Fichier"), {
    target: { files: [new File(["%PDF-1.7"], "convention.pdf", { type: "application/pdf" })] },
  });
}

function boutonImporter(modale: ReturnType<typeof within>) {
  return modale.getByRole("button", { name: "Importer" }) as HTMLButtonElement;
}

/** Recherches d'étude — pas les options du filtre par intervenant, servies par la même racine. */
function appelsEtudes(simulation: { appels: { url: string }[] }) {
  return simulation.appels.filter(
    (appel) => appel.url.includes("/api/v1/etudes") && !appel.url.includes("/intervenants"),
  );
}

describe("import : l'étude visée est exactement celle saisie", () => {
  it("ne cherche aucune étude et n'autorise pas l'import tant que le numéro est vide", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudesParNumero],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    // Attendre le référentiel : c'est le sélecteur de TYPE qui se remplit après la réponse.
    await waitFor(() =>
      expect(
        within(modale.getByLabelText("Type de document")).getAllByRole("option").length,
      ).toBeGreaterThan(1),
    );
    remplirTypeEtFichier(modale);

    expect(boutonImporter(modale).disabled).toBe(true);
    expect(modale.queryByText(/Étude 0421/)).toBeNull();
    expect(appelsEtudes(simulation)).toEqual([]);
  });

  it("ne cherche aucune étude pour un numéro incomplet et le signale", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudesParNumero],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    remplirTypeEtFichier(modale);
    fireEvent.change(modale.getByLabelText("Étude de rattachement"), { target: { value: "042" } });

    expect(await modale.findByText(/Identifiant incomplet ou invalide/)).toBeDefined();
    const champ = modale.getByLabelText("Étude de rattachement");
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    expect(boutonImporter(modale).disabled).toBe(true);
    expect(appelsEtudes(simulation)).toEqual([]);
  });

  it("suit le numéro saisi : 0421 puis 0422 importe dans 0422, jamais dans 0421", async () => {
    const corps: FormData[] = [];
    let repondre0422: (() => void) | null = null;
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/etudes",
        (url) => {
          if (!url.includes("numero=0422")) return etudesParNumero(url);
          // La réponse pour 0422 se fait attendre : pendant ce temps, rien de 0421 ne doit
          // rester à l'écran ni permettre l'import.
          return new Promise<Response>((resoudre) => {
            repondre0422 = () => resoudre(etudesParNumero(url));
          }) as unknown as Response;
        },
      ],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "POST") {
            corps.push(init.body as FormData);
            return reponseJson(document(99), 201);
          }
          return pageDocuments(url);
        },
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    remplirTypeEtFichier(modale);
    const champ = modale.getByLabelText("Étude de rattachement");
    fireEvent.change(champ, { target: { value: "0421" } });
    await modale.findByText(/Étude 0421 — transaction DEAL-0421/);
    expect(boutonImporter(modale).disabled).toBe(false);

    fireEvent.change(champ, { target: { value: "0422" } });
    expect(await modale.findByText("Recherche de l'étude…")).toBeDefined();
    expect(modale.queryByText(/Étude 0421/)).toBeNull();
    expect(boutonImporter(modale).disabled).toBe(true);

    await waitFor(() => expect(repondre0422).not.toBeNull());
    repondre0422!();
    await modale.findByText(/Étude 0422 — transaction DEAL-0422/);
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("etude_id")).toBe("8");
    expect(appelsEtudes(simulation).every((appel) => appel.url.includes("numero="))).toBe(true);
  });

  it("refuse une étude dont le numéro ne correspond pas exactement à la saisie", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      // Serveur qui ignorerait le filtre : il rend 0421 quel que soit le numéro demandé.
      ["/api/v1/etudes", () => etudesParNumero("/api/v1/etudes?numero=0421")],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    remplirTypeEtFichier(modale);
    fireEvent.change(modale.getByLabelText("Étude de rattachement"), { target: { value: "0422" } });

    expect(await modale.findByText("Aucune étude ne porte ce numéro.")).toBeDefined();
    expect(boutonImporter(modale).disabled).toBe(true);
  });
});

describe("import : le statut est choisi, jamais deviné (ADM-02, décision §15.3)", () => {
  /** Simulation commune : le POST d'import garde le multipart envoyé. */
  function simulerImport(corps: FormData[]) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudesParNumero],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method !== "POST") return pageDocuments(url);
          corps.push(init.body as FormData);
          return reponseJson(document(99), 201);
        },
      ],
    ]);
  }

  it("n'importe pas tant qu'aucun statut n'est choisi, et le dit", async () => {
    const corps: FormData[] = [];
    const simulation = simulerImport(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    // Tout est rempli SAUF le statut : l'import doit rester impossible.
    fireEvent.change(modale.getByLabelText("Type de document"), { target: { value: "1" } });
    fireEvent.change(modale.getByLabelText("Fichier"), {
      target: { files: [new File(["%PDF-1.7"], "convention.pdf", { type: "application/pdf" })] },
    });
    fireEvent.change(modale.getByLabelText("Étude de rattachement"), { target: { value: "0421" } });
    await modale.findByText(/Étude 0421/);

    const champ = modale.getByLabelText("Statut du document") as HTMLSelectElement;
    // Aucune valeur présélectionnée : le choix vaut attestation, il ne se devine pas.
    expect(champ.value).toBe("");
    expect(modale.getByText(/un document ne s'importe pas sans son statut/i)).toBeDefined();
    expect(boutonImporter(modale).disabled).toBe(true);

    fireEvent.click(boutonImporter(modale));
    expect(corps).toEqual([]);
    expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(false);
  });

  it("envoie le statut choisi, sous sa valeur sans accent", async () => {
    const corps: FormData[] = [];
    simulerImport(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    const champ = modale.getByLabelText("Statut du document");
    // Les statuts existants sont proposés avec leurs libellés accentués…
    expect(within(champ).getByRole("option", { name: "Envoyé" })).toBeDefined();
    expect(within(champ).getByRole("option", { name: "Signé" })).toBeDefined();
    fireEvent.change(champ, { target: { value: "envoye" } });
    fireEvent.change(modale.getByLabelText("Type de document"), { target: { value: "1" } });
    fireEvent.change(modale.getByLabelText("Fichier"), {
      target: { files: [new File(["%PDF-1.7"], "convention.pdf", { type: "application/pdf" })] },
    });
    fireEvent.change(modale.getByLabelText("Étude de rattachement"), { target: { value: "0421" } });
    await modale.findByText(/Étude 0421/);
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    // … et transmis sous la valeur que la base connaît.
    expect(corps[0]?.get("statut")).toBe("envoye");
  });
});

const TYPE_ARCHIVE = {
  ...TYPES[0],
  id: 2,
  code: "FA",
  code_affiche: "FA",
  libelle: "Facture",
  famille: "tresorerie",
  famille_libelle: "Trésorerie",
  role_destinataire: "payeur",
  role_destinataire_libelle: "Payeur",
  archive: true,
};

/** Référentiel complet pour le filtre, non archivés seuls pour l'import — comme le serveur. */
function typesSelonRequete(url: string) {
  return reponseJson(
    url.includes("archive=false") ? TYPES : [...TYPES, TYPE_ARCHIVE],
  );
}

describe("filtres de l'explorateur", () => {
  it("signale un identifiant d'étude incomplet et ne prétend pas filtrer", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", () => reponseJson({ items: [], total: 0, limit: 25, offset: 0 })],
    ]);
    rendrePage(<DocumentsPage />, "/documents?etude=042");

    expect(await screen.findByText(/Identifiant incomplet : filtre non appliqué/)).toBeDefined();
    expect(screen.getByLabelText("Étude").getAttribute("aria-invalid")).toBe("true");
    // Rien n'est filtré : l'état vide ne parle pas de filtres.
    expect(await screen.findByText("Aucun document référencé")).toBeDefined();
    expect(screen.queryByText("Aucun document pour ces filtres")).toBeNull();
    expect(simulation.appels.some((appel) => appel.url.includes("etude_numero"))).toBe(false);
    // La saisie reste effaçable d'un clic.
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser" }));
    await waitFor(() =>
      expect((screen.getByLabelText("Étude") as HTMLInputElement).value).toBe(""),
    );
  });

  it("propose au filtre les types archivés, signalés, et garde un filtre sur l'un d'eux", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", typesSelonRequete],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=FA");

    await waitFor(() => {
      const menu = screen.getByLabelText("Type de document") as HTMLSelectElement;
      expect(menu.value).toBe("FA");
      expect(menu.selectedOptions[0]?.textContent).toBe("FA — Facture (archivé)");
    });
    expect(
      simulation.appels.some(
        (appel) => appel.url.includes("/api/v1/documents") && appel.url.includes("type=FA"),
      ),
    ).toBe(true);

    // L'import, lui, ne propose que les types non archivés.
    const modale = await ouvrirImport();
    const choixType = () => within(modale.getByLabelText("Type de document"));
    await waitFor(() => expect(choixType().getAllByRole("option")).toHaveLength(2));
    expect(choixType().queryByRole("option", { name: /Facture/ })).toBeNull();
  });

  it("garde visible un type de l'URL absent du référentiel", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", typesSelonRequete],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=ZZ");

    await waitFor(() =>
      expect((screen.getByLabelText("Type de document") as HTMLSelectElement).value).toBe("ZZ"),
    );
  });

  it("revient à la dernière page quand l'offset dépasse le total", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        (url) => {
          const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
          return offset >= 30
            ? reponseJson({ items: [], total: 30, limit: 25, offset })
            : pageDocuments(url);
        },
      ],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?offset=100");

    expect(await screen.findByText("document-26.pdf")).toBeDefined();
    expect(router.state.location.search).toBe("?offset=25");
    expect(
      simulation.appels.some(
        (appel) => appel.url.includes("/api/v1/documents") && appel.url.includes("offset=25"),
      ),
    ).toBe(true);
  });
});

/** Un document par statut, chacun avec les transitions que le serveur déclare admissibles. */
const PAR_STATUT: Document[] = [
  document(1, { statut: "brouillon", transitions_possibles: ["envoye"] }),
  document(2, { statut: "envoye", transitions_possibles: ["signe"] }),
  document(3, { statut: "signe", transitions_possibles: [] }),
];

interface AppelStatut {
  url: string;
  corps: unknown;
}

/** Faux `/api/v1/documents` : la liste en GET, `reponsePatch` pour un changement de statut. */
function documentsAvecStatut(appels: AppelStatut[], reponsePatch: () => Response) {
  return (url: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      appels.push({ url, corps: JSON.parse(String(init.body)) });
      return reponsePatch();
    }
    return reponseJson({ items: PAR_STATUT, total: PAR_STATUT.length, limit: 25, offset: 0 });
  };
}

function lecturesListe(simulation: { appels: { url: string; methode: string }[] }) {
  return simulation.appels.filter(
    (appel) => appel.methode === "GET" && appel.url.includes("/api/v1/documents"),
  ).length;
}

function ligneDe(nomFichier: string) {
  return within(screen.getByText(nomFichier).closest("tr")!);
}

describe("suppression d'un document non signé (DATA-04)", () => {
  /** Faux `/api/v1/documents` : la liste en GET, `reponseDelete` pour une suppression. */
  function documentsAvecSuppression(reponseDelete: () => Response, appels: string[] = []) {
    return (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        appels.push(url);
        return reponseDelete();
      }
      const items = [document(1, { supprimable: true }), document(3, { statut: "signe" })];
      return reponseJson({ items, total: items.length, limit: 25, offset: 0 });
    };
  }

  it("ne propose « Supprimer » qu'à un document supprimable, et confirme avant", async () => {
    const appels: string[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecSuppression(() => new Response(null, { status: 204 }), appels),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    expect(ligneDe("document-3.pdf").queryByRole("button", { name: "Supprimer" })).toBeNull();
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Supprimer" }));

    const modale = within(screen.getByRole("dialog"));
    expect(modale.getByText(/corbeille du Drive/)).toBeDefined();
    expect(appels).toEqual([]);

    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(appels).toHaveLength(1));
    expect(appels[0]).toContain("/api/v1/documents/1");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
  });

  it("demande une seconde confirmation pour un avenant ou un RM envoyé (§15.38)", async () => {
    const appels: string[] = [];
    let premiere = true;
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecSuppression(() => {
          if (!premiere) return new Response(null, { status: 204 });
          premiere = false;
          return reponseErreur("validation_error", 422, {
            errors: [
              {
                loc: ["query", "confirmation"],
                msg: "« document-1.pdf » a été envoyé : sa référence est chez son destinataire.",
                type: "confirmation_requise",
              },
            ],
          });
        }, appels),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Supprimer" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    const quandMeme = await modale.findByRole("button", { name: "Supprimer quand même" });
    expect(modale.getByText(/sa référence est chez son destinataire/)).toBeDefined();
    expect(modale.queryByRole("alert")).toBeNull();
    fireEvent.click(quandMeme);

    await waitFor(() => expect(appels).toHaveLength(2));
    expect(appels[0]).not.toContain("confirmation");
    expect(appels[1]).toContain("confirmation=true");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("retire « Supprimer quand même » sur un refus ferme après confirmation", async () => {
    let premiere = true;
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecSuppression(() => {
          if (!premiere) return reponseErreur("conflict", 409, { raison: "document_signe" });
          premiere = false;
          return reponseErreur("validation_error", 422, {
            errors: [
              {
                loc: ["query", "confirmation"],
                msg: "« document-1.pdf » a été envoyé.",
                type: "confirmation_requise",
              },
            ],
          });
        }),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Supprimer" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));
    fireEvent.click(await modale.findByRole("button", { name: "Supprimer quand même" }));

    await waitFor(() => expect(modale.getByRole("alert")).toBeDefined());
    expect(modale.queryByRole("button", { name: "Supprimer quand même" })).toBeNull();
  });

  it("garde la boîte ouverte sur un refus du serveur et relit la liste", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecSuppression(() =>
          reponseErreur("conflict", 409, { raison: "signature_en_cours" }),
        ),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Supprimer" }));
    const modale = within(screen.getByRole("dialog"));
    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(modale.getByRole("alert")).toBeDefined());
    expect(screen.getByRole("dialog")).toBeDefined();
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
  });
});

describe("changement de statut d'un document", () => {
  it("ne propose que les transitions admissibles depuis le statut courant", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", documentsAvecStatut([], () => reponseJson(document(1)))],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    const boutonsDe = (nom: string) =>
      ligneDe(nom)
        .queryAllByRole("button")
        .map((bouton) => bouton.textContent);

    expect(boutonsDe("document-1.pdf")).toEqual(["Passer à « Envoyé »"]);
    expect(boutonsDe("document-2.pdf")).toEqual(["Passer à « Signé »"]);
    // État final : aucune action de statut.
    expect(boutonsDe("document-3.pdf")).toEqual([]);
  });

  it("demande confirmation, envoie le PATCH, confirme le succès et relit la liste", async () => {
    const appels: AppelStatut[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecStatut(appels, () =>
          reponseJson(document(2, { statut: "signe", transitions_possibles: [] })),
        ),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-2.pdf");
    fireEvent.click(ligneDe("document-2.pdf").getByRole("button", { name: /Signé/ }));

    // Rien n'est envoyé avant la confirmation ; le passage à « Signé » est signalé.
    const modale = within(screen.getByRole("dialog"));
    expect(modale.getByText(/signé par toutes les parties/)).toBeDefined();
    expect(appels).toEqual([]);

    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Confirmer" }));

    await waitFor(() => expect(appels).toHaveLength(1));
    expect(appels[0]?.url).toContain("/api/v1/documents/2/statut");
    expect(appels[0]?.corps).toEqual({ statut: "signe" });

    const succes = await screen.findByRole("status");
    expect(succes.textContent).toContain("« document-2.pdf » est passé au statut « Signé »");
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
  });

  it("n'envoie rien quand on annule", async () => {
    const appels: AppelStatut[] = [];
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", documentsAvecStatut(appels, () => reponseJson(document(1)))],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: /Envoyé/ }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Annuler" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    expect(appels).toEqual([]);
  });

  it("affiche un 409 et propose de recharger la liste", async () => {
    const appels: AppelStatut[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecStatut(appels, () =>
          reponseErreur("invalid_status_transition", 409, {
            statut_actuel: "envoye",
            statut_demande: "envoye",
            transitions_possibles: ["signe"],
          }),
        ),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: /Envoyé/ }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.click(modale.getByRole("button", { name: "Confirmer" }));

    expect(await modale.findByText("Changement de statut refusé")).toBeDefined();
    expect(modale.getByText(/code : invalid_status_transition/)).toBeDefined();
    // Réessayer à l'identique échouerait : la boîte propose de recharger, pas de confirmer.
    expect(modale.queryByRole("button", { name: "Confirmer" })).toBeNull();
    expect(screen.queryByRole("status")).toBeNull();

    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Recharger la liste" }));

    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
    expect(appels).toHaveLength(1);
  });
});

describe("signature électronique d'un document (SIG-04, SIG-08, SIG-09)", () => {
  function signature(surcharge: Partial<SignatureDocument> = {}): SignatureDocument {
    return {
      statut: null,
      statut_libelle: null,
      signataires: [],
      motif_fin: null,
      lien_pdf_signe: null,
      actions: ["envoyer"],
      ...surcharge,
    };
  }

  const APERCU: ApercuSignature = {
    document_id: 1,
    envoyable: true,
    // Dans le désordre : la boîte les range par `ordre`.
    signataires: [
      {
        ordre: 2,
        role: "signataire",
        role_libelle: "Signataire",
        nom: "Claire Client",
        email: "claire@client.example",
        refus: null,
      },
      {
        ordre: 1,
        role: "president",
        role_libelle: "Président",
        nom: "Paul Président",
        email: "president@etic.example",
        refus: null,
      },
    ],
  };

  /** Faux `/api/v1/documents` : la liste, l'aperçu, et les POST de signature consignés. */
  function routesSignature(
    liste: Document[],
    {
      apercu = () => reponseJson(APERCU),
      action = () => reponseJson(liste[0]),
      posts = [],
    }: {
      apercu?: () => Response;
      action?: () => Response;
      posts?: string[];
    } = {},
  ): [string, (url: string, init?: RequestInit) => Response][] {
    return [
      ["/types-document", () => reponseJson(TYPES)],
      ["/signature/apercu", apercu],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "POST") {
            posts.push(url);
            return action();
          }
          return reponseJson({ items: liste, total: liste.length, limit: 25, offset: 0 });
        },
      ],
    ];
  }

  it("ne propose que les actions servies par le serveur", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([
        document(1, {
          transitions_possibles: [],
          signature: signature({ statut: "envoye", actions: ["annuler", "relancer"] }),
        }),
        document(2, { transitions_possibles: [], signature: signature({ actions: [] }) }),
      ]),
    );
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    const boutonsDe = (nom: string) =>
      ligneDe(nom)
        .queryAllByRole("button")
        .map((bouton) => bouton.textContent);
    expect(boutonsDe("document-1.pdf")).toEqual(["Relancer les signataires", "Annuler l'envoi"]);
    expect(boutonsDe("document-2.pdf")).toEqual([]);
  });

  it("confirme l'envoi avec les signataires dans l'ordre, puis l'envoie", async () => {
    const posts: string[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature(
        [document(1, { transitions_possibles: [], signature: signature() })],
        { posts },
      ),
    );
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Envoyer en signature" }));

    const modale = within(screen.getByRole("dialog"));
    await modale.findByText("Paul Président · president@etic.example");
    const roles = modale.getAllByRole("listitem").map((ligne) => ligne.textContent ?? "");
    expect(roles[0]).toContain("1. Président");
    expect(roles[1]).toContain("2. Signataire");
    expect(posts).toEqual([]);

    fireEvent.click(modale.getByRole("button", { name: "Envoyer" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(posts).toHaveLength(1);
    expect(posts[0]).toMatch(/\/api\/v1\/documents\/1\/signature$/);
  });

  it("montre le refus d'un signataire et ne propose pas l'envoi", async () => {
    const refus = "Aucun contact « Signataire » n'est associé à la transaction.";
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([document(1, { transitions_possibles: [], signature: signature() })], {
        apercu: () =>
          reponseJson({
            ...APERCU,
            envoyable: false,
            signataires: [
              APERCU.signataires[1],
              { ...APERCU.signataires[0], nom: null, email: null, refus },
            ],
          }),
      }),
    );
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Envoyer en signature" }));

    const modale = within(screen.getByRole("dialog"));
    expect(await modale.findByText(refus)).toBeDefined();
    expect(modale.queryByRole("button", { name: "Envoyer" })).toBeNull();
  });

  it("nomme l'intervenant avant de confirmer une action de signature", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes", etudesParNumero],
      ...routesSignature([
        document(1, {
          nom_fichier: "rm.pdf",
          hubspot_contact_id: "101",
          transitions_possibles: [],
          signature: signature({ statut: "envoye", actions: ["relancer"] }),
        }),
      ]),
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("rm.pdf");
    fireEvent.click(ligneDe("rm.pdf").getByRole("button", { name: "Relancer les signataires" }));

    const modale = within(screen.getByRole("dialog"));
    expect(modale.getByText("Intervenant")).toBeDefined();
    expect(await modale.findByText("Zoé Martin")).toBeDefined();
  });

  it("garde la boîte ouverte sur un refus du serveur, son message affiché", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature(
        [
          document(1, {
            transitions_possibles: [],
            signature: signature({ statut: "envoye", actions: ["annuler"] }),
          }),
        ],
        {
          action: () =>
            reponseErreur("conflict", 409, { raison: "signature_terminee" }),
        },
      ),
    );
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(ligneDe("document-1.pdf").getByRole("button", { name: "Annuler l'envoi" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.click(modale.getByRole("button", { name: "Annuler l'envoi" }));

    expect(await modale.findByText("Refus : conflict.")).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("affiche le suivi, le motif d'un retour en brouillon et le PDF signé", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([
        document(1, {
          transitions_possibles: [],
          signature: signature({
            statut: "refuse",
            statut_libelle: "Refusé",
            motif_fin: "Claire Client a refusé de signer.",
            lien_pdf_signe: "https://drive.google.com/open?id=signe",
            signataires: [
              {
                ordre: 2,
                role: "signataire",
                role_libelle: "Signataire",
                statut: "refuse",
                statut_libelle: "refusé",
                horodatage: null,
              },
              {
                ordre: 1,
                role: "president",
                role_libelle: "Président",
                statut: "en_attente",
                statut_libelle: "en attente",
                horodatage: null,
              },
            ],
          }),
        }),
      ]),
    );
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    const ligne = ligneDe("document-1.pdf");
    expect(ligne.getByText("Président : en attente")).toBeDefined();
    expect(ligne.getByText("Signataire : refusé")).toBeDefined();
    expect(ligne.getByText("Refusé : Claire Client a refusé de signer.")).toBeDefined();
    expect(ligne.getByRole("link", { name: /PDF signé/ }).getAttribute("href")).toBe(
      "https://drive.google.com/open?id=signe",
    );
  });
});

/** Requêtes de LISTE des documents (pas les imports), dans l'ordre. */
function lecturesDocuments(simulation: { appels: { url: string; methode: string }[] }) {
  return simulation.appels
    .filter((appel) => appel.methode === "GET" && appel.url.includes("/api/v1/documents"))
    .map((appel) => appel.url);
}

describe("filtre par intervenant de l'explorateur (ADM-01)", () => {
  it("se combine à tous les autres filtres et nomme la personne choisie", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes", etudesParNumero],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(
      <DocumentsPage />,
      "/documents?etude=0421&type=RM&statut=signe&intervenant=101&recherche=mission",
    );

    await screen.findByText("document-1.pdf");
    // L'URL ne porte que l'identifiant de contact ; le nom vient de HubSpot à l'affichage.
    await waitFor(() => {
      const menu = screen.getByLabelText("Intervenant") as HTMLSelectElement;
      expect(menu.value).toBe("101");
      expect(menu.selectedOptions[0]?.textContent).toContain("Zoé Martin");
    });

    const url = new URL(lecturesDocuments(simulation).at(-1) ?? "", "http://test");
    expect(url.searchParams.get("intervenant")).toBe("101");
    expect(url.searchParams.get("etude_numero")).toBe("0421");
    expect(url.searchParams.get("type")).toBe("RM");
    expect(url.searchParams.get("statut")).toBe("signe");
    expect(url.searchParams.get("recherche")).toBe("mission");
  });

  it("choisit un intervenant par son nom, le porte dans l'URL et revient en première page", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes", etudesParNumero],
      ["/api/v1/documents", pageDocuments],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?statut=signe&offset=25");

    await screen.findByRole("option", { name: /Adam Durand/ });
    fireEvent.change(screen.getByLabelText("Intervenant"), { target: { value: "102" } });

    await waitFor(() =>
      expect(
        lecturesDocuments(simulation).some(
          (url) =>
            url.includes("intervenant=102") &&
            url.includes("statut=signe") &&
            !url.includes("offset=25"),
        ),
      ).toBe(true),
    );
    expect(router.state.location.search).toContain("intervenant=102");
    // Le filtre se retire comme les autres, sans toucher au reste de la disposition.
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser" }));
    await waitFor(() => expect(router.state.location.search).not.toContain("intervenant"));
  });

  it("garde visible un intervenant filtré absent de la liste des options", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes", etudesParNumero],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?intervenant=999");

    await screen.findByText("document-1.pdf");
    await waitFor(() =>
      expect((screen.getByLabelText("Intervenant") as HTMLSelectElement).value).toBe("999"),
    );
    expect(screen.getByRole("option", { name: "Contact HubSpot 999" })).toBeDefined();
  });

  it("montre l'intervenant d'un document dans la colonne dédiée, un tiret ailleurs", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes", etudesParNumero],
      [
        "/api/v1/documents",
        () =>
          reponseJson({
            items: [
              document(1, { nom_fichier: "rm.pdf", type_code: "RM", hubspot_contact_id: "101" }),
              document(2, { nom_fichier: "convention.pdf" }),
            ],
            total: 2,
            limit: 25,
            offset: 0,
          }),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("rm.pdf");
    // La colonne n'est pas affichée par défaut : la liste porte surtout des documents d'étude.
    expect(screen.queryByRole("columnheader", { name: "Intervenant" })).toBeNull();

    fireEvent.click(screen.getByText("Colonnes"));
    fireEvent.click(screen.getByRole("checkbox", { name: "Intervenant" }));

    expect(await screen.findByRole("columnheader", { name: "Intervenant" })).toBeDefined();
    await waitFor(() =>
      expect(within(screen.getByText("rm.pdf").closest("tr")!).getByText("Zoé Martin")).toBeDefined(),
    );
    // Un document d'étude ne désigne personne : la cellule reste vide de nom.
    expect(
      within(screen.getByText("convention.pdf").closest("tr")!).getByText("—"),
    ).toBeDefined();
  });

  it("nomme l'intervenant avant de confirmer un changement de statut", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes", etudesParNumero],
      [
        "/api/v1/documents",
        () =>
          reponseJson({
            items: [document(1, { nom_fichier: "rm.pdf", hubspot_contact_id: "101" })],
            total: 1,
            limit: 25,
            offset: 0,
          }),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("rm.pdf");
    fireEvent.click(ligneDe("rm.pdf").getByRole("button", { name: /Envoyé/ }));

    const modale = within(screen.getByRole("dialog"));
    expect(modale.getByText("Intervenant")).toBeDefined();
    expect(await modale.findByText("Zoé Martin")).toBeDefined();
  });
});

/** Import : référentiel avec un RM, études et intervenants nommés ; le POST est enregistré
 *  et sa réponse choisie par le test. */
function simulerImportIntervenant(
  corps: FormData[],
  reponsePost: () => Response = () => reponseJson(document(99), 201),
) {
  return simulerApi(MEMBRE_MANAGE, [
    ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
    ["/api/v1/etudes", etudesParNumero],
    [
      "/api/v1/documents",
      (url, init) => {
        if (init?.method !== "POST") return pageDocuments(url);
        corps.push(init.body as FormData);
        return reponsePost();
      },
    ],
  ]);
}

/** Choisit un type une fois le référentiel chargé : un `select` ne retient pas une valeur
 *  dont l'option n'existe pas encore. */
async function choisirType(modale: ReturnType<typeof within>, id: string, libelle: RegExp) {
  await modale.findByRole("option", { name: libelle });
  fireEvent.change(modale.getByLabelText("Type de document"), { target: { value: id } });
}

/** Tout sauf le type et l'intervenant : étude résolue, statut et fichier. */
async function remplirResteImport(modale: ReturnType<typeof within>) {
  fireEvent.change(modale.getByLabelText("Statut du document"), { target: { value: "signe" } });
  fireEvent.change(modale.getByLabelText("Fichier"), {
    target: { files: [new File(["%PDF-1.7"], "recap.pdf", { type: "application/pdf" })] },
  });
  fireEvent.change(modale.getByLabelText("Étude de rattachement"), { target: { value: "0421" } });
  await modale.findByText(/Étude 0421/);
}

describe("import : l'intervenant est demandé selon la famille du type (ADM-02, MET-16)", () => {
  it("ne demande pas d'intervenant pour un type qui n'en désigne aucun", async () => {
    const corps: FormData[] = [];
    simulerImportIntervenant(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(modale, "1", /Convention d'étude/);
    await remplirResteImport(modale);

    expect(modale.queryByLabelText("Intervenant de l'étude")).toBeNull();
    expect(boutonImporter(modale).disabled).toBe(false);
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    // Pas même une valeur vide : un intervenant fourni ferait refuser l'import.
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("demande l'intervenant dès qu'un type de la famille intervenant est choisi, et l'envoie", async () => {
    const corps: FormData[] = [];
    simulerImportIntervenant(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(modale, "3", /Récapitulatif de mission/);
    await remplirResteImport(modale);

    // Le champ apparaît, et l'écran dit POURQUOI : c'est la famille du type.
    const champ = await modale.findByLabelText("Intervenant de l'étude");
    expect(modale.getByText(/Famille « Intervenant »/)).toBeDefined();
    // Tant qu'aucune personne n'est choisie, l'import ne part pas.
    expect(boutonImporter(modale).disabled).toBe(true);

    fireEvent.change(champ, { target: { value: "101" } });
    expect(boutonImporter(modale).disabled).toBe(false);
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("hubspot_contact_id")).toBe("101");
    expect(corps[0]?.get("type_document_id")).toBe("3");
  });

  it("oublie l'intervenant choisi quand le type redevient un document d'étude", async () => {
    const corps: FormData[] = [];
    simulerImportIntervenant(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(modale, "3", /Récapitulatif de mission/);
    await remplirResteImport(modale);
    fireEvent.change(await modale.findByLabelText("Intervenant de l'étude"), {
      target: { value: "101" },
    });

    await choisirType(modale, "1", /Convention d'étude/);
    expect(modale.queryByLabelText("Intervenant de l'étude")).toBeNull();

    // Rouvert sur un RM, le champ repart sans personne choisie : la précédente ne se
    // rattache pas en silence à un autre document.
    await choisirType(modale, "3", /Récapitulatif de mission/);
    const champ = (await modale.findByLabelText("Intervenant de l'étude")) as HTMLSelectElement;
    expect(champ.value).toBe("");
    expect(boutonImporter(modale).disabled).toBe(true);

    await choisirType(modale, "1", /Convention d'étude/);
    fireEvent.click(boutonImporter(modale));
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("propose les intervenants sans leur nom quand HubSpot n'a pas répondu", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      [
        "/api/v1/etudes/intervenants",
        () =>
          reponseJson({
            items: [{ hubspot_contact_id: "101", nom: null, nb_etudes: 1 }],
            sources_indisponibles: ["hubspot"],
          }),
      ],
      ["/api/v1/etudes", etudesParNumero],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(modale, "3", /Récapitulatif de mission/);

    expect(await modale.findByRole("option", { name: "Contact HubSpot 101" })).toBeDefined();
    expect(modale.getByText(/HubSpot n'a pas répondu/)).toBeDefined();
  });
});

/** Refus du serveur sur le champ `hubspot_contact_id` : `422 validation_error`, motif
 *  machine dans `details.errors[0].type`. */
function refusIntervenant(type: string) {
  return reponseErreur("validation_error", 422, {
    errors: [
      { loc: ["body", "hubspot_contact_id"], msg: "Message technique du serveur.", type },
    ],
  });
}

describe("import : chaque refus lié à l'intervenant se dit en langage métier", () => {
  async function importerEtLireLeRefus(reponsePost: () => Response, typeId = "3") {
    simulerImportIntervenant([], reponsePost);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(
      modale,
      typeId,
      typeId === "3" ? /Récapitulatif de mission/ : /Convention d'étude/,
    );
    await remplirResteImport(modale);
    if (typeId === "3") {
      fireEvent.change(await modale.findByLabelText("Intervenant de l'étude"), {
        target: { value: "101" },
      });
    }
    fireEvent.click(boutonImporter(modale));
    return modale;
  }

  it("dit qu'un récapitulatif de mission doit désigner quelqu'un", async () => {
    const modale = await importerEtLireLeRefus(() => refusIntervenant("intervenant_obligatoire"));

    expect(await modale.findByText("Intervenant à choisir")).toBeDefined();
    expect(modale.getByText(/choisissez-le avant d'importer/)).toBeDefined();
  });

  it("dit qu'un document d'étude ne désigne pas d'intervenant", async () => {
    const modale = await importerEtLireLeRefus(
      () => refusIntervenant("intervenant_non_attendu"),
      "1",
    );

    expect(await modale.findByText("Ce type de document ne désigne pas d'intervenant")).toBeDefined();
    expect(modale.getByText(/récapitulatifs de mission et leurs avenants/)).toBeDefined();
  });

  it("renvoie vers HubSpot quand le contact n'intervient pas sur l'étude", async () => {
    const modale = await importerEtLireLeRefus(() => refusIntervenant("intervenant_hors_etude"));

    expect(await modale.findByText("Ce contact n'est pas intervenant de cette étude")).toBeDefined();
    // La correction se fait dans le CRM, pas dans le formulaire.
    expect(modale.getByText(/associez-le à la transaction avec le libellé « Intervenant.e »/)).toBeDefined();
  });

  it("demande de compléter une fiche HubSpot sans prénom ni nom", async () => {
    const modale = await importerEtLireLeRefus(() => refusIntervenant("intervenant_sans_nom"));

    expect(await modale.findByText("Fiche HubSpot incomplète")).toBeDefined();
    expect(modale.getByText(/Complétez sa fiche dans HubSpot/)).toBeDefined();
  });

  it("dit que HubSpot est injoignable et que rien n'a été déposé", async () => {
    const modale = await importerEtLireLeRefus(() =>
      reponseErreur("external_service_unavailable", 502, {
        service: "hubspot",
        service_libelle: "HubSpot",
      }),
    );

    expect(await modale.findByText("HubSpot est injoignable")).toBeDefined();
    expect(modale.getByText(/Rien n'a été déposé : réessayez/)).toBeDefined();
  });

  it("ne parle pas du dossier de l'intervenant pour un document qui n'en a pas", async () => {
    const modale = await importerEtLireLeRefus(
      () =>
        reponseErreur("external_service_unavailable", 502, {
          service: "hubspot",
          service_libelle: "HubSpot",
        }),
      "1",
    );

    expect(await modale.findByText("Service externe indisponible")).toBeDefined();
    expect(modale.queryByText(/Le dossier de l'intervenant/)).toBeNull();
  });

  it("laisse l'état d'erreur commun traiter un refus qui ne porte pas sur l'intervenant", async () => {
    const modale = await importerEtLireLeRefus(() =>
      reponseErreur("external_service_unavailable", 502, {
        service: "drive",
        service_libelle: "Google Drive",
      }),
    );

    expect(await modale.findByText("Service externe indisponible")).toBeDefined();
    expect(modale.queryByText("HubSpot est injoignable")).toBeNull();
  });
});

describe("import d'un avenant : rattaché à un document signé de l'étude (§5.3)", () => {
  const TYPE_AV = {
    ...TYPES[0],
    id: 5,
    code: "AV",
    code_affiche: "AV",
    libelle: "Avenant",
    types_parents_ids: [1],
  };
  const TYPE_ARM = {
    ...TYPE_RM,
    id: 6,
    code: "ARM",
    code_affiche: "ARM",
    libelle: "Avenant de récapitulatif de mission",
    types_parents_ids: [3],
  };
  // `types_avenant_acceptes` est calculé par le serveur : l'écran ne fait que le lire.
  const SIGNES: Document[] = [
    document(40, {
      statut: "signe",
      nom_fichier: "0421_CE.pdf",
      types_avenant_acceptes: [{ id: 5, code: "AV", code_affiche: "AV", libelle: "Avenant" }],
    }),
    document(41, {
      statut: "signe",
      nom_fichier: "0421_RM_Martin.pdf",
      type_document_id: 3,
      types_avenant_acceptes: [
        { id: 6, code: "ARM", code_affiche: "ARM", libelle: "Avenant de récapitulatif" },
      ],
    }),
    // Un avenant signé ne reçoit pas d'avenant : il n'est jamais proposé.
    document(42, {
      statut: "signe",
      nom_fichier: "0421_AV1.pdf",
      type_document_id: 5,
      document_parent_id: 40,
    }),
  ];

  function simulerImportAvenant(
    corps: FormData[],
    reponsePost: () => Response = () => reponseJson(document(99), 201),
  ) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([...TYPES_AVEC_RM, TYPE_AV, TYPE_ARM])],
      ["/api/v1/etudes", etudesParNumero],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "POST") {
            corps.push(init.body as FormData);
            return reponsePost();
          }
          const params = new URL(url, "http://test").searchParams;
          if (params.get("statut") === "signe" && params.get("etude") === "7") {
            return reponseJson({ items: SIGNES, total: SIGNES.length, limit: 200, offset: 0 });
          }
          return pageDocuments(url);
        },
      ],
    ]);
  }

  async function preparerAvenant(typeId: string, libelle: RegExp) {
    rendrePage(<DocumentsPage />, "/documents");
    const modale = await ouvrirImport();
    await choisirType(modale, typeId, libelle);
    await remplirResteImport(modale);
    return modale;
  }

  it("demande le document d'origine parmi les documents signés du type complété", async () => {
    const corps: FormData[] = [];
    simulerImportAvenant(corps);
    const modale = await preparerAvenant("5", /^AV — Avenant$/);

    const champ = (await modale.findByLabelText("Document d'origine")) as HTMLSelectElement;
    await modale.findByRole("option", { name: "0421_CE.pdf" });
    expect([...champ.options].map((option) => option.text)).toEqual([
      "Choisir un document signé…",
      "0421_CE.pdf",
    ]);
    expect(boutonImporter(modale).disabled).toBe(true);

    fireEvent.change(champ, { target: { value: "40" } });
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("document_parent_id")).toBe("40");
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("ne demande pas d'intervenant pour l'avenant d'un récapitulatif : il est repris", async () => {
    const corps: FormData[] = [];
    simulerImportAvenant(corps);
    const modale = await preparerAvenant("6", /Avenant de récapitulatif/);

    expect(modale.queryByLabelText("Intervenant de l'étude")).toBeNull();
    expect(modale.queryByText(/à choisir ci-dessous/)).toBeNull();
    await modale.findByRole("option", { name: "0421_RM_Martin.pdf" });
    fireEvent.change(modale.getByLabelText("Document d'origine"), { target: { value: "41" } });
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("document_parent_id")).toBe("41");
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("n'envoie aucun document d'origine pour un type qui n'est pas un avenant", async () => {
    const corps: FormData[] = [];
    simulerImportAvenant(corps);
    const modale = await preparerAvenant("1", /Convention d'étude/);

    expect(modale.queryByLabelText("Document d'origine")).toBeNull();
    fireEvent.click(boutonImporter(modale));
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.has("document_parent_id")).toBe(false);
  });

  async function refusSurLeChamp(reponsePost: () => Response) {
    simulerImportAvenant([], reponsePost);
    const modale = await preparerAvenant("5", /^AV — Avenant$/);
    await modale.findByRole("option", { name: "0421_CE.pdf" });
    fireEvent.change(modale.getByLabelText("Document d'origine"), { target: { value: "40" } });
    fireEvent.click(boutonImporter(modale));
    return modale;
  }

  it("affiche sur le champ le refus de validation du serveur", async () => {
    const modale = await refusSurLeChamp(() =>
      reponseErreur("validation_error", 422, {
        errors: [
          {
            loc: ["body", "document_parent_id"],
            msg: "Un avenant de type « AV » ne complète pas un document de type « RM ».",
            type: "document_parent_type_non_lie",
          },
        ],
      }),
    );

    expect(
      await modale.findByText(
        "Un avenant de type « AV » ne complète pas un document de type « RM ».",
      ),
    ).toBeDefined();
    // Dit une seule fois, sur le champ : pas de second bandeau d'erreur générique.
    expect(modale.queryByText("Refus : validation_error.")).toBeNull();
  });

  it("affiche sur le champ le refus d'un document qui n'est pas signé", async () => {
    const modale = await refusSurLeChamp(() =>
      reponseErreur("conflict", 409, { raison: "document_parent_non_signe" }),
    );

    const refus = await modale.findByText("Refus : conflict.");
    expect(refus.getAttribute("role")).toBe("alert");
  });
});

/* -- Documents de livrable (MET-20) --------------------------------------------------- */

/** Le PVFR : sa cible est le livrable, ce qui fait demander le livrable à l'import. */
const TYPE_PVFR = {
  ...TYPES[0],
  id: 4,
  code: "PVFR",
  code_affiche: "PVFR",
  libelle: "Procès-verbal de fin de recette",
  cible: "livrable",
};

/** JSON de l'étude 7 : deux livrables identifiés, L1 et L2. */
function jsonEtude() {
  return reponseJson({
    etude_id: 7,
    payload: {
      livrables: [
        { id: "0000aaaa", nom: "Maquettes" },
        { id: "0000bbbb", nom: "Site" },
      ],
    },
  });
}

describe("documents de livrable (MET-20)", () => {
  const PVFR = document(5, {
    nom_fichier: "pvfr.pdf",
    type_code: "PVFR",
    livrable: { id: "0000bbbb", numero: 2, nom: "Site" },
  });
  const ORPHELIN = document(6, {
    nom_fichier: "orphelin.pdf",
    type_code: "PVFR",
    livrable: { id: "0000cccc", numero: null, nom: null },
  });

  function simuler(appels: AppelStatut[] = [], corps: FormData[] = []) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([...TYPES, TYPE_PVFR])],
      ["/json", jsonEtude],
      ["/api/v1/etudes", etudesParNumero],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "PATCH") {
            appels.push({ url, corps: JSON.parse(String(init.body)) });
            return reponseJson({ ...ORPHELIN, livrable: { id: "0000aaaa", numero: 1, nom: "Maquettes" } });
          }
          if (init?.method === "POST") {
            corps.push(init.body as FormData);
            return reponseJson(PVFR, 201);
          }
          return reponseJson({ items: [PVFR, ORPHELIN, document(1)], total: 3, limit: 25, offset: 0 });
        },
      ],
    ]);
  }

  it("dit quel livrable chaque PVFR désigne, et lequel a disparu", async () => {
    simuler();
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("pvfr.pdf");
    expect(ligneDe("pvfr.pdf").getByText("L2 · Site")).toBeDefined();
    expect(ligneDe("orphelin.pdf").getByText("Livrable retiré")).toBeDefined();
    expect(
      ligneDe("document-1.pdf").queryByRole("button", { name: "Rattacher à un autre livrable" }),
    ).toBeNull();
  });

  it("rattache un PVFR à un autre livrable de son étude", async () => {
    const appels: AppelStatut[] = [];
    simuler(appels);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("orphelin.pdf");
    fireEvent.click(
      ligneDe("orphelin.pdf").getByRole("button", { name: "Rattacher à un autre livrable" }),
    );
    const modale = within(screen.getByRole("dialog"));
    await modale.findByRole("option", { name: "L1 · Maquettes" });
    fireEvent.change(modale.getByLabelText("Livrable"), { target: { value: "0000aaaa" } });
    fireEvent.click(modale.getByRole("button", { name: "Rattacher" }));

    await waitFor(() => expect(appels).toHaveLength(1));
    expect(appels[0]?.url).toContain("/api/v1/documents/6/livrable");
    expect(appels[0]?.corps).toEqual({ livrable_id: "0000aaaa" });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("demande le livrable à l'import d'un PVFR, et l'envoie", async () => {
    const corps: FormData[] = [];
    simuler([], corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(modale, "4", /Procès-verbal de fin de recette/);
    await remplirResteImport(modale);

    const champ = await modale.findByLabelText("Livrable");
    await modale.findByRole("option", { name: "L2 · Site" });
    expect(boutonImporter(modale).disabled).toBe(true);
    fireEvent.change(champ, { target: { value: "0000bbbb" } });
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("livrable_id")).toBe("0000bbbb");
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });
});
