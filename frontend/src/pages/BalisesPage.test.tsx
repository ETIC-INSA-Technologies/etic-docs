/**
 * Référentiel des balises — ADM-03, décision §15.15.
 *
 * L'écran où chaque Junior-Entreprise crée ses balises contre son propre portail : la liste,
 * filtrable dans l'URL, ne lit le portail que pour les provenances qu'elle emploie ; une balise
 * se crée et se modifie dans le tiroir partagé avec la page d'un type (`TiroirBalise`, dont le
 * formulaire est aussi éprouvé par `TypeDocumentPage.test.tsx`).
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BalisesPage } from "./BalisesPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";
import type { Balise, ProprieteHubSpot, SourcesBalises, TypeDocument } from "../types/api";

const DATE_SIGNATURE = {
  id: 1,
  cle: "date_signature",
  titre: "Signature du contrat",
  description: null,
  source: "dates.signature",
  format: "date",
  format_libelle: "Date",
  provenance: "transaction",
  source_libelle: "Date de signature",
  propriete_hubspot: null,
  intervenant: false,
  avenant: false,
  livrable: false,
  types_document_ids: [2, 1],
  created_at: "2026-10-01T10:00:00Z",
  updated_at: "2026-10-01T10:00:00Z",
} satisfies Balise;

const PRENOM_CLIENT = {
  ...DATE_SIGNATURE,
  id: 2,
  cle: "prenom_client",
  titre: "Prénom du client",
  source: "hubspot.client.firstname",
  format: "texte",
  format_libelle: "Texte",
  provenance: "client",
  source_libelle: "Client - propriété HubSpot « firstname »",
  propriete_hubspot: "firstname",
  types_document_ids: [],
} satisfies Balise;

const SOURCES = {
  provenances: [
    { cle: "transaction", libelle: "Transaction", hubspot: true },
    { cle: "client", libelle: "Client", hubspot: true },
    { cle: "phasage", libelle: "Phasage technique", hubspot: false },
  ],
  sources: [
    {
      chemin: "dates.signature",
      libelle: "Date de signature",
      provenance: "transaction",
      origine: "json",
      origine_libelle: "JSON d'étude",
      format_defaut: "date",
      formats_admis: ["date", "texte"],
      liste: false,
      intervenant: false,
      indexable: false,
      formats_admis_element: [],
      format_defaut_element: null,
    },
    {
      chemin: "client.nom_complet",
      libelle: "Prénom et nom",
      provenance: "client",
      origine: "hubspot",
      origine_libelle: "HubSpot",
      format_defaut: "texte",
      formats_admis: ["texte"],
      liste: false,
      intervenant: false,
      indexable: false,
      formats_admis_element: [],
      format_defaut_element: null,
    },
  ],
  formats_propriete: ["texte", "montant", "date"],
} satisfies SourcesBalises;

const PROPRIETES = [
  {
    nom: "firstname",
    libelle: "Prénom",
    groupe: "contactinformation",
    type: "string",
    format_conseille: "texte",
    liste_de_choix: false,
  },
] satisfies ProprieteHubSpot[];

const TYPES = [
  { id: 1, code: "CE", code_affiche: "CE", libelle: "Convention d'étude" },
  { id: 2, code: "AV", code_affiche: "AV", libelle: "Avenant" },
] as TypeDocument[];

type Routeur = (url: string, init?: RequestInit) => Response;

/** Routes de la page, la plus précise d'abord : `/api/v1/balises` préfixe les deux autres. */
function simuler({
  balises = [DATE_SIGNATURE, PRENOM_CLIENT],
  proprietes = () => reponseJson(PROPRIETES),
  ecriture = (_url, init) => reponseJson({ ...DATE_SIGNATURE, ...JSON.parse(String(init?.body)) }, 201),
}: {
  balises?: Balise[];
  proprietes?: Routeur;
  ecriture?: Routeur;
} = {}) {
  const corps: unknown[] = [];
  const simulation = simulerApi(MEMBRE_MANAGE, [
    ["/api/v1/balises/sources", () => reponseJson(SOURCES)],
    ["/api/v1/balises/proprietes-hubspot/", proprietes],
    ["/api/v1/types-document", () => reponseJson(TYPES)],
    [
      "/api/v1/balises",
      (url, init) => {
        const methode = init?.method ?? "GET";
        if (methode === "GET") return reponseJson(balises);
        if (methode === "DELETE") return new Response(null, { status: 204 });
        corps.push(JSON.parse(String(init?.body)));
        return ecriture(url, init);
      },
    ],
  ]);
  return { ...simulation, corps };
}

/** Le tableau des balises. */
async function tableau() {
  return within(await screen.findByRole("table"));
}

/** La ligne d'une balise, une fois la liste chargée. */
async function ligne(cle: string) {
  const table = await tableau();
  return within((await table.findByText(`{{${cle}}}`)).closest("tr")!);
}

/** Appuie comme un pointeur : les options des listes de la bibliothèque l'attendent. */
function appuyer(element: HTMLElement) {
  fireEvent.pointerDown(element);
  fireEvent.mouseDown(element);
  fireEvent.pointerUp(element);
  fireEvent.mouseUp(element);
  fireEvent.click(element);
}

/** Choisit une option d'un filtre (`Select`) : ouvrir, puis appuyer sur l'option. */
async function choisir(liste: HTMLElement, option: string | RegExp) {
  fireEvent.click(liste);
  appuyer(await screen.findByRole("option", { name: option }));
  await waitFor(() => expect(screen.queryByRole("listbox")).toBeNull());
}

describe("liste des balises", () => {
  it("montre titre, clé, provenance, format et types, ceux-ci en liens vers leur page", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");

    const signature = await ligne("date_signature");
    expect(signature.getByRole("link", { name: "Signature du contrat" })).toBeDefined();
    expect(signature.getByText("Transaction")).toBeDefined();
    // La provenance seule : la donnée se lit dans le tiroir.
    expect(signature.queryByText("Date de signature")).toBeNull();
    expect(signature.getByText("Date")).toBeDefined();
    // Codes triés, résolus depuis le référentiel des types, chacun un lien vers son type.
    await waitFor(() =>
      expect(signature.getAllByRole("link", { name: /^(AV|CE)$/ }).map((e) => e.textContent)).toEqual([
        "AV",
        "CE",
      ]),
    );
    expect(signature.getByRole("link", { name: "CE" }).getAttribute("href")).toBe(
      "/types-document/1",
    );

    // Aucun type ne l'emploie : elle ne remplit rien, la ligne le dit d'un tiret.
    const client = await ligne("prenom_client");
    expect(client.getByText("non renseigné")).toBeDefined();
    expect(client.queryByText(/propriété HubSpot/)).toBeNull();
  });

  it("isole les balises qu'aucun type n'emploie, par un filtre de l'URL", async () => {
    simuler();
    const { router } = rendrePage(<BalisesPage />, "/balises");
    await ligne("date_signature");

    await choisir(screen.getByRole("combobox", { name: "Emploi" }), "Employées par aucun type");

    await waitFor(() => expect(screen.queryByText("{{date_signature}}")).toBeNull());
    expect((await tableau()).getByText("{{prenom_client}}")).toBeDefined();
    expect(router.state.location.search).toContain("emploi=aucun");
  });

  it("cherche la propriété par son libellé HubSpot, lu une fois par provenance employée", async () => {
    const simulation = simuler();
    rendrePage(<BalisesPage />, "/balises");

    const client = await ligne("prenom_client");
    expect(client.getByText("Client")).toBeDefined();
    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.url.includes("proprietes-hubspot"))).toBe(true),
    );
    // Seule la provenance d'une propriété du portail est lue — pas « transaction ».
    const lectures = simulation.appels.filter((appel) => appel.url.includes("proprietes-hubspot"));
    expect(lectures.map((appel) => appel.url.split("/").pop())).toEqual(["client"]);

    // La recherche porte aussi sur la donnée, que la ligne tait.
    fireEvent.change(screen.getByLabelText("Rechercher une balise"), {
      target: { value: "prénom" },
    });
    await waitFor(() => expect(screen.queryByText("{{date_signature}}")).toBeNull());
    expect((await tableau()).getByText("{{prenom_client}}")).toBeDefined();
  });

  it("garde la liste, sans alerte, quand HubSpot ne répond pas", async () => {
    const simulation = simuler({
      proprietes: () => reponseErreur("external_service_unavailable", 502, { service: "hubspot" }),
    });
    rendrePage(<BalisesPage />, "/balises");

    const client = await ligne("prenom_client");
    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.url.includes("proprietes-hubspot"))).toBe(true),
    );
    expect(client.getByText("Client")).toBeDefined();
    expect(screen.queryByText("HubSpot ne répond pas.")).toBeNull();
  });

  it("filtre par clé, nom interne et provenance, et le dit quand rien ne correspond", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");
    await ligne("date_signature");

    // La recherche est recopiée dans l'URL après une pause de frappe, comme sur toute liste.
    const recherche = screen.getByLabelText("Rechercher une balise");
    fireEvent.change(recherche, { target: { value: "firstname" } });
    await waitFor(() => expect(screen.queryByText("{{date_signature}}")).toBeNull());
    expect((await tableau()).getByText("{{prenom_client}}")).toBeDefined();

    fireEvent.change(recherche, { target: { value: "" } });
    await choisir(screen.getByRole("combobox", { name: "Provenance" }), "Transaction");
    expect(await screen.findByText("{{date_signature}}")).toBeDefined();
    await waitFor(() => expect(screen.queryByText("{{prenom_client}}")).toBeNull());

    fireEvent.change(recherche, { target: { value: "introuvable" } });
    expect(await screen.findByText("Aucune balise ne correspond")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser les filtres" }));
    expect((await tableau()).getByText("{{prenom_client}}")).toBeDefined();
  });

  it("propose de créer la première balise quand il n'y en a aucune", async () => {
    simuler({ balises: [] });
    rendrePage(<BalisesPage />, "/balises");

    expect(await screen.findByText("Aucune balise")).toBeDefined();
    // Un seul bouton, celui de l'état vide.
    expect(screen.getAllByRole("button", { name: "Nouvelle balise" })).toHaveLength(1);
  });

  it("ouvre la balise d'un clic sur la ligne, pas d'un clic sur son menu", async () => {
    simuler();
    const { router } = rendrePage(<BalisesPage />, "/balises");

    fireEvent.click(await screen.findByRole("button", { name: "Actions pour {{date_signature}}" }));
    expect(await screen.findByRole("menuitem", { name: "Modifier" })).toBeDefined();
    expect(screen.queryByRole("dialog", { name: /Balise/ })).toBeNull();
    fireEvent.keyDown(screen.getByRole("menu"), { key: "Escape" });

    // Le titre de la ligne est un lien vers le tiroir.
    const lien = (await ligne("date_signature")).getByRole("link", {
      name: "Signature du contrat",
    });
    expect(lien.getAttribute("href")).toBe("/balises?balise=1");
    fireEvent.click(lien);

    const tiroir = within(await screen.findByRole("dialog", { name: "Signature du contrat" }));
    expect(router.state.location.search).toBe("?balise=1");
    const titre = await tiroir.findByLabelText<HTMLInputElement>(/^Titre/);
    expect(titre.value).toBe("Signature du contrat");
    expect(tiroir.getByLabelText<HTMLInputElement>(/^Clé/).value).toBe("date_signature");
    // Le focus va au premier champ, pas à la croix.
    await waitFor(() => expect(document.activeElement).toBe(titre));
    // Sans titre de section partiel.
    expect(tiroir.queryByText("Clé et description")).toBeNull();
    // Les types se lisent aussi dans le tiroir : la liste les tait au téléphone.
    expect(await tiroir.findByRole("link", { name: "CE" })).toBeDefined();
  });

  it("tait au téléphone le format et les types, qui restent dans le tiroir", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");

    const table = await tableau();
    for (const colonne of ["Format", "Types"]) {
      expect(table.getByRole("columnheader", { name: colonne }).className).toContain(
        "max-sm:hidden",
      );
    }
    expect(table.getByRole("columnheader", { name: "Provenance" }).className).not.toContain(
      "max-sm:hidden",
    );
  });

  it("nomme les types dont la balise sera retirée avant de la supprimer", async () => {
    const simulation = simuler();
    rendrePage(<BalisesPage />, "/balises");
    await (await ligne("date_signature")).findByRole("link", { name: "CE" });

    fireEvent.click(screen.getByRole("button", { name: "Actions pour {{date_signature}}" }));
    appuyer(await screen.findByRole("menuitem", { name: "Supprimer" }));
    const confirmation = within(await screen.findByRole("alertdialog"));
    expect(confirmation.getByText(/Elle sera retirée de AV, CE\./)).toBeDefined();

    fireEvent.click(confirmation.getByRole("button", { name: "Supprimer" }));
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "DELETE" && appel.url.endsWith("/api/v1/balises/1"),
        ),
      ).toBe(true),
    );
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
  });
});

describe("tiroir d'une balise", () => {
  it("crée une balise depuis « Nouvelle balise », à son adresse", async () => {
    const { corps } = simuler();
    const { router } = rendrePage(<BalisesPage />, "/balises");

    fireEvent.click(await screen.findByRole("button", { name: "Nouvelle balise" }));
    const tiroir = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
    expect(router.state.location.search).toBe("?balise=nouvelle");
    const titre = await tiroir.findByLabelText<HTMLInputElement>(/^Titre/);
    const cle = tiroir.getByLabelText<HTMLInputElement>(/^Clé/);
    // Ni une clé qui existe déjà en texte indicatif, ni le focus sur la croix.
    expect(cle.placeholder).toBe("");
    await waitFor(() => expect(document.activeElement).toBe(titre));
    fireEvent.change(cle, {
      target: { value: "{{date_contrat}}" },
    });
    await choisir(tiroir.getByRole("combobox", { name: /^Provenance/ }), "Transaction");
    fireEvent.input(tiroir.getByRole("combobox", { name: /^Donnée/ }), {
      target: { value: "signature" },
      inputType: "insertText",
    });
    fireEvent.click(await screen.findByRole("option", { name: "Date de signature" }));
    // Sans titre, rien ne part.
    const creer = tiroir.getByRole("button", { name: "Créer" });
    expect(creer.getAttribute("aria-disabled") ?? String(creer.hasAttribute("disabled"))).toBe(
      "true",
    );
    fireEvent.change(titre, { target: { value: " Date du contrat " } });
    fireEvent.click(creer);

    await waitFor(() => expect(corps).toHaveLength(1));
    expect(corps[0]).toMatchObject({
      cle: "date_contrat",
      titre: "Date du contrat",
      source: "dates.signature",
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("dit introuvable une balise inconnue de l'adresse, et la ferme en gardant les filtres", async () => {
    simuler();
    const { router } = rendrePage(<BalisesPage />, "/balises?provenance=transaction&balise=999");

    const tiroir = within(await screen.findByRole("dialog", { name: "Balise introuvable" }));
    expect(tiroir.queryByLabelText(/^Clé/)).toBeNull();
    fireEvent.click(tiroir.getByRole("button", { name: "Fermer" }));

    await waitFor(() => expect(router.state.location.search).toBe("?provenance=transaction"));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("affiche dans le tiroir le refus de la faire passer à l'intervenant (409), sans code", async () => {
    simuler({
      ecriture: () =>
        reponseErreur("conflict", 409, { raison: "balise_employee_hors_famille", types: ["CE"] }),
    });
    rendrePage(<BalisesPage />, "/balises?balise=1");

    const tiroir = within(await screen.findByRole("dialog", { name: "Signature du contrat" }));
    fireEvent.change(await tiroir.findByLabelText("Description"), { target: { value: "Date" } });
    fireEvent.click(tiroir.getByRole("button", { name: "Enregistrer" }));

    expect(await tiroir.findByText("Refus : conflict.")).toBeDefined();
    expect(tiroir.getByLabelText(/^Clé/).getAttribute("aria-invalid")).toBeNull();
  });

  it("retient la navigation qui perdrait la saisie du tiroir", async () => {
    simuler();
    const { router } = rendrePage(<BalisesPage />, "/balises?balise=1");

    const tiroir = within(await screen.findByRole("dialog", { name: "Signature du contrat" }));
    fireEvent.change(await tiroir.findByLabelText("Description"), {
      target: { value: "Brouillon" },
    });
    await act(() => router.navigate("/types-document"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    expect(dialogue.getByText(/La balise n'est pas enregistrée/)).toBeDefined();
    fireEvent.click(dialogue.getByRole("button", { name: "Rester sur la page" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/balises");
  });
});
