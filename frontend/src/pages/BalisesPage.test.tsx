/**
 * Référentiel des balises — ADM-03, décision §15.15.
 *
 * L'écran où chaque Junior-Entreprise crée ses balises contre son propre portail : la source
 * se choisit en deux temps (provenance, puis donnée), le format la suit, les refus du serveur
 * s'affichent sous le champ qu'ils visent. La liste ne lit le portail que pour les provenances
 * qu'elle emploie.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BalisesPage } from "./BalisesPage";
import { ModaleBalise } from "../components/balises/ModaleBalise";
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
  source: "hubspot.client.firstname",
  format: "texte",
  format_libelle: "Texte",
  provenance: "client",
  source_libelle: "Client — propriété HubSpot « firstname »",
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
    {
      chemin: "phases[].prix_phase",
      libelle: "Prix de la phase (toutes les lignes)",
      provenance: "phasage",
      origine: "phasage",
      origine_libelle: "Phasage technique",
      format_defaut: "liste",
      formats_admis: ["liste"],
      liste: true,
      intervenant: false,
      indexable: true,
      formats_admis_element: ["texte", "montant"],
      format_defaut_element: "montant",
    },
  ],
  formats_propriete: ["texte", "montant", "date"],
} satisfies SourcesBalises;

const PROPRIETES = [
  {
    nom: "date_de_naissance",
    libelle: "Date de naissance",
    groupe: "contactinformation",
    type: "date",
    format_conseille: "date",
    liste_de_choix: false,
  },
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
  { id: 1, code: "CE", libelle: "Convention d'étude" },
  { id: 2, code: "AV", libelle: "Avenant" },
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

function refusChampCle(): Response {
  return reponseErreur("validation_error", 422, {
    errors: [
      {
        loc: ["body", "cle"],
        type: "cle_deja_prise",
        msg: "Une balise porte déjà la clé « date_signature ».",
      },
    ],
  });
}

async function ouvrirCreation() {
  fireEvent.click(await screen.findByRole("button", { name: "Nouvelle balise" }));
  const modale = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
  await modale.findByLabelText("Clé");
  return modale;
}

/** La liste elle-même : une balise employée par aucun type est aussi nommée en tête de page. */
async function dansLaListe() {
  return within(await screen.findByRole("table"));
}

describe("liste des balises", () => {
  it("montre clé, donnée, format et types", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");

    const ligne = (await screen.findByText("{{date_signature}}")).closest("tr")!;
    expect(within(ligne).getByText("Transaction")).toBeDefined();
    expect(within(ligne).getByText("Date de signature")).toBeDefined();
    expect(within(ligne).getByText("Date")).toBeDefined();
    // Codes triés, résolus depuis le référentiel des types.
    await waitFor(() =>
      expect(within(ligne).getAllByText(/^(AV|CE)$/).map((e) => e.textContent)).toEqual(["AV", "CE"]),
    );

    const autre = (await dansLaListe()).getByText("{{prenom_client}}").closest("tr")!;
    // Aucun type ne l'emploie : elle ne remplit rien. La liste la garde, sans code de type, et la
    // nomme en tête de page, avec de quoi la supprimer.
    expect(within(autre).getByText("—")).toBeDefined();
    const bandeau = within(
      screen.getByRole("heading", { name: "Employées par aucun type (1)" }).closest("section")!,
    );
    expect(bandeau.getByText("{{prenom_client}}")).toBeDefined();
    expect(bandeau.queryByText("{{date_signature}}")).toBeNull();
    fireEvent.click(bandeau.getByRole("button", { name: "Supprimer" }));
    expect(await screen.findByRole("dialog")).toBeDefined();
    expect(within(autre).queryByText(/propriété HubSpot/)).toBeNull();
  });

  it("nomme la propriété par son libellé HubSpot, lu une fois par provenance employée", async () => {
    const simulation = simuler();
    rendrePage(<BalisesPage />, "/balises");

    const ligne = (await dansLaListe()).getByText("{{prenom_client}}").closest("tr")!;
    expect(await within(ligne).findByText("Prénom")).toBeDefined();
    // Seule la provenance d'une propriété du portail est lue — pas « transaction ».
    const lectures = simulation.appels.filter((appel) => appel.url.includes("proprietes-hubspot"));
    expect(lectures.map((appel) => appel.url.split("/").pop())).toEqual(["client"]);

    // La modale reprend la même lecture, sans la refaire.
    fireEvent.click(ligne);
    const modale = within(await screen.findByRole("dialog"));
    await modale.findByRole("button", { name: "Donnée : Prénom (firstname)" });
    fireEvent.click(modale.getByRole("button", { name: "Annuler" }));
    expect(simulation.appels.filter((appel) => appel.url.includes("proprietes-hubspot"))).toHaveLength(1);

    // La recherche porte sur ce que la ligne affiche.
    fireEvent.change(screen.getByLabelText("Rechercher"), { target: { value: "prénom" } });
    await waitFor(() => expect(screen.queryByText("{{date_signature}}")).toBeNull());
    expect((await dansLaListe()).getByText("{{prenom_client}}")).toBeDefined();
  });

  it("garde le nom interne, sans alerte, quand HubSpot ne répond pas", async () => {
    const simulation = simuler({
      proprietes: () => reponseErreur("external_service_unavailable", 502, { service: "hubspot" }),
    });
    rendrePage(<BalisesPage />, "/balises");

    const ligne = (await dansLaListe()).getByText("{{prenom_client}}").closest("tr")!;
    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.url.includes("proprietes-hubspot"))).toBe(true),
    );
    expect(within(ligne).getByText("firstname")).toBeDefined();
    expect(screen.queryByText("HubSpot ne répond pas.")).toBeNull();
  });

  it("filtre par clé, nom interne et provenance, et le dit quand rien ne correspond", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");
    await screen.findByText("{{date_signature}}");

    // La recherche est recopiée dans l'URL après une pause de frappe, comme sur toute liste.
    const recherche = screen.getByLabelText("Rechercher");
    fireEvent.change(recherche, { target: { value: "firstname" } });
    await waitFor(() => expect(screen.queryByText("{{date_signature}}")).toBeNull());
    expect((await dansLaListe()).getByText("{{prenom_client}}")).toBeDefined();

    fireEvent.change(recherche, { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Provenance"), { target: { value: "transaction" } });
    expect(await screen.findByText("{{date_signature}}")).toBeDefined();
    expect((await dansLaListe()).queryByText("{{prenom_client}}")).toBeNull();

    fireEvent.change(recherche, { target: { value: "introuvable" } });
    expect(await screen.findByText("Aucune balise ne correspond")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser" }));
    expect((await dansLaListe()).getByText("{{prenom_client}}")).toBeDefined();
  });

  it("propose de créer la première balise quand il n'y en a aucune", async () => {
    simuler({ balises: [] });
    rendrePage(<BalisesPage />, "/balises");

    expect(await screen.findByText("Aucune balise")).toBeDefined();
    expect(screen.getAllByRole("button", { name: "Nouvelle balise" })).toHaveLength(2);
  });

  it("ouvre la balise d'un clic sur la ligne, pas d'un clic sur son menu", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");

    fireEvent.click(await screen.findByRole("button", { name: "Actions sur la balise date_signature" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByRole("menuitem", { name: "Modifier" })).toBeDefined();

    fireEvent.click(screen.getByText("{{date_signature}}").closest("tr")!);
    const modale = within(await screen.findByRole("dialog", { name: "Balise {{date_signature}}" }));
    expect((await modale.findByLabelText("Clé") as HTMLInputElement).value).toBe("date_signature");
    expect((modale.getByLabelText("Provenance") as HTMLSelectElement).value).toBe("transaction");
    // La donnée retenue est nommée, liste repliée ; le bouton la rouvre sur elle.
    const donnee = modale.getByRole("button", { name: "Donnée : Date de signature" });
    expect(donnee.getAttribute("aria-expanded")).toBe("false");
    expect(modale.queryByRole("listbox")).toBeNull();
    fireEvent.click(donnee);
    const choisie = within(modale.getByRole("listbox", { name: "Donnée" })).getByRole("option", {
      selected: true,
    });
    expect(choisie.textContent).toBe("Date de signature");
  });

  it("nomme les types dont la balise sera retirée avant de la supprimer", async () => {
    const simulation = simuler();
    rendrePage(<BalisesPage />, "/balises");
    await screen.findByText("CE");

    fireEvent.click(screen.getByRole("button", { name: "Actions sur la balise date_signature" }));
    fireEvent.click(screen.getByRole("menuitem", { name: "Supprimer" }));
    const modale = within(screen.getByRole("dialog", { name: "Supprimer la balise" }));
    expect(modale.getByText(/Elle sera retirée de AV, CE\./)).toBeDefined();

    fireEvent.click(modale.getByRole("button", { name: "Supprimer" }));
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "DELETE" && appel.url.endsWith("/api/v1/balises/1"),
        ),
      ).toBe(true),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });
});

describe("création d'une balise", () => {
  it("rend le focus au bouton qui a ouvert la modale quand elle se ferme", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");
    const ouvrir = await screen.findByRole("button", { name: "Nouvelle balise" });
    ouvrir.focus();
    fireEvent.click(ouvrir);
    const modale = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
    expect(document.activeElement).not.toBe(ouvrir);

    fireEvent.click(modale.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(ouvrir);

    // Ouverte depuis un menu : le focus revient à son bouton, l'élément de menu a disparu.
    const menu = screen.getByRole("button", { name: "Actions sur la balise date_signature" });
    fireEvent.click(menu);
    fireEvent.click(screen.getByRole("menuitem", { name: "Modifier" }));
    fireEvent.click(
      within(await screen.findByRole("dialog")).getByRole("button", { name: "Annuler" }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(menu);
  });

  it("crée une balise sur une propriété du portail, au format qu'elle conseille", async () => {
    const simulation = simuler();
    rendrePage(<BalisesPage />, "/balises");
    const modale = await ouvrirCreation();
    const creer = modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement;
    expect(creer.disabled).toBe(true);

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "{{naissance_client}}" } });
    fireEvent.change(modale.getByLabelText("Provenance"), { target: { value: "client" } });
    const liste = within(modale.getByRole("listbox", { name: "Donnée" }));
    // Données préparées de la provenance, puis propriétés du portail.
    expect(liste.getByRole("option", { name: "Prénom et nom" })).toBeDefined();
    await liste.findByRole("option", { name: /firstname/ });

    fireEvent.change(modale.getByRole("searchbox", { name: "Donnée" }), { target: { value: "naiss" } });
    expect(liste.queryByRole("option", { name: /firstname/ })).toBeNull();
    fireEvent.click(liste.getByRole("option", { name: /date_de_naissance/ }));

    expect((modale.getByLabelText("Format") as HTMLSelectElement).value).toBe("date");
    expect(creer.disabled).toBe(false);
    fireEvent.click(creer);

    await waitFor(() => expect(simulation.corps).toHaveLength(1));
    expect(simulation.corps[0]).toEqual({
      cle: "naissance_client",
      description: null,
      source: "hubspot.client.date_de_naissance",
      format: "date",
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("replie la liste sur la donnée choisie, la rouvre d'un clic et la referme sur Échap", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");
    const modale = await ouvrirCreation();

    fireEvent.change(modale.getByLabelText("Provenance"), { target: { value: "client" } });
    await modale.findByRole("option", { name: /date_de_naissance/ });
    fireEvent.click(modale.getByRole("option", { name: /date_de_naissance/ }));

    expect(modale.queryByRole("listbox")).toBeNull();
    const donnee = modale.getByRole("button", { name: /^Donnée : / });
    expect(donnee.textContent).toContain("date_de_naissance");
    expect(document.activeElement).toBe(donnee);

    fireEvent.click(donnee);
    const recherche = modale.getByRole("searchbox", { name: "Rechercher une autre donnée" });
    expect(document.activeElement).toBe(recherche);
    const liste = within(modale.getByRole("listbox", { name: "Donnée" }));
    expect(liste.getByRole("option", { selected: true }).textContent).toContain("date_de_naissance");

    fireEvent.keyDown(recherche, { key: "Escape" });
    expect(modale.queryByRole("listbox")).toBeNull();
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("replie un groupe de données d'un clic sur son titre, que la recherche rouvre", async () => {
    simuler();
    rendrePage(<BalisesPage />, "/balises");
    const modale = await ouvrirCreation();

    fireEvent.change(modale.getByLabelText("Provenance"), { target: { value: "client" } });
    await modale.findByRole("option", { name: /firstname/ });
    const preparees = modale.getByRole("button", { name: /^Données préparées/ });
    expect(preparees.getAttribute("aria-expanded")).toBe("true");

    fireEvent.click(preparees);
    expect(preparees.getAttribute("aria-expanded")).toBe("false");
    expect(modale.queryByRole("option", { name: "Prénom et nom" })).toBeNull();
    expect(modale.getByRole("option", { name: /firstname/ })).toBeDefined();

    fireEvent.change(modale.getByRole("searchbox", { name: "Donnée" }), { target: { value: "nom" } });
    expect(modale.getByRole("option", { name: "Prénom et nom" })).toBeDefined();
  });

  it("compose le rang d'une donnée de liste et prend le format d'un élément", async () => {
    // Aucune propriété du portail dans la liste : rien ne lit HubSpot avant la modale.
    const simulation = simuler({ balises: [DATE_SIGNATURE] });
    rendrePage(<BalisesPage />, "/balises");
    const modale = await ouvrirCreation();

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "prix_phase_2" } });
    fireEvent.change(modale.getByLabelText("Provenance"), { target: { value: "phasage" } });
    fireEvent.click(modale.getByRole("option", { name: "Prix de la phase (toutes les lignes)" }));
    expect((modale.getByLabelText("Format") as HTMLSelectElement).value).toBe("liste");

    fireEvent.change(modale.getByLabelText("Rang"), { target: { value: "2" } });
    expect((modale.getByLabelText("Format") as HTMLSelectElement).value).toBe("montant");
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    await waitFor(() => expect(simulation.corps).toHaveLength(1));
    expect(simulation.corps[0]).toMatchObject({ source: "phases[2].prix_phase", format: "montant" });
    // Une provenance qui n'est pas un objet HubSpot ne lit pas le portail.
    expect(simulation.appels.some((appel) => appel.url.includes("proprietes-hubspot"))).toBe(false);
  });

  it("laisse saisir le nom interne quand HubSpot ne répond pas", async () => {
    const simulation = simuler({
      proprietes: () => reponseErreur("external_service_unavailable", 502, { service: "hubspot" }),
    });
    rendrePage(<BalisesPage />, "/balises");
    const modale = await ouvrirCreation();

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "code_client" } });
    fireEvent.change(modale.getByLabelText("Provenance"), { target: { value: "client" } });
    expect(await modale.findByText("HubSpot ne répond pas.")).toBeDefined();
    // Les données préparées restent proposées.
    expect(modale.getByRole("option", { name: "Prénom et nom" })).toBeDefined();

    fireEvent.change(modale.getByLabelText("Nom interne de la propriété"), {
      target: { value: "code_client_erp" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    await waitFor(() => expect(simulation.corps).toHaveLength(1));
    expect(simulation.corps[0]).toMatchObject({ source: "hubspot.client.code_client_erp" });
  });

  it("affiche le refus du serveur sous la clé", async () => {
    simuler({ ecriture: refusChampCle });
    rendrePage(<BalisesPage />, "/balises");
    const modale = await ouvrirCreation();

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "date_signature" } });
    fireEvent.change(modale.getByLabelText("Provenance"), { target: { value: "transaction" } });
    fireEvent.click(modale.getByRole("option", { name: "Date de signature" }));
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    const refus = await modale.findByText("Une balise porte déjà la clé « date_signature ».");
    expect(refus.getAttribute("role")).toBe("alert");
    expect(modale.getByLabelText("Clé").getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByRole("dialog")).toBeDefined();
  });
});

describe("modification d'une balise", () => {
  it("affiche en bandeau le refus de la faire passer à l'intervenant (409)", async () => {
    simuler({
      ecriture: () =>
        reponseErreur("conflict", 409, { raison: "balise_employee_hors_famille", types: ["CE"] }),
    });
    rendrePage(<BalisesPage />, "/balises");

    fireEvent.click((await screen.findByText("{{date_signature}}")).closest("tr")!);
    const modale = within(await screen.findByRole("dialog"));
    await modale.findByLabelText("Clé");
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    expect(await modale.findByText("Refus : conflict.")).toBeDefined();
    expect(modale.getByLabelText("Clé").getAttribute("aria-invalid")).toBeNull();
  });
});

describe("modale ouverte depuis un template", () => {
  it("propose la clé trouvée et rend la balise créée", async () => {
    simuler();
    const enregistree = vi.fn();
    const fermer = vi.fn();
    rendrePage(
      <ModaleBalise balise={null} cleInitiale="date_fin" onFermer={fermer} onEnregistree={enregistree} />,
      "/types-document/1",
    );

    const cle = (await screen.findByLabelText("Clé")) as HTMLInputElement;
    expect(cle.value).toBe("date_fin");
    fireEvent.change(screen.getByLabelText("Provenance"), { target: { value: "transaction" } });
    fireEvent.click(screen.getByRole("option", { name: "Date de signature" }));
    fireEvent.click(screen.getByRole("button", { name: "Créer" }));

    await waitFor(() => expect(enregistree).toHaveBeenCalledTimes(1));
    expect(enregistree.mock.calls[0]?.[0]).toMatchObject({ cle: "date_fin", source: "dates.signature" });
    expect(fermer).toHaveBeenCalled();
  });
});
