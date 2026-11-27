/**
 * Liste des documents — ADM-01, ADM-02, DATA-03, DATA-04, SIG-04, SIG-08, SIG-09, MET-16,
 * MET-20, GEN-05.
 *
 * Inventaire exécutable des règles de la page : filtres et pagination portés par l'URL, gestes
 * proposés selon le serveur et confirmés, import, tiroir de détail.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { DocumentsPage } from "./DocumentsPage";
import { chercher, choisir, inactif } from "@etic-insa/ui/test/controles";
import {
  INTERVENANTS_CONNUS,
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
  typeDocument,
} from "../test/rendu";
import { libelleStatut } from "../lib/libelles";
import type { ApercuSignature, Document, SignatureDocument } from "../types/api";

function doc(id: number, surcharge: Partial<Document> = {}): Document {
  return {
    id,
    etude_id: 7,
    type_document_id: 1,
    drive_file_id: `drive-${id}`,
    nom_fichier: `document-${id}.pdf`,
    nom_standard: `0421 - CE - Convention d'étude.pdf`,
    statut: "brouillon",
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:00Z",
    lien_drive: `https://drive.google.com/open?id=drive-${id}`,
    type_code: "CE",
    etude_numero: "0421",
    transitions_possibles: ["envoye"],
    // Importé par défaut : seul un document `genere` s'exporte en PDF (GEN-05).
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
    // Refusé par défaut : « Supprimer » n'est actif que là où un test le demande (DATA-04).
    // `supprimable` se déduit du motif, comme le serveur le calcule.
    motif_non_supprimable: surcharge.supprimable
      ? null
      : (surcharge.motif_non_supprimable ?? "Ce document ne se supprime pas."),
    supprimable: surcharge.supprimable ?? false,
  };
}

/** Le motif que sert le serveur pour un document signé, affiché tel quel. */
const MOTIF_SIGNE = "Un document signé ne se supprime pas : corrigez-le par un avenant.";

const TYPES = [typeDocument({ id: 1, code: "CE", template_drive_file_id: null, generable: false })];

/** Type qui a l'intervenant pour cible (MET-16) : la cible servie compte, jamais le code. */
const TYPE_RM = typeDocument({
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
});

const TYPES_AVEC_RM = [...TYPES, TYPE_RM];

/** 30 documents : au-delà de la page de 25, la pagination est réellement offerte. */
function pageDocuments(url: string) {
  const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
  return reponseJson({ items: [doc(offset + 1)], total: 30, limit: 25, offset });
}

function liste(items: Document[]) {
  return reponseJson({ items, total: items.length, limit: 25, offset: 0 });
}

/** Deux études : le faux `/etudes` répond selon `numero` ou `recherche` (fragment du numéro ou du titre),
 *  et sert aussi `/etudes/intervenants`, comme le vrai. */
type EtudeMinimale = { id: number; numero: string; hubspot_deal_id: string; titre: string | null };
const ETUDES: EtudeMinimale[] = [
  { id: 7, numero: "0421", hubspot_deal_id: "DEAL-0421", titre: "Site vitrine" },
  { id: 8, numero: "0422", hubspot_deal_id: "DEAL-0422", titre: null },
];

function etudes(url: string) {
  if (url.includes("/etudes/intervenants")) return reponseJson(INTERVENANTS_CONNUS);
  const params = new URL(url, "http://test").searchParams;
  const numero = params.get("numero");
  const recherche = params.get("recherche") ?? "";
  const items = ETUDES.filter((etude) =>
    numero !== null ? etude.numero === numero : etude.numero.includes(recherche) || (etude.titre ?? "").includes(recherche),
  ).map((etude) => ({
    ...etude,
    type_contrat: "CE",
    type_contrat_libelle: "Convention d'étude",
    convention_cadre_id: null,
    incoherences_ouvertes: 0,
    created_at: "2026-09-01T10:00:00Z",
    updated_at: "2026-09-01T10:00:00Z",
  }));
  return reponseJson({ items, total: items.length, limit: 20, offset: 0 });
}

/* -- Gestes de l'interface ------------------------------------------------------------ */

/** Ouvre le menu « … » d'une ligne. */
async function menuDe(nomFichier: string) {
  fireEvent.click(await screen.findByRole("button", { name: `Actions pour ${nomFichier}` }));
  return within(await screen.findByRole("menu"));
}

/** Choisit un geste du menu « … » d'une ligne, et rend sa confirmation. */
async function demander(nomFichier: string, geste: string) {
  fireEvent.click((await menuDe(nomFichier)).getByRole("menuitem", { name: geste }));
  return within(await screen.findByRole("alertdialog"));
}

/** Les entrées actives (non grisées) d'un menu. */
function entreesActives(menu: ReturnType<typeof within>): string[] {
  const entrees: HTMLElement[] = menu.getAllByRole("menuitem");
  return entrees
    .filter((entree) => entree.getAttribute("aria-disabled") !== "true")
    .map((entree) => entree.textContent ?? "");
}

function dialogue() {
  return within(screen.getByRole("dialog"));
}

function ligneDe(nomFichier: string) {
  return within(screen.getByText(nomFichier).closest("tr")!);
}

/** Ouvre le popover « Plus de filtres » (type, étude, intervenant). */
async function ouvrirPlusDeFiltres() {
  fireEvent.click(await screen.findByRole("button", { name: /^Plus de filtres/ }));
}

/** Ouvre « Plus de filtres » et rend le champ demandé. */
async function champReplie(nom: "Étude" | "Intervenant") {
  await ouvrirPlusDeFiltres();
  return (await screen.findByRole("combobox", { name: nom })) as HTMLInputElement;
}

function lecturesListe(simulation: { appels: { url: string; methode: string }[] }) {
  return simulation.appels.filter(
    (appel) =>
      appel.methode === "GET" &&
      appel.url.includes("/api/v1/documents") &&
      !appel.url.includes("/signature/"),
  ).length;
}

describe("liste des documents", () => {
  it("nomme le membre qui a ajouté chaque document, un tiret sans nom connu", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        () =>
          reponseJson({
            items: [
              doc(1, { cree_par: "m-1", cree_par_nom: "Ada Lovelace" }),
              doc(2, { cree_par: "m-2", cree_par_nom: null }),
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
    expect(within(seconde).getByText("non renseigné")).toBeDefined();
    expect(screen.getByRole("columnheader", { name: "Ajouté par" })).toBeDefined();
  });

  it("garde l'offset quand on change de page (ADM-01)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(screen.getByRole("button", { name: "Page suivante" }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.url.includes("/api/v1/documents") && appel.url.includes("offset=25"),
        ),
      ).toBe(true),
    );
  });

  it("ramène en première page quand un filtre change, et choisit l'étude par son numéro", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudes],
      ["/api/v1/documents", pageDocuments],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?offset=25");

    await screen.findByText("document-26.pdf");
    await chercher(await champReplie("Étude"), "042", /0421 - Site vitrine/);

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) =>
            appel.url.includes("etude_numero=0421") && !appel.url.includes("offset=25"),
        ),
      ).toBe(true),
    );
    expect(router.state.location.search).toBe("?etude=0421");
  });

  it("retombe en saisie libre quand le référentiel des types est indisponible", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseErreur("external_service_unavailable", 502)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=CE");

    // Le filtre reste actif côté requête : l'interface le montre, au lieu d'un menu vide qui
    // laisserait croire à une réinitialisation (le 5xx est rejoué une fois, sans délai en test).
    await ouvrirPlusDeFiltres();
    await waitFor(() => {
      const champ = screen.getByLabelText("Type de document") as HTMLInputElement;
      expect(champ.tagName).toBe("INPUT");
      expect(champ.value).toBe("CE");
    });
    // Replié, le filtre reste compté sur son bouton.
    expect(screen.getByRole("button", { name: "Plus de filtres (1)" })).toBeDefined();
  });

  it("ouvre le fichier sur le Drive par le titre, dans un nouvel onglet (INT-04)", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", () => liste([doc(1), doc(2, { lien_drive: null })])],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const lien = await screen.findByRole("link", { name: /document-1\.pdf/ });
    expect(lien.getAttribute("href")).toBe("https://drive.google.com/open?id=drive-1");
    expect(lien.getAttribute("target")).toBe("_blank");
    // Aucune URL fabriquée côté interface : sans lien servi, le dire.
    expect(screen.queryByRole("link", { name: /document-2\.pdf/ })).toBeNull();
    expect(ligneDe("document-2.pdf").getByText("(lien indisponible)")).toBeDefined();
  });

  it("mène à l'étude par un lien de la couleur du texte, pas orange (R19)", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", () => liste([doc(1)])],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByRole("link", { name: /document-1\.pdf/ });
    const etude = ligneDe("document-1.pdf").getByRole("link", { name: "0421" });
    expect(etude.getAttribute("href")).toBe("/etudes/7");
    expect(etude.className).toContain("text-foreground");
    expect(etude.className).not.toContain("text-primary-text");
  });

  it("dit pourquoi la liste est vide, et quoi faire", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", () => liste([])],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?statut=signe");

    expect(await screen.findByText("Aucun document pour ces filtres")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser les filtres" }));
    expect(await screen.findByText("Aucun document référencé")).toBeDefined();
    expect(router.state.location.search).toBe("");
  });
});

/* -- Import (ADM-02) ------------------------------------------------------------------- */

type Modale = ReturnType<typeof within>;

async function ouvrirImport() {
  fireEvent.click(await screen.findByRole("button", { name: "Importer un document" }));
  await screen.findByRole("dialog");
  return dialogue();
}

function boutonImporter(modale: Modale) {
  return modale.getByRole("button", { name: "Importer" });
}

function choisirFichier(nom = "convention.pdf") {
  const champ = screen.getByRole("dialog").querySelector<HTMLInputElement>('input[type="file"]')!;
  fireEvent.change(champ, {
    target: { files: [new File(["%PDF-1.7"], nom, { type: "application/pdf" })] },
  });
}

async function choisirEtude(modale: Modale, numero: string) {
  await chercher(modale.getByRole("combobox", { name: "Étude" }), numero, new RegExp(`^${numero}`));
}

async function choisirType(modale: Modale, libelle: RegExp) {
  await choisir(modale.getByRole("combobox", { name: /Type de document/ }), libelle);
}

async function choisirStatut(modale: Modale, statut: string) {
  await choisir(modale.getByRole("combobox", { name: /Statut du document/ }), statut);
}

/** Tape la date au clavier (jj/mm/aaaa) : le champ la lit en le quittant. */
function saisirDateSignature(modale: Modale, date: string) {
  const champ = modale.getByRole("textbox", { name: /Date de signature/ });
  fireEvent.change(champ, { target: { value: date } });
  fireEvent.blur(champ);
}

type Route = [string, (url: string, init?: RequestInit) => Response];

/** Simulation commune de l'import : le POST garde le multipart envoyé. */
function simulerImport(
  corps: FormData[],
  {
    types = TYPES as unknown[],
    reponsePost = () => reponseJson(doc(99), 201),
    documents = pageDocuments as (url: string) => Response,
    routes = [] as Route[],
  } = {},
) {
  return simulerApi(MEMBRE_MANAGE, [
    ...routes,
    ["/types-document", () => reponseJson(types)],
    ["/api/v1/etudes", etudes],
    [
      "/api/v1/documents",
      (url, init) => {
        if (init?.method !== "POST") return documents(url);
        corps.push(init.body as FormData);
        return reponsePost();
      },
    ],
  ]);
}

/** Ce qu'un import demande toujours : fichier, étude 0421, statut « Signé » et sa date. */
async function remplirCommun(modale: Modale) {
  choisirFichier();
  await modale.findByText("convention.pdf");
  await choisirEtude(modale, "0421");
  await choisirStatut(modale, "Signé");
  saisirDateSignature(modale, "02/03/2026");
}

describe("import d'un document (ADM-02)", () => {
  it("dépose le fichier dans l'étude choisie, l'annonce et ouvre le document importé", async () => {
    const corps: FormData[] = [];
    simulerImport(corps);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Convention d'étude/);
    expect(inactif(boutonImporter(modale))).toBe(false);
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("etude_id")).toBe("7");
    expect(corps[0]?.get("type_document_id")).toBe("1");
    expect((corps[0]!.get("fichier") as File).name).toBe("convention.pdf");
    // Le dialogue se ferme, sans demander s'il faut abandonner la saisie ; le tiroir du
    // document importé s'ouvre, avec l'annonce.
    await waitFor(() =>
      expect(screen.queryByRole("heading", { name: "Importer un document" })).toBeNull(),
    );
    expect(screen.queryByText("Abandonner la saisie ?")).toBeNull();
    await waitFor(() => expect(router.state.location.search).toContain("document=99"));
    expect(
      await screen.findByText(/« document-99\.pdf » est importé dans l'étude 0421/),
    ).toBeDefined();
  });

  it("n'importe pas tant qu'aucune étude n'est choisie, et dit ce qui manque", async () => {
    const simulation = simulerImport([]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    choisirFichier();
    await choisirType(modale, /Convention d'étude/);
    await choisirStatut(modale, "Signé");

    expect(inactif(boutonImporter(modale))).toBe(true);
    expect(modale.getByText("Choisissez l'étude.")).toBeDefined();
    fireEvent.click(boutonImporter(modale));
    expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(false);
  });

  it("importe dans l'étude choisie en dernier : 0421 puis 0422 importe dans 0422", async () => {
    const corps: FormData[] = [];
    simulerImport(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Convention d'étude/);
    await choisirEtude(modale, "0422");
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("etude_id")).toBe("8");
  });

  it("reprend l'étude du filtre", async () => {
    simulerImport([]);
    rendrePage(<DocumentsPage />, "/documents?etude=0421");

    await screen.findByText("document-1.pdf");
    expect(screen.getByRole("button", { name: "Plus de filtres (1)" })).toBeDefined();
    const modale = await ouvrirImport();
    await waitFor(() =>
      expect((modale.getByRole("combobox", { name: "Étude" }) as HTMLInputElement).value).toBe(
        "0421 - Site vitrine",
      ),
    );
  });

  it("ne propose que les types non archivés", async () => {
    const facture = { ...TYPES[0], id: 2, code: "FA", code_affiche: "FA", libelle: "Facture" };
    simulerImport([], { types: [...TYPES, { ...facture, archive: true }] });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    fireEvent.click(modale.getByRole("combobox", { name: /Type de document/ }));
    await screen.findByRole("option", { name: /Convention d'étude/ });
    expect(screen.queryByRole("option", { name: /Facture/ })).toBeNull();
  });

  it("protège la saisie : fermer demande d'abord s'il faut l'abandonner (R9)", async () => {
    simulerImport([]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    choisirFichier();
    await modale.findByText("convention.pdf");
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });

    expect(await modale.findByText("Abandonner la saisie ?")).toBeDefined();
    fireEvent.click(modale.getByRole("button", { name: "Continuer la saisie" }));
    expect(modale.getByText("convention.pdf")).toBeDefined();

    fireEvent.click(modale.getByRole("button", { name: "Annuler" }));
    fireEvent.click(await modale.findByRole("button", { name: "Abandonner" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("import : le statut est choisi, jamais deviné (décision §15.3)", () => {
  it("n'importe pas tant qu'aucun statut n'est choisi, et le dit", async () => {
    const simulation = simulerImport([]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    choisirFichier();
    await choisirEtude(modale, "0421");
    await choisirType(modale, /Convention d'étude/);

    // Aucune valeur présélectionnée : le choix vaut attestation.
    expect(modale.getByRole("combobox", { name: /Statut du document/ }).textContent).toContain(
      "Choisir un statut…",
    );
    expect(modale.getByText(/un document ne s'importe pas sans son statut/i)).toBeDefined();
    expect(inactif(boutonImporter(modale))).toBe(true);
    fireEvent.click(boutonImporter(modale));
    expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(false);
  });

  it("envoie le statut choisi, sous sa valeur sans accent", async () => {
    const corps: FormData[] = [];
    simulerImport(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    choisirFichier();
    await choisirEtude(modale, "0421");
    await choisirType(modale, /Convention d'étude/);
    await choisirStatut(modale, "Envoyé");
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("statut")).toBe("envoye");
    // Seul un document signé porte une date de signature : le champ n'est ni montré ni envoyé.
    expect(modale.queryByRole("textbox", { name: /Date de signature/ })).toBeNull();
    expect(corps[0]?.has("signe_le")).toBe(false);
    // Sans nom saisi, le serveur nomme le fichier : le champ n'est pas envoyé.
    expect(corps[0]?.has("nom")).toBe(false);
  });

  it("propose le nom standard et envoie le nom saisi à la place", async () => {
    const corps: FormData[] = [];
    simulerImport(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Convention d'étude/);
    const champ = modale.getByRole("textbox", { name: /Nom du fichier/ });
    expect(champ.getAttribute("placeholder")).toBe("0421 - CE - Convention d'étude");
    fireEvent.change(champ, { target: { value: "  CE signée par le client  " } });
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("nom")).toBe("CE signée par le client");
  });
});

describe("import d'un autre document : hors catégorie, il est nommé (§15.59)", () => {
  const AUTRE = typeDocument({
    id: 3,
    code: "AUTRE",
    libelle: "Autre document",
    famille: "autre",
    template_drive_file_id: null,
    generable: false,
    hors_categorie: true,
  });

  it("le propose en dernier, et n'importe pas sans nom saisi", async () => {
    const corps: FormData[] = [];
    // Servi en premier, comme le tri par code le place : l'écran le range en dernier.
    simulerImport(corps, { types: [AUTRE, ...TYPES] });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    fireEvent.click(modale.getByRole("combobox", { name: /Type de document/ }));
    const options = await screen.findAllByRole("option");
    expect(options.map((option) => option.textContent)).toEqual([
      expect.stringMatching(/Convention d'étude/),
      expect.stringMatching(/Autre document/),
    ]);
    fireEvent.keyDown(document.activeElement!, { key: "Escape" });
    await remplirCommun(modale);
    await choisirType(modale, /Autre document/);

    expect(inactif(boutonImporter(modale))).toBe(true);
    expect(modale.getByText("Nommez le document.")).toBeDefined();
    const champ = modale.getByRole("textbox", { name: /Nom du fichier/ });
    // Réduit à l'extension du fichier déposé, le nom ne dit rien : toujours bloqué.
    fireEvent.change(champ, { target: { value: " .PDF " } });
    expect(inactif(boutonImporter(modale))).toBe(true);
    fireEvent.change(champ, { target: { value: "Charte fournisseur" } });
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("nom")).toBe("Charte fournisseur");
    expect(corps[0]?.get("type_document_id")).toBe("3");
  });
});

describe("import d'un document signé : sa date de signature est demandée (§15.16)", () => {
  it("n'importe pas sans la date, puis l'envoie au format ISO", async () => {
    const corps: FormData[] = [];
    simulerImport(corps);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    choisirFichier();
    await choisirEtude(modale, "0421");
    await choisirType(modale, /Convention d'étude/);
    await choisirStatut(modale, "Signé");

    expect(inactif(boutonImporter(modale))).toBe(true);
    expect(modale.getByText("Indiquez la date de signature.")).toBeDefined();

    saisirDateSignature(modale, "02/03/2026");
    await waitFor(() => expect(inactif(boutonImporter(modale))).toBe(false));
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("statut")).toBe("signe");
    expect(corps[0]?.get("signe_le")).toBe("2026-03-02");
  });

  it("refuse une date future sans l'envoyer", async () => {
    const simulation = simulerImport([]);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Convention d'étude/);
    saisirDateSignature(modale, `01/01/${new Date().getFullYear() + 1}`);

    await waitFor(() => expect(inactif(boutonImporter(modale))).toBe(true));
    fireEvent.click(boutonImporter(modale));
    expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(false);
  });

  it("dit sous le champ le refus du serveur", async () => {
    const message = "La date de signature ne peut pas être postérieure à aujourd'hui.";
    simulerImport([], {
      reponsePost: () =>
        reponseErreur("validation_error", 422, {
          errors: [{ loc: ["body", "signe_le"], type: "signe_le_futur", msg: message }],
        }),
    });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Convention d'étude/);
    fireEvent.click(boutonImporter(modale));

    expect(await modale.findByText(message)).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });
});

/* -- Filtres --------------------------------------------------------------------------- */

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

function lecturesDocuments(simulation: { appels: { url: string; methode: string }[] }) {
  return simulation.appels
    .filter((appel) => appel.methode === "GET" && appel.url.includes("/api/v1/documents"))
    .map((appel) => appel.url);
}

describe("filtres de la liste", () => {
  it("n'envoie pas une étude invalide de l'adresse, et ne la présente pas comme un filtre", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", () => liste([])],
    ]);
    rendrePage(<DocumentsPage />, "/documents?etude=042");

    // Rien n'est filtré : l'état vide ne parle pas de filtres.
    expect(await screen.findByText("Aucun document référencé")).toBeDefined();
    expect(screen.queryByText("Aucun document pour ces filtres")).toBeNull();
    expect(screen.getByRole("button", { name: "Plus de filtres" })).toBeDefined();
    expect((await champReplie("Étude")).value).toBe("");
    expect(simulation.appels.some((appel) => appel.url.includes("etude_numero"))).toBe(false);
  });

  it("propose au filtre les types archivés, signalés, et garde un filtre sur l'un d'eux", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([...TYPES, TYPE_ARCHIVE])],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=FA");

    await ouvrirPlusDeFiltres();
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Type de document" }).textContent).toContain(
        "FA - Facture (archivé)",
      ),
    );
    expect(
      simulation.appels.some(
        (appel) => appel.url.includes("/api/v1/documents") && appel.url.includes("type=FA"),
      ),
    ).toBe(true);
  });

  it("garde visible un type de l'URL absent du référentiel", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents?type=ZZ");

    await ouvrirPlusDeFiltres();
    await waitFor(() =>
      expect(screen.getByRole("combobox", { name: "Type de document" }).textContent).toContain(
        "ZZ (type inconnu)",
      ),
    );
  });

  it("filtre par statut, porte le filtre dans l'URL et revient en première page", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?offset=25");

    await screen.findByText("document-26.pdf");
    await choisir(screen.getByRole("combobox", { name: "Statut" }), "Signé");

    await waitFor(() => expect(router.state.location.search).toBe("?statut=signe"));
    expect(lecturesDocuments(simulation).at(-1)).toContain("statut=signe");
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
    expect(lecturesDocuments(simulation).some((url) => url.includes("offset=25"))).toBe(true);
  });

  it("trie par en-tête de colonne et porte le tri dans l'URL", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", pageDocuments],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    fireEvent.click(screen.getByRole("button", { name: /^Étude/ }));

    await waitFor(() =>
      expect(router.state.location.search).toBe("?tri=etude_numero&sens=asc"),
    );
    expect(lecturesDocuments(simulation).at(-1)).toContain("tri=etude_numero");
  });
});

describe("filtre par intervenant (ADM-01, MET-18)", () => {
  function simuler(documents: (url: string) => Response = pageDocuments, intervenants = INTERVENANTS_CONNUS) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes/intervenants", () => reponseJson(intervenants)],
      ["/api/v1/etudes", etudes],
      ["/api/v1/documents", documents],
    ]);
  }

  it("se combine à tous les autres filtres et nomme la personne choisie", async () => {
    const simulation = simuler();
    rendrePage(
      <DocumentsPage />,
      "/documents?etude=0421&type=RM&statut=signe&intervenant=101&recherche=mission",
    );

    await screen.findByText("document-1.pdf");
    // Type, étude et intervenant sont repliés : le bouton les compte, le statut reste dans la
    // barre.
    expect(screen.getByRole("button", { name: "Plus de filtres (3)" })).toBeDefined();
    expect(screen.getByRole("combobox", { name: "Statut" }).textContent).toContain("Signé");
    // L'URL ne porte que l'identifiant de contact ; le nom vient de HubSpot à l'affichage.
    const champ = await champReplie("Intervenant");
    await waitFor(() => expect(champ.value).toBe("Zoé Martin"));
    await waitFor(() =>
      expect((screen.getByRole("combobox", { name: "Étude" }) as HTMLInputElement).value).toBe(
        "0421 - Site vitrine",
      ),
    );
    const url = new URL(lecturesDocuments(simulation).at(-1) ?? "", "http://test");
    expect(url.searchParams.get("intervenant")).toBe("101");
    expect(url.searchParams.get("etude_numero")).toBe("0421");
    expect(url.searchParams.get("type")).toBe("RM");
    expect(url.searchParams.get("statut")).toBe("signe");
    expect(url.searchParams.get("recherche")).toBe("mission");
  });

  it("choisit un intervenant par son nom, le porte dans l'URL et revient en première page", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<DocumentsPage />, "/documents?statut=signe&offset=25");

    await screen.findByText("document-26.pdf");
    await chercher(await champReplie("Intervenant"), "adam", "Adam Durand");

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

  it("attend la liste des intervenants au lieu de dire qu'il n'y en a aucun", async () => {
    // HubSpot lent : la liste des intervenants n'arrive qu'à la demande du test.
    let repondre: (reponse: Response) => void = () => {};
    const lente = new Promise<Response>((resoudre) => {
      repondre = resoudre;
    });
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES_AVEC_RM)],
      ["/api/v1/etudes/intervenants", () => lente as unknown as Response],
      ["/api/v1/etudes", etudes],
      ["/api/v1/documents", pageDocuments],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    const champ = await champReplie("Intervenant");
    champ.focus();
    fireEvent.keyDown(champ, { key: "ArrowDown" });
    fireEvent.input(champ, { target: { value: "zo" } });
    expect(await screen.findByText("Recherche…")).toBeDefined();
    expect(screen.queryByText("Aucun intervenant connu.")).toBeNull();

    repondre(reponseJson(INTERVENANTS_CONNUS));
    expect(await screen.findByRole("option", { name: "Zoé Martin" })).toBeDefined();
  });

  it("garde visible un intervenant filtré absent de la liste des options", async () => {
    simuler();
    rendrePage(<DocumentsPage />, "/documents?intervenant=999");

    await screen.findByText("document-1.pdf");
    expect((await champReplie("Intervenant")).value).toBe("Contact HubSpot 999");
  });

  it("montre l'intervenant d'un document dans sa colonne, un tiret ailleurs", async () => {
    simuler(() =>
      liste([
        doc(1, { nom_fichier: "rm.pdf", type_code: "RM", hubspot_contact_id: "101" }),
        doc(2, { nom_fichier: "convention.pdf" }),
      ]),
    );
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("rm.pdf");
    // Masquée par défaut : la liste porte surtout des documents d'étude.
    expect(screen.queryByRole("columnheader", { name: "Intervenant" })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Colonnes" }));
    const caseIntervenant = await screen.findByRole("checkbox", { name: "Intervenant" });
    fireEvent.click(document.getElementById(caseIntervenant.getAttribute("aria-labelledby")!)!);

    expect(await screen.findByRole("columnheader", { name: "Intervenant" })).toBeDefined();
    await waitFor(() => expect(ligneDe("rm.pdf").getByText("Zoé Martin")).toBeDefined());
    expect(ligneDe("convention.pdf").getByText("non renseigné")).toBeDefined();
  });

  it("montre la colonne Intervenant dès qu'on filtre sur lui (R8)", async () => {
    simuler(() => liste([doc(1, { nom_fichier: "rm.pdf", hubspot_contact_id: "101" })]));
    rendrePage(<DocumentsPage />, "/documents?intervenant=101");

    expect(await screen.findByRole("columnheader", { name: "Intervenant" })).toBeDefined();
  });

  it("dit pourquoi la liste filtrée par intervenant est vide", async () => {
    simuler(() => liste([]));
    rendrePage(<DocumentsPage />, "/documents?intervenant=101");

    expect(await screen.findByText(/récapitulatifs de mission et leurs avenants/)).toBeDefined();
  });

  it("nomme l'intervenant avant de confirmer un changement de statut", async () => {
    simuler(() => liste([doc(1, { nom_fichier: "rm.pdf", hubspot_contact_id: "101" })]));
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demander("rm.pdf", "Marquer comme envoyé");
    expect(modale.getByText("Intervenant")).toBeDefined();
    expect(await modale.findByText("Zoé Martin")).toBeDefined();
  });
});

/* -- Gestes sur un document ------------------------------------------------------------ */

describe("suppression d'un document non signé (DATA-04)", () => {
  function documentsAvecSuppression(reponseDelete: () => Response, appels: string[] = []) {
    return (url: string, init?: RequestInit) => {
      if (init?.method === "DELETE") {
        appels.push(url);
        return reponseDelete();
      }
      return liste([doc(1, { supprimable: true }), doc(3, { statut: "signe", motif_non_supprimable: MOTIF_SIGNE })]);
    };
  }

  function simuler(reponseDelete: () => Response, appels: string[] = []) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", documentsAvecSuppression(reponseDelete, appels)],
    ]);
  }

  const demanderSuppression = () => demander("document-1.pdf", "Supprimer");

  it("ne permet « Supprimer » qu'à un document supprimable, dit pourquoi, et confirme avant", async () => {
    const appels: string[] = [];
    const simulation = simuler(() => new Response(null, { status: 204 }), appels);
    rendrePage(<DocumentsPage />, "/documents");

    await screen.findByText("document-1.pdf");
    const menuSigne = await menuDe("document-3.pdf");
    const supprimerSigne = menuSigne.getByRole("menuitem", { name: /Supprimer/ });
    expect(supprimerSigne.getAttribute("aria-disabled")).toBe("true");
    expect(supprimerSigne.textContent).toContain(MOTIF_SIGNE);
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());

    const modale = await demanderSuppression();
    expect(modale.getByText(/corbeille du Drive/)).toBeDefined();
    expect(appels).toEqual([]);

    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(appels).toHaveLength(1));
    expect(appels[0]).toContain("/api/v1/documents/1");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
    expect(await screen.findByText(/« document-1\.pdf » est supprimé/)).toBeDefined();
  });

  it("demande une seconde confirmation pour un avenant ou un RM envoyé (§15.38)", async () => {
    const appels: string[] = [];
    let premiere = true;
    simuler(() => {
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
    }, appels);
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    const quandMeme = await modale.findByRole("button", { name: "Supprimer quand même" });
    expect(modale.getByText(/sa référence est chez son destinataire/)).toBeDefined();
    expect(modale.queryByRole("alert")).toBeNull();
    fireEvent.click(quandMeme);

    await waitFor(() => expect(appels).toHaveLength(2));
    expect(appels[0]).not.toContain("confirmation");
    expect(appels[1]).toContain("confirmation=true");
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });

  it("retire « Supprimer quand même » sur un refus ferme après confirmation", async () => {
    let premiere = true;
    simuler(() => {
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
    });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demanderSuppression();
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));
    fireEvent.click(await modale.findByRole("button", { name: "Supprimer quand même" }));

    expect(await modale.findByText("Refus : conflict.")).toBeDefined();
    expect(modale.queryByRole("button", { name: "Supprimer quand même" })).toBeNull();
  });

  it("garde le dialogue ouvert sur un refus du serveur et relit la liste", async () => {
    const simulation = simuler(() =>
      reponseErreur("conflict", 409, { raison: "signature_en_cours" }),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demanderSuppression();
    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));

    expect(await modale.findByText("Refus : conflict.")).toBeDefined();
    expect(screen.getByRole("alertdialog")).toBeDefined();
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
  });
});

/** Un document par statut, chacun avec les transitions que le serveur déclare admissibles. */
const PAR_STATUT: Document[] = [
  doc(1, { statut: "brouillon", transitions_possibles: ["envoye"] }),
  doc(2, { statut: "envoye", transitions_possibles: ["signe"] }),
  doc(3, { statut: "signe", transitions_possibles: [] }),
];

interface AppelEcriture {
  url: string;
  corps: unknown;
}

function documentsAvecStatut(appels: AppelEcriture[], reponsePatch: () => Response) {
  return (url: string, init?: RequestInit) => {
    if (init?.method === "PATCH") {
      appels.push({ url, corps: JSON.parse(String(init.body)) });
      return reponsePatch();
    }
    return liste(PAR_STATUT);
  };
}

describe("changement de statut d'un document (DATA-03)", () => {
  it("ne propose que les transitions admissibles depuis le statut courant", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/documents", documentsAvecStatut([], () => reponseJson(doc(1)))],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const gestesStatut = async (nom: string) => {
      const menu = await menuDe(nom);
      const gestes = entreesActives(menu).filter(
        (texte) => texte.startsWith("Marquer") || texte.startsWith("Remettre"),
      );
      fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
      return gestes;
    };
    expect(await gestesStatut("document-1.pdf")).toEqual(["Marquer comme envoyé"]);
    expect(await gestesStatut("document-2.pdf")).toEqual(["Marquer comme signé"]);
    // État final : aucun geste de statut.
    expect(await gestesStatut("document-3.pdf")).toEqual([]);
  });

  it("demande confirmation, envoie le PATCH, annonce la réussite et relit la liste", async () => {
    const appels: AppelEcriture[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        documentsAvecStatut(appels, () =>
          reponseJson(doc(2, { statut: "signe", transitions_possibles: [] })),
        ),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    // « Annuler » ferme sans rien envoyer.
    const annulee = await demander("document-2.pdf", "Marquer comme signé");
    fireEvent.click(annulee.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());

    const modale = await demander("document-2.pdf", "Marquer comme signé");
    // Rien n'est envoyé avant la confirmation ; le passage à « Signé » est signalé.
    expect(modale.getByText(/signé par toutes les parties/)).toBeDefined();
    expect(appels).toEqual([]);

    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Marquer comme signé" }));

    await waitFor(() => expect(appels).toHaveLength(1));
    expect(appels[0]?.url).toContain("/api/v1/documents/2/statut");
    expect(appels[0]?.corps).toEqual({ statut: "signe" });

    const succes = await screen.findByText(/« document-2\.pdf » est passé au statut « Signé »/);
    expect(succes.closest("[role=status]")).not.toBeNull();
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await waitFor(() => expect(lecturesListe(simulation)).toBeGreaterThan(lecturesAvant));
  });

  it("affiche un 409 et propose de recharger la liste", async () => {
    const appels: AppelEcriture[] = [];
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

    const modale = await demander("document-1.pdf", "Marquer comme envoyé");
    fireEvent.click(modale.getByRole("button", { name: "Marquer comme envoyé" }));

    expect(await modale.findByText("Changement de statut refusé")).toBeDefined();
    expect(modale.getByText(/Refus : invalid_status_transition\./)).toBeDefined();
    // Confirmer à l'identique échouerait : le dialogue propose de recharger.
    expect(modale.queryByRole("button", { name: "Marquer comme envoyé" })).toBeNull();

    const lecturesAvant = lecturesListe(simulation);
    fireEvent.click(modale.getByRole("button", { name: "Recharger la liste" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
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
    // Dans le désordre : le dialogue les range par `ordre`.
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

  function routesSignature(
    documents: Document[],
    {
      apercu = () => reponseJson(APERCU),
      action = () => reponseJson(documents[0]),
      posts = [],
    }: { apercu?: () => Response; action?: () => Response; posts?: string[] } = {},
  ): Route[] {
    return [
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudes],
      ["/signature/apercu", apercu],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "POST") {
            posts.push(url);
            return action();
          }
          return liste(documents);
        },
      ],
    ];
  }

  it("ne propose que les actions servies par le serveur", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([
        doc(1, {
          transitions_possibles: [],
          signature: signature({ statut: "envoye", actions: ["annuler", "relancer"] }),
        }),
        doc(2, { transitions_possibles: [], signature: signature({ actions: [] }) }),
      ]),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const signatureDe = async (nom: string) => {
      const gestes = entreesActives(await menuDe(nom)).filter(
        (texte) => texte.includes("signat") || texte.includes("envoi"),
      );
      fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
      await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());
      return gestes;
    };
    expect(await signatureDe("document-1.pdf")).toEqual([
      "Relancer les signataires",
      "Annuler l'envoi en signature",
    ]);
    expect(await signatureDe("document-2.pdf")).toEqual([]);
  });

  it("confirme l'envoi avec les signataires dans l'ordre, puis l'envoie", async () => {
    const posts: string[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([doc(1, { transitions_possibles: [], signature: signature() })], { posts }),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demander("document-1.pdf", "Envoyer en signature");
    await modale.findByText("Paul Président · president@etic.example");
    const signataires = within(modale.getByRole("list", { name: "Signataires" }))
      .getAllByRole("listitem")
      .map((ligne) => ligne.textContent ?? "");
    expect(signataires[0]).toContain("1. Président");
    expect(signataires[1]).toContain("2. Signataire");
    expect(posts).toEqual([]);

    fireEvent.click(modale.getByRole("button", { name: "Envoyer" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(posts).toHaveLength(1);
    expect(posts[0]).toMatch(/\/api\/v1\/documents\/1\/signature$/);
    expect(await screen.findByText(/est envoyé en signature/)).toBeDefined();
  });

  it("montre le refus d'un signataire et verrouille l'envoi", async () => {
    const refus = "Aucun contact « Signataire » n'est associé à la transaction.";
    const posts: string[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([doc(1, { transitions_possibles: [], signature: signature() })], {
        posts,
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

    const modale = await demander("document-1.pdf", "Envoyer en signature");
    expect(await modale.findByText(refus)).toBeDefined();
    const envoyer = modale.getByRole("button", { name: "Envoyer" });
    expect(inactif(envoyer)).toBe(true);
    fireEvent.click(envoyer);
    expect(posts).toEqual([]);
  });

  it("nomme l'intervenant avant de confirmer une action de signature", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([
        doc(1, {
          nom_fichier: "rm.pdf",
          hubspot_contact_id: "101",
          transitions_possibles: [],
          signature: signature({ statut: "envoye", actions: ["relancer"] }),
        }),
      ]),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demander("rm.pdf", "Relancer les signataires");
    expect(modale.getByText("Intervenant")).toBeDefined();
    expect(await modale.findByText("Zoé Martin")).toBeDefined();
  });

  it("garde le dialogue ouvert sur un refus du serveur, son message affiché", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature(
        [
          doc(1, {
            transitions_possibles: [],
            signature: signature({ statut: "envoye", actions: ["annuler"] }),
          }),
        ],
        { action: () => reponseErreur("conflict", 409, { raison: "signature_terminee" }) },
      ),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await demander("document-1.pdf", "Annuler l'envoi en signature");
    fireEvent.click(modale.getByRole("button", { name: "Annuler l'envoi" }));

    expect(await modale.findByText("Refus : conflict.")).toBeDefined();
    expect(screen.getByRole("alertdialog")).toBeDefined();
  });

  it("résume la signature dans la ligne et la détaille dans le tiroir, PDF signé compris", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesSignature([
        doc(1, {
          transitions_possibles: [],
          signature: signature({
            statut: "refuse",
            statut_libelle: "Refusé",
            motif_fin: "Claire Client a refusé de signer.",
            lien_pdf_signe: "https://drive.google.com/open?id=signe",
            actions: [],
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
                statut: "signe",
                statut_libelle: "signé",
                horodatage: "2026-11-03T09:00:00Z",
              },
            ],
          }),
        }),
      ]),
    );
    rendrePage(<DocumentsPage />, "/documents?document=1");

    await screen.findByText("Signature : refusé");
    const tiroir = within(await screen.findByRole("dialog"));
    const signataires = tiroir
      .getAllByRole("listitem")
      .map((ligne) => ligne.textContent ?? "");
    expect(signataires[0]).toContain("1. Président");
    expect(signataires[0]).toContain("Signé");
    expect(signataires[0]).toContain("03 novembre 2026");
    expect(signataires[1]).toContain("Refusé");
    expect(tiroir.getByText("Claire Client a refusé de signer.")).toBeDefined();
    expect(tiroir.getByRole("link", { name: /PDF signé/ }).getAttribute("href")).toBe(
      "https://drive.google.com/open?id=signe",
    );
  });
});

/* -- Import : champs selon le type (MET-16, §5.3, MET-20) -------------------------------- */

describe("import : l'intervenant est demandé selon la famille du type (MET-16)", () => {
  it("ne demande pas d'intervenant pour un type qui n'en désigne aucun", async () => {
    const corps: FormData[] = [];
    simulerImport(corps, { types: TYPES_AVEC_RM });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Convention d'étude/);

    expect(modale.queryByRole("combobox", { name: /Intervenant de l'étude/ })).toBeNull();
    fireEvent.click(boutonImporter(modale));
    await waitFor(() => expect(corps).toHaveLength(1));
    // Pas même une valeur vide : un intervenant fourni ferait refuser l'import.
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("demande l'intervenant dès qu'un type de la famille intervenant est choisi, et l'envoie", async () => {
    const corps: FormData[] = [];
    simulerImport(corps, { types: TYPES_AVEC_RM });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Récapitulatif de mission/);

    // Le champ apparaît, et l'écran dit POURQUOI : c'est la famille du type.
    const champ = await modale.findByRole("combobox", { name: /Intervenant de l'étude/ });
    expect(modale.getByText(/Famille « Intervenant »/)).toBeDefined();
    expect(inactif(boutonImporter(modale))).toBe(true);

    await chercher(champ, "zo", "Zoé Martin");
    await waitFor(() => expect(inactif(boutonImporter(modale))).toBe(false));
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("hubspot_contact_id")).toBe("101");
    expect(corps[0]?.get("type_document_id")).toBe("3");
  });

  it("oublie l'intervenant choisi quand le type change", async () => {
    const corps: FormData[] = [];
    simulerImport(corps, { types: TYPES_AVEC_RM });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, /Récapitulatif de mission/);
    await chercher(
      await modale.findByRole("combobox", { name: /Intervenant de l'étude/ }),
      "zo",
      "Zoé Martin",
    );

    await choisirType(modale, /Convention d'étude/);
    expect(modale.queryByRole("combobox", { name: /Intervenant de l'étude/ })).toBeNull();

    // Revenu sur un RM, le champ repart sans personne : la précédente ne se rattache pas en
    // silence à un autre document.
    await choisirType(modale, /Récapitulatif de mission/);
    const champ = await modale.findByRole("combobox", { name: /Intervenant de l'étude/ });
    expect((champ as HTMLInputElement).value).toBe("");
    expect(inactif(boutonImporter(modale))).toBe(true);

    await choisirType(modale, /Convention d'étude/);
    fireEvent.click(boutonImporter(modale));
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("propose les intervenants sans leur nom quand HubSpot n'a pas répondu", async () => {
    simulerImport([], {
      types: TYPES_AVEC_RM,
      routes: [
        [
          "/api/v1/etudes/intervenants",
          () =>
            reponseJson({
              items: [{ hubspot_contact_id: "101", nom: null, nb_etudes: 1 }],
              sources_indisponibles: ["hubspot"],
            }),
        ],
      ],
    });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await choisirType(modale, /Récapitulatif de mission/);

    expect(await modale.findByText(/HubSpot n'a pas répondu/)).toBeDefined();
    await chercher(
      modale.getByRole("combobox", { name: /Intervenant de l'étude/ }),
      "",
      "Contact HubSpot 101",
    );
  });
});

/** Refus du serveur sur `hubspot_contact_id` : `422`, motif machine dans `errors[0].type`. */
function refusIntervenant(type: string) {
  return reponseErreur("validation_error", 422, {
    errors: [{ loc: ["body", "hubspot_contact_id"], msg: "Message technique du serveur.", type }],
  });
}

describe("import : chaque refus lié à l'intervenant se dit en langage métier", () => {
  async function importerEtLireLeRefus(reponsePost: () => Response, rm = true) {
    simulerImport([], { types: TYPES_AVEC_RM, reponsePost });
    rendrePage(<DocumentsPage />, "/documents");

    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, rm ? /Récapitulatif de mission/ : /Convention d'étude/);
    if (rm) {
      await chercher(
        await modale.findByRole("combobox", { name: /Intervenant de l'étude/ }),
        "zo",
        "Zoé Martin",
      );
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
      false,
    );
    expect(
      await modale.findByText("Ce type de document ne désigne pas d'intervenant"),
    ).toBeDefined();
    expect(modale.getByText(/récapitulatifs de mission et leurs avenants/)).toBeDefined();
  });

  it("renvoie vers HubSpot quand le contact n'intervient pas sur l'étude", async () => {
    const modale = await importerEtLireLeRefus(() => refusIntervenant("intervenant_hors_etude"));
    expect(
      await modale.findByText("Ce contact n'est pas intervenant de cette étude"),
    ).toBeDefined();
    expect(
      modale.getByText(/associez-le à la transaction avec le libellé « Intervenant.e »/),
    ).toBeDefined();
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
      false,
    );
    expect(await modale.findByText("Refus : external_service_unavailable.")).toBeDefined();
    expect(modale.queryByText(/Le dossier de l'intervenant/)).toBeNull();
  });

  it("laisse le bandeau d'erreur commun traiter un refus qui ne porte pas sur l'intervenant", async () => {
    const modale = await importerEtLireLeRefus(() =>
      reponseErreur("external_service_unavailable", 502, {
        service: "drive",
        service_libelle: "Google Drive",
      }),
    );
    expect(await modale.findByText("Refus : external_service_unavailable.")).toBeDefined();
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
    doc(40, {
      statut: "signe",
      nom_fichier: "0421_CE.pdf",
      types_avenant_acceptes: [{ id: 5, code: "AV", code_affiche: "AV", libelle: "Avenant" }],
    }),
    doc(41, {
      statut: "signe",
      nom_fichier: "0421_RM_Martin.pdf",
      type_document_id: 3,
      types_avenant_acceptes: [
        { id: 6, code: "ARM", code_affiche: "ARM", libelle: "Avenant de récapitulatif" },
      ],
    }),
    // Un avenant signé ne reçoit pas d'avenant : il n'est jamais proposé.
    doc(42, {
      statut: "signe",
      nom_fichier: "0421_AV1.pdf",
      type_document_id: 5,
      document_parent_id: 40,
    }),
  ];

  function simulerAvenant(corps: FormData[], reponsePost?: () => Response) {
    return simulerImport(corps, {
      types: [...TYPES_AVEC_RM, TYPE_AV, TYPE_ARM],
      reponsePost,
      documents: (url) => {
        const params = new URL(url, "http://test").searchParams;
        if (params.get("statut") === "signe" && params.get("etude") === "7") {
          return reponseJson({ items: SIGNES, total: SIGNES.length, limit: 200, offset: 0 });
        }
        return pageDocuments(url);
      },
    });
  }

  async function preparerAvenant(type: RegExp) {
    rendrePage(<DocumentsPage />, "/documents");
    const modale = await ouvrirImport();
    await remplirCommun(modale);
    await choisirType(modale, type);
    return modale;
  }

  async function choisirOrigine(modale: Modale, nom: string) {
    await choisir(modale.getByRole("combobox", { name: /Document d'origine/ }), nom);
  }

  it("demande le document d'origine parmi les documents signés du type complété", async () => {
    const corps: FormData[] = [];
    simulerAvenant(corps);
    const modale = await preparerAvenant(/^AV - Avenant$/);

    fireEvent.click(await modale.findByRole("combobox", { name: /Document d'origine/ }));
    await screen.findByRole("option", { name: "0421_CE.pdf" });
    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual([
      "0421_CE.pdf",
    ]);
    fireEvent.keyDown(screen.getByRole("listbox"), { key: "Escape" });
    expect(inactif(boutonImporter(modale))).toBe(true);

    await choisirOrigine(modale, "0421_CE.pdf");
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("document_parent_id")).toBe("40");
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("ne demande pas d'intervenant pour l'avenant d'un récapitulatif : il est repris", async () => {
    const corps: FormData[] = [];
    simulerAvenant(corps);
    const modale = await preparerAvenant(/Avenant de récapitulatif/);

    expect(modale.queryByRole("combobox", { name: /Intervenant de l'étude/ })).toBeNull();
    await choisirOrigine(modale, "0421_RM_Martin.pdf");
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("document_parent_id")).toBe("41");
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });

  it("n'envoie aucun document d'origine pour un type qui n'est pas un avenant", async () => {
    const corps: FormData[] = [];
    simulerAvenant(corps);
    const modale = await preparerAvenant(/Convention d'étude/);

    expect(modale.queryByRole("combobox", { name: /Document d'origine/ })).toBeNull();
    fireEvent.click(boutonImporter(modale));
    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.has("document_parent_id")).toBe(false);
  });

  it("affiche sur le champ le refus de validation du serveur, une seule fois", async () => {
    simulerAvenant([], () =>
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
    const modale = await preparerAvenant(/^AV - Avenant$/);
    await choisirOrigine(modale, "0421_CE.pdf");
    fireEvent.click(boutonImporter(modale));

    expect(
      await modale.findByText(
        "Un avenant de type « AV » ne complète pas un document de type « RM ».",
      ),
    ).toBeDefined();
    expect(modale.queryByText("Refus : validation_error.")).toBeNull();
  });

  it("affiche sur le champ le refus d'un document qui n'est pas signé", async () => {
    simulerAvenant([], () =>
      reponseErreur("conflict", 409, { raison: "document_parent_non_signe" }),
    );
    const modale = await preparerAvenant(/^AV - Avenant$/);
    await choisirOrigine(modale, "0421_CE.pdf");
    fireEvent.click(boutonImporter(modale));

    const refus = await modale.findByText("Refus : conflict.");
    expect(
      refus.closest("[data-slot=field]") ?? refus.closest("[data-slot=form-field]"),
    ).not.toBeNull();
  });
});

/* -- Documents de livrable (MET-20) ---------------------------------------------------- */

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
  const PVFR = doc(5, {
    nom_fichier: "pvfr.pdf",
    type_code: "PVFR",
    livrable: { id: "0000bbbb", numero: 2, nom: "Site" },
  });
  const ORPHELIN = doc(6, {
    nom_fichier: "orphelin.pdf",
    type_code: "PVFR",
    livrable: { id: "0000cccc", numero: null, nom: null },
  });

  function simuler(appels: AppelEcriture[] = [], corps: FormData[] = []) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson([...TYPES, TYPE_PVFR])],
      ["/json", jsonEtude],
      ["/api/v1/etudes", etudes],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "PATCH") {
            appels.push({ url, corps: JSON.parse(String(init.body)) });
            return reponseJson({
              ...ORPHELIN,
              livrable: { id: "0000aaaa", numero: 1, nom: "Maquettes" },
            });
          }
          if (init?.method === "POST") {
            corps.push(init.body as FormData);
            return reponseJson(PVFR, 201);
          }
          return liste([PVFR, ORPHELIN, doc(1)]);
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
      (await menuDe("document-1.pdf")).queryByRole("menuitem", {
        name: "Rattacher à un autre livrable",
      }),
    ).toBeNull();
  });

  it("rattache un PVFR à un autre livrable de son étude", async () => {
    const appels: AppelEcriture[] = [];
    simuler(appels);
    rendrePage(<DocumentsPage />, "/documents");

    fireEvent.click(
      (await menuDe("orphelin.pdf")).getByRole("menuitem", { name: "Rattacher à un autre livrable" }),
    );
    await screen.findByRole("dialog");
    const modale = dialogue();
    await choisir(modale.getByRole("combobox", { name: "Livrable" }), "L1 · Maquettes");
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
    await remplirCommun(modale);
    await choisirType(modale, /Procès-verbal de fin de recette/);

    const champ = await modale.findByRole("combobox", { name: /Livrable/ });
    expect(inactif(boutonImporter(modale))).toBe(true);
    await choisir(champ, "L2 · Site");
    fireEvent.click(boutonImporter(modale));

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]?.get("livrable_id")).toBe("0000bbbb");
    expect(corps[0]?.has("hubspot_contact_id")).toBe(false);
  });
});

/* -- Tiroir du document, export PDF, avenants ------------------------------------------ */

describe("tiroir du document", () => {
  function simuler(documents: Document[], routes: Route[] = []) {
    return simulerApi(MEMBRE_MANAGE, [
      ...routes,
      ["/types-document", () => reponseJson(TYPES)],
      ["/api/v1/etudes", etudes],
      ["/api/v1/documents", () => liste(documents)],
    ]);
  }

  it("s'ouvre d'un clic sur la ligne, porte le document dans l'URL et se ferme par Échap", async () => {
    simuler([doc(1), doc(2)]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?statut=brouillon");

    // Un clic ailleurs que sur le titre (ici, le type) ouvre le tiroir.
    await screen.findByText("document-2.pdf");
    fireEvent.click(ligneDe("document-2.pdf").getByText("CE"));
    await waitFor(() =>
      expect(router.state.location.search).toBe("?statut=brouillon&document=2"),
    );
    const tiroir = await screen.findByRole("dialog");
    expect(within(tiroir).getByRole("heading", { name: "document-2.pdf" })).toBeDefined();

    fireEvent.keyDown(tiroir, { key: "Escape" });
    await waitFor(() => expect(router.state.location.search).toBe("?statut=brouillon"));
  });

  it("s'ouvre au clavier par « Voir le détail » du menu de la ligne", async () => {
    simuler([doc(1)]);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    fireEvent.click((await menuDe("document-1.pdf")).getByRole("menuitem", { name: "Voir le détail" }));
    await waitFor(() => expect(router.state.location.search).toBe("?document=1"));
    expect(
      within(await screen.findByRole("dialog")).getByRole("heading", { name: "document-1.pdf" }),
    ).toBeDefined();
  });

  it("rouvre le même document depuis un lien, avec son étude, ses dates et son lien Drive", async () => {
    simuler([doc(1, { hubspot_contact_id: "101" })]);
    rendrePage(<DocumentsPage />, "/documents?document=1");

    const tiroir = within(await screen.findByRole("dialog"));
    expect(await tiroir.findByRole("heading", { name: "document-1.pdf" })).toBeDefined();
    expect(tiroir.getByRole("link", { name: "0421" }).getAttribute("href")).toBe("/etudes/7");
    expect(tiroir.getByRole("link", { name: /Ouvrir sur le Drive/ }).getAttribute("href")).toBe(
      "https://drive.google.com/open?id=drive-1",
    );
    expect(await tiroir.findByText("Zoé Martin")).toBeDefined();
    expect(tiroir.getByText("Référencé le")).toBeDefined();
  });

  it("garde le document ouvert quand un geste le fait sortir de la liste filtrée", async () => {
    let marque = false;
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "PATCH") {
            marque = true;
            return reponseJson(doc(1, { statut: "envoye", transitions_possibles: ["signe"] }));
          }
          const envoye = doc(1, { statut: "envoye", transitions_possibles: ["signe"] });
          if (url.includes("statut=brouillon")) return liste(marque ? [] : [doc(1)]);
          return liste([marque ? envoye : doc(1)]);
        },
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents?statut=brouillon&document=1");

    const tiroir = within(await screen.findByRole("dialog", { name: "document-1.pdf" }));
    fireEvent.click(await tiroir.findByRole("button", { name: "Marquer comme envoyé" }));
    const confirmation = within(await screen.findByRole("alertdialog"));
    fireEvent.click(confirmation.getByRole("button", { name: "Marquer comme envoyé" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    await screen.findByText("Aucun document pour ces filtres");
    // Le tiroir reste sur le document, à jour, au lieu de le dire introuvable.
    const apres = within(screen.getByRole("dialog", { name: "document-1.pdf" }));
    expect(await apres.findByText("Envoyé")).toBeDefined();
    expect(apres.queryByText("Ce document n'est pas dans la liste affichée")).toBeNull();
  });

  it("dit qu'un document du lien n'est pas dans la liste", async () => {
    simuler([doc(1)]);
    rendrePage(<DocumentsPage />, "/documents?document=404");

    const tiroir = within(await screen.findByRole("dialog"));
    expect(await tiroir.findByText("Ce document n'est pas dans la liste affichée")).toBeDefined();
  });

  it("met en avant l'envoi en signature d'un brouillon signable, et dit la différence avec « Marquer comme envoyé »", async () => {
    simuler([
      doc(1, {
        origine: "genere",
        signature: {
          statut: null,
          statut_libelle: null,
          signataires: [],
          motif_fin: null,
          lien_pdf_signe: null,
          actions: ["envoyer"],
        },
      }),
    ]);
    rendrePage(<DocumentsPage />, "/documents?document=1");

    const tiroir = within(await screen.findByRole("dialog"));
    const envoyer = await tiroir.findByRole("button", { name: "Envoyer en signature" });
    const marquer = tiroir.getByRole("button", { name: "Marquer comme envoyé" });
    // R1 : une seule action principale, l'autre en contour.
    expect(envoyer.className).toContain("bg-primary");
    expect(marquer.className).not.toContain("bg-primary");
    expect(tiroir.getByText(/sans signature électronique/)).toBeDefined();

    fireEvent.click(envoyer);
    expect(await screen.findByRole("alertdialog")).toBeDefined();
  });

  it("range le reste sous « Plus d'actions »", async () => {
    simuler([doc(1, { supprimable: true, origine: "genere", transitions_possibles: ["envoye"] })]);
    rendrePage(<DocumentsPage />, "/documents?document=1");

    const tiroir = within(await screen.findByRole("dialog"));
    fireEvent.click(await tiroir.findByRole("button", { name: "Plus d'actions" }));
    const menu = within(await screen.findByRole("menu"));
    expect(entreesActives(menu)).toEqual(["Exporter en PDF", "Renommer", "Supprimer"]);
  });

  it("liste les avenants du document et ouvre l'un d'eux", async () => {
    const origine = doc(40, { statut: "signe", nom_fichier: "0421_CE.pdf", transitions_possibles: [] });
    const avenant = doc(41, {
      nom_fichier: "0421_AV1.pdf",
      document_parent_id: 40,
      rang_avenant: 1,
    });
    simuler([origine, avenant]);
    const { router } = rendrePage(<DocumentsPage />, "/documents?document=40");

    const tiroir = within(await screen.findByRole("dialog"));
    fireEvent.click(await tiroir.findByRole("button", { name: "0421_AV1.pdf" }));
    await waitFor(() => expect(router.state.location.search).toBe("?document=41"));
    expect(
      await within(screen.getByRole("dialog")).findByRole("heading", { name: "0421_AV1.pdf" }),
    ).toBeDefined();
  });
});

describe("export en PDF (GEN-05)", () => {
  it("n'est proposé qu'aux documents générés, et annonce le PDF produit", async () => {
    const posts: string[] = [];
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "POST") {
            posts.push(url);
            return reponseJson(doc(1, { origine: "genere", lien_pdf: "https://drive.google.com/open?id=pdf-1" }));
          }
          return liste([doc(1, { origine: "genere" }), doc(2)]);
        },
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    const menuImporte = await menuDe("document-2.pdf");
    expect(menuImporte.queryByRole("menuitem", { name: "Exporter en PDF" })).toBeNull();
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("menu")).toBeNull());

    fireEvent.click((await menuDe("document-1.pdf")).getByRole("menuitem", { name: "Exporter en PDF" }));

    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatch(/\/api\/v1\/documents\/1\/pdf$/);
    expect(await screen.findByText(/Le PDF de « document-1\.pdf » est exporté/)).toBeDefined();
    const lien = screen.getByRole("link", { name: "Ouvrir le PDF (nouvel onglet)" });
    expect(lien.getAttribute("href")).toBe("https://drive.google.com/open?id=pdf-1");
    expect(lien.getAttribute("target")).toBe("_blank");
  });

  it("dit l'échec de l'export", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        (_url, init) =>
          init?.method === "POST"
            ? reponseErreur("external_service_unavailable", 502, { service: "drive" })
            : liste([doc(1, { origine: "genere" })]),
      ],
    ]);
    rendrePage(<DocumentsPage />, "/documents");

    fireEvent.click((await menuDe("document-1.pdf")).getByRole("menuitem", { name: "Exporter en PDF" }));
    expect(
      await screen.findByText(/L'export en PDF de « document-1\.pdf » a échoué/),
    ).toBeDefined();
  });
});

describe("avenants (§5.3)", () => {
  it("« Faire un … » mène à la génération de l'avenant, rattaché à son document", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        () =>
          liste([
            doc(40, {
              statut: "signe",
              transitions_possibles: [],
              types_avenant_possibles: [
                { id: 5, code: "AV", code_affiche: "CE AV", libelle: "Avenant à la convention d'étude" },
              ],
            }),
          ]),
      ],
    ]);
    const { router } = rendrePage(<DocumentsPage />, "/documents");

    fireEvent.click(
      (await menuDe("document-40.pdf")).getByRole("menuitem", {
        name: "Faire un avenant à la convention d'étude",
      }),
    );
    await waitFor(() =>
      expect(`${router.state.location.pathname}${router.state.location.search}`).toBe(
        "/etudes/7/documents/nouveau?avenant-de=40&type=5",
      ),
    );
  });
});

/* -- Renommage d'un document ------------------------------------------------------------ */

describe("renommage d'un document", () => {
  function simuler(appels: AppelEcriture[], reponsePatch: () => Response) {
    return simulerApi(MEMBRE_MANAGE, [
      ["/types-document", () => reponseJson(TYPES)],
      [
        "/api/v1/documents",
        (url, init) => {
          if (init?.method === "PATCH") {
            appels.push({ url, corps: JSON.parse(String(init.body)) });
            return reponsePatch();
          }
          return liste([doc(1, { nom_fichier: "av1 rm1.pdf" })]);
        },
      ],
    ]);
  }

  async function ouvrirRenommage() {
    fireEvent.click((await menuDe("av1 rm1.pdf")).getByRole("menuitem", { name: "Renommer" }));
    await screen.findByRole("dialog");
    const modale = dialogue();
    return { modale, champ: modale.getByRole("textbox", { name: /Nom/ }) as HTMLInputElement };
  }

  it("remplit le nom standard, envoie le PATCH et annonce le nouveau nom", async () => {
    const appels: AppelEcriture[] = [];
    simuler(appels, () =>
      reponseJson(doc(1, { nom_fichier: "0421 - CE - Convention d'étude.pdf" })),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const { modale, champ } = await ouvrirRenommage();
    expect(champ.value).toBe("av1 rm1.pdf");
    fireEvent.change(champ, { target: { value: " " } });
    expect(inactif(modale.getByRole("button", { name: "Renommer" }))).toBe(true);

    fireEvent.click(modale.getByRole("button", { name: "Nom standard" }));
    expect(champ.value).toBe("0421 - CE - Convention d'étude.pdf");
    fireEvent.click(modale.getByRole("button", { name: "Renommer" }));

    await waitFor(() => expect(appels).toHaveLength(1));
    expect(appels[0]?.url).toContain("/api/v1/documents/1/nom");
    expect(appels[0]?.corps).toEqual({ nom: "0421 - CE - Convention d'étude.pdf" });
    expect(
      await screen.findByText(
        /« av1 rm1\.pdf » est renommé « 0421 - CE - Convention d'étude\.pdf »/,
      ),
    ).toBeDefined();
  });

  it("affiche sous le champ le refus du serveur", async () => {
    simuler([], () =>
      reponseErreur("validation_error", 422, {
        errors: [{ loc: ["body", "nom"], type: "nom_vide", msg: "Saisissez un nom." }],
      }),
    );
    rendrePage(<DocumentsPage />, "/documents");

    const { modale, champ } = await ouvrirRenommage();
    fireEvent.change(champ, { target: { value: ".pdf" } });
    fireEvent.click(modale.getByRole("button", { name: "Renommer" }));

    expect(await modale.findByText("Saisissez un nom.")).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });
});
