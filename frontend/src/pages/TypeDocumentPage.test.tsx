/**
 * Page d'un type de document — ADM-03, décision §15.15 : son état (template, comparaison avec
 * ses balises), ses propriétés, son template et sa place parmi les avenants (un seul
 * enregistrement), ses balises (choisies dans le référentiel, ouvertes dans un tiroir).
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { LienProvider } from "@etic-insa/ui";
import { describe, expect, it } from "vitest";
import { TypeDocumentPage } from "./TypeDocumentPage";
import { LienRouteur } from "../app/LienRouteur";
import { choisir, inactif, optionsDe, valeurAffichee } from "@etic-insa/ui/test/controles";
import {
  DOSSIER_TEMPLATES,
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
  typeDocument as type,
} from "../test/rendu";
import type {
  Balise,
  BalisesTemplate,
  SourcesBalises,
  TemplateDrive,
  TypeDocument,
} from "../types/api";

function balise(modifications: Partial<Balise> & { id: number; cle: string }): Balise {
  return {
    titre: `Titre de ${modifications.cle}`,
    description: null,
    source: "etude.numero",
    format: "texte",
    format_libelle: "Texte",
    provenance: "etude",
    source_libelle: "Numéro de l'étude",
    propriete_hubspot: null,
    intervenant: false,
    avenant: false,
    livrable: false,
    types_document_ids: [],
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
}

const NUMERO = balise({ id: 1, cle: "numero", types_document_ids: [1] });
const CLIENT = balise({
  id: 2,
  cle: "client_nom",
  source: "hubspot.client.lastname",
  provenance: "client",
  source_libelle: "Client — propriété HubSpot « lastname »",
  propriete_hubspot: "lastname",
});
const ADRESSE_INTERVENANT = balise({
  id: 3,
  cle: "adresse_intervenant",
  source: "hubspot.intervenant.adresse",
  provenance: "intervenant",
  intervenant: true,
});

const RANG = balise({
  id: 4,
  cle: "rang",
  source: "avenant.numero",
  provenance: "avenant",
  source_libelle: "Avenant — numéro",
  avenant: true,
});

const CE = type({ id: 1, code: "CE", accepte_avenants: true, balises_ids: [1] });
const AV = type({ id: 2, code: "AV", libelle: "Avenant", types_parents_ids: [] });
const RM = type({
  id: 3,
  code: "RM",
  libelle: "Récapitulatif de mission",
  famille: "intervenant",
  famille_libelle: "Intervenant",
});

const SOURCES: SourcesBalises = {
  provenances: [
    { cle: "etude", libelle: "Étude", hubspot: false },
    { cle: "client", libelle: "Client", hubspot: true },
    { cle: "intervenant", libelle: "Intervenant", hubspot: true },
  ],
  sources: [
    {
      chemin: "etude.numero",
      libelle: "Numéro de l'étude",
      provenance: "etude",
      origine: "json",
      origine_libelle: "JSON d'étude",
      format_defaut: "texte",
      formats_admis: ["texte"],
      liste: false,
      intervenant: false,
      indexable: false,
      formats_admis_element: [],
      format_defaut_element: null,
    },
    {
      chemin: "dates.debut",
      libelle: "Date de début",
      provenance: "etude",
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
  ],
  formats_propriete: ["texte", "montant", "date"],
};

/** Les noms des templates du Drive, tels que les listes les montrent. */
const NOM_CE = "Convention d'étude 2026";
const NOM_BC = "Bon de commande 2026";
const LIBELLE_VIDE_TOUS = "Aucun - type non proposé à la génération";

const TEMPLATES: TemplateDrive[] = [
  {
    drive_file_id: "DRIVE-DOC-CE",
    nom: "Convention d'étude 2026",
    mime_type: "application/vnd.google-apps.document",
    type_libelle: "Google Docs",
    lien_drive: "https://drive.google.com/open?id=DRIVE-DOC-CE",
  },
  {
    drive_file_id: "DRIVE-DOC-BC",
    nom: "Bon de commande 2026",
    mime_type: "application/vnd.google-apps.document",
    type_libelle: "Google Docs",
    lien_drive: "https://drive.google.com/open?id=DRIVE-DOC-BC",
  },
];

type Ecriture = { url: string; methode: string; corps: Record<string, unknown> };

function routes({
  types = [CE, AV, RM],
  referentiel = [NUMERO, CLIENT, ADRESSE_INTERVENANT, RANG],
  template = { cles: [], constats: [], constats_signature: [] },
  avenants = () => reponseJson(CE),
  suppression = () => reponseJson(null),
  ecritures,
}: {
  types?: TypeDocument[];
  /** Le référentiel des balises ; la sélection du type se lit sur `balises_ids`. */
  referentiel?: Balise[];
  template?: BalisesTemplate;
  avenants?: () => Response;
  suppression?: () => Response;
  ecritures?: Ecriture[];
} = {}): [string, (url: string, init?: RequestInit) => Response][] {
  function noter(url: string, init?: RequestInit) {
    ecritures?.push({
      url,
      methode: init?.method ?? "GET",
      corps: init?.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {},
    });
  }
  return [
    // Du plus précis au plus général : le premier fragment trouvé dans l'URL répond.
    ["/balises-template", () => reponseJson(template)],
    [
      "/types-document/1/balises",
      (url, init) => {
        noter(url, init);
        // Comme le serveur : la sélection enregistrée, que la liste des types sert ensuite.
        const ids = (JSON.parse(String(init?.body)) as { balise_ids: number[] }).balise_ids;
        types = types.map((type) => (type.id === 1 ? { ...type, balises_ids: ids } : type));
        return reponseJson(referentiel.filter((balise) => ids.includes(balise.id)));
      },
    ],
    [
      "/avenants",
      (url, init) => {
        noter(url, init);
        return avenants();
      },
    ],
    ["/types-document/templates/dossier", () => reponseJson({ lien_drive: DOSSIER_TEMPLATES })],
    ["/types-document/templates", () => reponseJson(TEMPLATES)],
    ["/balises/sources", () => reponseJson(SOURCES)],
    ["/balises/proprietes-hubspot", () => reponseJson([])],
    [
      "/api/v1/balises",
      (url, init) => {
        if (!init?.method || init.method === "GET") return reponseJson(referentiel);
        noter(url, init);
        const corps = JSON.parse(String(init.body)) as Partial<Balise>;
        const enregistree = balise({ id: 99, cle: "nouvelle", ...corps });
        referentiel = [...referentiel, enregistree];
        return reponseJson(enregistree, 201);
      },
    ],
    [
      "/types-document",
      (url, init) => {
        if (init?.method === "DELETE") {
          noter(url, init);
          return suppression();
        }
        if (init?.method && init.method !== "GET") {
          noter(url, init);
          // Comme le serveur : le type modifié, que la liste sert ensuite.
          const corps = JSON.parse(String(init.body)) as Partial<TypeDocument>;
          types = types.map((type) => (url.endsWith(`/${type.id}`) ? { ...type, ...corps } : type));
          return reponseJson(types[0]);
        }
        return reponseJson(types);
      },
    ],
  ];
}

function rendre(chemin: string | number = 1) {
  return rendrePage(
    <LienProvider lien={LienRouteur}>
      <TypeDocumentPage />
    </LienProvider>,
    typeof chemin === "number" ? `/types-document/${chemin}` : chemin,
    "types-document/:id",
  );
}

/** Ouvre « Plus d'actions » de l'en-tête et rend le menu. */
async function plusDActions() {
  fireEvent.click(await screen.findByRole("button", { name: "Plus d'actions" }));
  return within(await screen.findByRole("menu"));
}

/** Ouvre le menu « … » d'une balise de la liste. */
async function menuBalise(cle: string) {
  fireEvent.click(await screen.findByRole("button", { name: `Actions pour {{${cle}}}` }));
  return within(await screen.findByRole("menu"));
}

/** Cherche une donnée dans le tiroir d'une balise et la choisit. La liste de Base UI ne
 *  s'ouvre que sur une frappe (`inputType`) : un simple `change` passe pour un remplissage
 *  automatique. Elle est rendue hors du tiroir (portail). */
async function choisirDonnee(tiroir: ReturnType<typeof within>, texte: string, option: string) {
  fireEvent.input(tiroir.getByRole("combobox", { name: /^Donnée/ }), {
    target: { value: texte },
    inputType: "insertText",
  });
  fireEvent.click(await screen.findByRole("option", { name: option }));
}

/** La ligne de l'état du type qui porte ce titre. */
async function ligneEtat(titre: string | RegExp) {
  return within((await screen.findByText(titre)).closest("li")!);
}

describe("page d'un type de document", () => {
  it("présente le type : son état, puis ses sections", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    expect(await screen.findByRole("heading", { name: "Convention d'étude" })).toBeDefined();
    for (const section of ["État du type", "Propriétés", "Template", "Avenants", "Balises (1)"]) {
      expect(screen.getByRole("heading", { name: section })).toBeDefined();
    }
    expect(await screen.findByText("Template associé")).toBeDefined();
    // Rien de modifié : pas de barre d'enregistrement entre les sections.
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
    // Un seul enregistrement, pour les propriétés, le template, les avenants et les balises.
    fireEvent.change(screen.getByLabelText(/^Libellé/), { target: { value: "Convention" } });
    expect(screen.getAllByRole("button", { name: "Enregistrer" })).toHaveLength(1);
  });

  it("ne redit pas dans « Donnée » le titre de la balise, seulement sa provenance", async () => {
    const repete = balise({ id: 1, cle: "numero", titre: " numéro de L'étude ", types_document_ids: [1] });
    const differe = balise({
      id: 5,
      cle: "debut",
      titre: "Début de l'étude",
      source_libelle: "Date de début",
      types_document_ids: [1],
    });
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        types: [{ ...CE, balises_ids: [1, 5] }, AV, RM],
        referentiel: [repete, differe],
      }),
    );
    rendre();

    await screen.findByRole("heading", { name: "Balises (2)" });
    // Le titre répète la donnée : la colonne n'a plus que le badge, le libellé n'est dit qu'une fois.
    expect(await screen.findAllByText(/numéro de l'étude/i)).toHaveLength(1);
    // Titre différent : le libellé de la donnée reste.
    expect(await screen.findByText("Date de début")).toBeDefined();
  });

  it("dit qu'un type inconnu est introuvable, avec un lien de retour", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre(42);

    expect(await screen.findByText("Type introuvable")).toBeDefined();
    expect(
      screen.getByRole("link", { name: "Retour aux types de documents" }).getAttribute("href"),
    ).toBe("/types-document");
  });

  it("n'envoie que les informations modifiées, code figé", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    // Le code, figé, ne se dit qu'une fois : dans l'en-tête, pas dans un champ inactif.
    await screen.findByRole("heading", { name: "Convention d'étude" });
    expect(screen.queryByLabelText("Code")).toBeNull();
    expect(screen.getAllByText("CE", { exact: true })).toHaveLength(1);
    fireEvent.change(screen.getByLabelText(/^Libellé/), {
      target: { value: "Convention d'étude simplifiée" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Le template n'est pas renvoyé : le renvoyer le ferait revérifier dans le Drive.
    expect(ecritures[0]).toMatchObject({
      methode: "PATCH",
      corps: { libelle: "Convention d'étude simplifiée" },
    });
    expect(Object.keys(ecritures[0].corps)).toEqual(["libelle"]);
    expect(await screen.findByText("Enregistré")).toBeDefined();
  });

  it("dit d'un badge, sur la ligne de son libellé, un avenant archivé, qui reste cochable", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ types: [CE, { ...AV, archive: true }, RM] }));
    rendre();

    const avenants = within(
      await screen.findByRole("group", { name: "Avenants qui le complètent" }),
    );
    const case_ = avenants.getByRole("checkbox", { name: /Avenant/ });
    expect(case_.getAttribute("aria-disabled")).not.toBe("true");
    expect(avenants.getByText("Archivé").parentElement?.textContent).toContain("Avenant");
  });

  it("enregistre propriétés et avenants d'un seul geste", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    fireEvent.change(await screen.findByLabelText(/^Libellé/), { target: { value: "Convention" } });
    const avenants = within(screen.getByRole("group", { name: "Avenants qui le complètent" }));
    fireEvent.click(avenants.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures.map((ecriture) => ecriture.methode)).toEqual(["PATCH", "PUT"]);
    expect(ecritures[0].corps).toEqual({ libelle: "Convention" });
    expect(ecritures[1].corps).toEqual({
      accepte_avenants: true,
      types_avenant_ids: [2],
      types_parents_ids: [],
    });
  });

  it("présente un type de référence : badge, famille figée, suppression verrouillée", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({ types: [{ ...CE, nature: "CE", reference: true }, AV, RM] }),
    );
    rendre();

    expect(await screen.findByText("Référence")).toBeDefined();
    expect(inactif(screen.getByLabelText("Famille"))).toBe(true);
    expect(inactif(screen.getByLabelText("Destinataire par défaut"))).toBe(false);
    const menu = await plusDActions();
    expect(menu.getByRole("menuitem", { name: "Archiver" })).toBeDefined();
    const supprimer = menu.getByRole("menuitem", { name: /Supprimer le type/ });
    expect(supprimer.getAttribute("aria-disabled")).toBe("true");
    expect(supprimer.textContent).toMatch(/ne se supprime pas/);
  });

  it("archive le type depuis « Plus d'actions », sans confirmation", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    const menu = await plusDActions();
    fireEvent.click(menu.getByRole("menuitem", { name: "Archiver" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({ methode: "PATCH", corps: { archive: true } });
  });

  it("supprime le type après confirmation, puis revient à la liste", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    const { router } = rendre();

    const menu = await plusDActions();
    fireEvent.click(menu.getByRole("menuitem", { name: "Supprimer le type" }));
    const confirmation = within(await screen.findByRole("alertdialog"));
    expect(confirmation.getByText(/CE - Convention d'étude sera supprimé définitivement/)).toBeDefined();
    fireEvent.click(confirmation.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/types-document"));
    expect(ecritures[0]).toMatchObject({ methode: "DELETE" });
  });

  it("garde la confirmation ouverte sur le refus d'un type encore utilisé", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({ suppression: () => reponseErreur("type_utilise", 409) }),
    );
    const { router } = rendre();

    const menu = await plusDActions();
    fireEvent.click(menu.getByRole("menuitem", { name: "Supprimer le type" }));
    const confirmation = within(await screen.findByRole("alertdialog"));
    fireEvent.click(confirmation.getByRole("button", { name: "Supprimer" }));

    expect(await confirmation.findByText(/Refus : type_utilise/)).toBeDefined();
    // Le message seul : le dialogue de la bibliothèque n'écrit pas le code devant.
    expect(confirmation.getByRole("alert").textContent).toBe("Refus : type_utilise.");
    expect(router.state.location.pathname).toBe("/types-document/1");
  });

  it("retient la navigation qui perdrait une saisie", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    const { router } = rendre();

    fireEvent.change(await screen.findByLabelText(/^Libellé/), { target: { value: "Autre" } });
    await act(() => router.navigate("/types-document"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    expect(dialogue.getByText(/Les modifications du type ne sont pas enregistrées/)).toBeDefined();
    fireEvent.click(dialogue.getByRole("button", { name: "Rester sur la page" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/types-document/1");
    expect(screen.getByLabelText<HTMLInputElement>(/^Libellé/).value).toBe("Autre");
  });
});

describe("template", () => {
  it("montre un seul template pour tous les contrats tant que le choix n'est pas « par contrat »", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    const champ = await screen.findByLabelText("Template pour tous les contrats");
    await waitFor(() => expect(valeurAffichee(champ)).toBe(NOM_CE));
    expect(
      screen.getByRole("radio", { name: "Un template pour tous les contrats" }).getAttribute(
        "aria-checked",
      ),
    ).toBe("true");
    expect(screen.queryByLabelText("Bon de commande (BC)")).toBeNull();
  });

  it("ouvre le template choisi dans le Drive", async () => {
    // Le nom du lien dit quel sélecteur il suit : il y en a un par contrat.
    const OUVRIR = /^Ouvrir le template ?, Template pour tous les contrats \(nouvel onglet\)$/;
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    const ouvrir = await screen.findByRole("link", { name: OUVRIR });
    expect(ouvrir.getAttribute("href")).toBe("https://drive.google.com/open?id=DRIVE-DOC-CE");
    expect(ouvrir.getAttribute("target")).toBe("_blank");
    // Le dossier des templates s'ouvre depuis la liste des types, pas d'ici.
    expect(screen.queryByRole("link", { name: /^Dossier des templates/ })).toBeNull();

    // Le lien suit le choix, avant même l'enregistrement.
    const champ = screen.getByLabelText("Template pour tous les contrats");
    await choisir(champ, NOM_BC);
    expect(screen.getByRole("link", { name: OUVRIR }).getAttribute("href")).toBe(
      "https://drive.google.com/open?id=DRIVE-DOC-BC",
    );
    await choisir(champ, LIBELLE_VIDE_TOUS);
    expect(screen.queryByRole("link", { name: OUVRIR })).toBeNull();
  });

  it("passer « par contrat » reprend le template dans chaque contrat, sans rien modifier", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    await screen.findByLabelText("Template pour tous les contrats");
    fireEvent.click(screen.getByRole("radio", { name: "Un template par type de contrat" }));

    expect(screen.queryByLabelText("Template pour tous les contrats")).toBeNull();
    const bc = screen.getByLabelText("Bon de commande (BC)");
    await waitFor(() => expect(valeurAffichee(bc)).toBe(NOM_CE));
    expect(valeurAffichee(screen.getByLabelText("Convention cadre (CC)"))).toBe(NOM_CE);
    // Chaque contrat retient le même template qu'avant : rien à enregistrer.
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();

    await choisir(bc, NOM_BC);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Par contrat, le type n'a plus de template pour tous : chaque contrat porte le sien.
    expect(ecritures[0].corps).toEqual({
      template_drive_file_id: null,
      templates_contrat: { CE: "DRIVE-DOC-CE", CC: "DRIVE-DOC-CE", BC: "DRIVE-DOC-BC" },
    });
  });

  it("montre par contrat un type qui a aussi un template pour tous", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({ ecritures, types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    );
    rendre();

    const ce = await screen.findByLabelText("Convention d'étude (CE)");
    // Le contrat sans template propre affiche celui qu'il retient : celui du type.
    await waitFor(() => expect(valeurAffichee(ce)).toBe(NOM_CE));
    expect(valeurAffichee(screen.getByLabelText("Bon de commande (BC)"))).toBe(NOM_BC);

    fireEvent.change(screen.getByLabelText(/^Libellé/), { target: { value: "Convention" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Les templates ne changent pas : ils ne partent pas.
    expect(ecritures[0].corps).toEqual({ libelle: "Convention" });
  });

  it("revenir « par contrat » après un template pour tous le reprend dans chaque contrat", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({ types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    );
    rendre();

    await screen.findByLabelText("Bon de commande (BC)");
    fireEvent.click(screen.getByRole("radio", { name: "Un template pour tous les contrats" }));
    const champ = screen.getByLabelText("Template pour tous les contrats");
    await choisir(champ, NOM_BC);
    fireEvent.click(screen.getByRole("radio", { name: "Un template par type de contrat" }));

    expect(valeurAffichee(screen.getByLabelText("Convention d'étude (CE)"))).toBe(NOM_BC);
  });

  it("ne laisse pas changer de choix quand la liste des templates est injoignable", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document/templates", () => reponseJson({ detail: "drive" }, 502)],
      ...routes(),
    ]);
    rendre();

    // L'état du type ne prétend rien : la liste du Drive manque.
    await screen.findByText("Templates non vérifiés : la liste du Drive est indisponible.");
    const radio = screen.getByRole("radio", { name: "Un template par type de contrat" });
    expect(radio.getAttribute("aria-disabled") ?? String(radio.hasAttribute("disabled"))).toBe(
      "true",
    );
    // Le choix du template, figé, garde le template associé à l'écran.
    const champ = screen.getByLabelText("Template pour tous les contrats");
    expect(inactif(champ)).toBe(true);
    expect(valeurAffichee(champ)).toBe("Template associé…");
  });

  it("dit une seule fois un Drive muet, sans code technique ni bandeau imbriqué", async () => {
    const drive = () =>
      reponseJson(
        {
          error: {
            code: "external_service_unavailable",
            message: "Le Drive ne répond pas.",
            details: { service: "drive" },
          },
        },
        502,
      );
    const appels = simulerApi(MEMBRE_MANAGE, [
      ["/balises-template", drive],
      ["/types-document/templates/dossier", drive],
      ["/types-document/templates", drive],
      ...routes(),
    ]);
    rendre();

    await screen.findByText("Templates non vérifiés : la liste du Drive est indisponible.");
    // La lecture du template, muette pour la même raison, ne le redit pas.
    await waitFor(() =>
      expect(appels.appels.some((appel) => appel.url.includes("/balises-template"))).toBe(true),
    );
    // Un seul message : le constat. « Service indisponible » le redirait.
    expect(screen.queryByText("Le Drive ne répond pas.")).toBeNull();
    expect(screen.queryByText(/Template non lu/)).toBeNull();
    expect(screen.queryByText(/external_service_unavailable/)).toBeNull();
    // Aucun bandeau, et la section Template se tait.
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText(/liste des templates est indisponible/)).toBeNull();

    // Un seul geste en tête de l'état : « Réessayer », qui relit la liste et le template ;
    // « Vérifier le template » ne s'y empile pas.
    expect(screen.getAllByRole("button", { name: "Réessayer" })).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Vérifier le template" })).toBeNull();
    const avant = appels.appels.length;
    fireEvent.click(screen.getByRole("button", { name: "Réessayer" }));
    await waitFor(() => {
      const relus = appels.appels.slice(avant).map((appel) => appel.url);
      expect(relus.some((url) => url.endsWith("/types-document/templates"))).toBe(true);
      expect(relus.some((url) => url.includes("/balises-template"))).toBe(true);
    });
  });

  it("retire le template d'un contrat par null : le type n'y est plus proposé", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        ecritures,
        types: [
          { ...CE, template_drive_file_id: null, templates_contrat: { CC: "DRIVE-DOC-CE" } },
          AV,
          RM,
        ],
      }),
    );
    rendre();

    const champ = await screen.findByLabelText("Convention cadre (CC)");
    await waitFor(() => expect(valeurAffichee(champ)).toBe(NOM_CE));
    expect(await optionsDe(champ)).toContain("Aucun - type non proposé pour ce contrat");
    // L'état le dit déjà : seul le contrat CC a un template.
    expect(
      screen.getByText("Non proposé pour : Convention d'étude, Bon de commande."),
    ).toBeDefined();
    await choisir(champ, "Aucun - type non proposé pour ce contrat");
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ templates_contrat: { CC: null } });
  });

  it("revenir à un seul template reprend le template d'un contrat pour tous", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        ecritures,
        types: [
          { ...CE, template_drive_file_id: null, templates_contrat: { BC: "DRIVE-DOC-BC" } },
          AV,
          RM,
        ],
      }),
    );
    rendre();

    await screen.findByLabelText("Bon de commande (BC)");
    fireEvent.click(screen.getByRole("radio", { name: "Un template pour tous les contrats" }));
    const champ = screen.getByLabelText("Template pour tous les contrats");
    await waitFor(() => expect(valeurAffichee(champ)).toBe(NOM_BC));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({
      template_drive_file_id: "DRIVE-DOC-BC",
      templates_contrat: { BC: null },
    });
  });

  it("relit le template dans l'état quand l'enregistrement en change", async () => {
    let lus = 0;
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        () => {
          lus += 1;
          return reponseJson({ cles: [], constats: [], constats_signature: [] });
        },
      ],
      ...routes(),
    ]);
    rendre();

    const champ = await screen.findByLabelText("Template pour tous les contrats");
    await waitFor(() => expect(valeurAffichee(champ)).toBe(NOM_CE));
    await waitFor(() => expect(lus).toBe(1));
    await choisir(champ, NOM_BC);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(lus).toBe(2));
  });

  it("dit, dans l'état, qu'un type sans template n'est pas proposé, et mène au choix", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ types: [{ ...CE, template_drive_file_id: null }] }));
    rendre();

    const ligne = await ligneEtat("Aucun template : le type n'est pas proposé à la génération.");
    fireEvent.click(ligne.getByRole("button", { name: "Choisir un template" }));
    expect(document.activeElement?.closest("#template")).not.toBeNull();
  });
});

describe("avenants", () => {
  it("choisit les avenants qui complètent un type qui en reçoit", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    const recoit = await screen.findByRole("radio", { name: /Reçoit des avenants/ });
    expect(recoit.getAttribute("aria-checked")).toBe("true");
    // Les types compatibles : AV, pas le RM (famille intervenant).
    const grille = within(screen.getByRole("group", { name: "Avenants qui le complètent" }));
    expect(grille.queryByText("RM")).toBeNull();
    fireEvent.click(grille.getByRole("checkbox"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({
      methode: "PUT",
      corps: { accepte_avenants: true, types_avenant_ids: [2], types_parents_ids: [] },
    });
  });

  it("affiche le refus d'un lien qu'un document emploie", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        types: [{ ...CE, types_avenant_ids: [2] }, { ...AV, types_parents_ids: [1] }, RM],
        avenants: () => reponseErreur("conflict", 409, { raison: "lien_utilise" }),
      }),
    );
    rendre();

    fireEvent.click(await screen.findByRole("radio", { name: /^Aucun/ }));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText(/Refus : conflict/)).toBeDefined();
  });

  it("n'enregistre pas un avenant qui ne complète rien", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ types: [AV, CE, RM] }));
    rendre(2);

    fireEvent.click(await screen.findByRole("radio", { name: /Est un avenant/ }));
    expect(await screen.findByText("Choisissez le type que cet avenant complète.")).toBeDefined();
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect(enregistrer.getAttribute("aria-disabled") ?? String(enregistrer.hasAttribute("disabled"))).toBe(
      "true",
    );
  });
});

describe("balises du type", () => {
  it("retire une balise depuis son menu, enregistrée par la barre sous la liste", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    const table = await screen.findByRole("table", { name: "Balises du type" });
    expect(await within(table).findByText("{{numero}}")).toBeDefined();
    const menu = await menuBalise("numero");
    fireEvent.click(menu.getByRole("menuitem", { name: "Retirer de ce type" }));

    // Rien ne part avant « Enregistrer », qui suit la liste des balises.
    expect(await screen.findByText("Non enregistré : « Titre de numero » retirée.")).toBeDefined();
    expect(within(table).queryByText("{{numero}}")).toBeNull();
    expect(ecritures).toHaveLength(0);
    const enregistrer = screen.getByRole("button", { name: "Enregistrer" });
    expect(
      table.compareDocumentPosition(enregistrer) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    fireEvent.click(enregistrer);

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({ methode: "PUT", corps: { balise_ids: [] } });
    expect(await screen.findByText("Enregistré")).toBeDefined();
    expect(screen.queryByText(/Non enregistré/)).toBeNull();
  });

  it("annule ajouts et retraits de balises, sans rien écrire", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    const table = within(await screen.findByRole("table", { name: "Balises du type" }));
    await table.findByText("{{numero}}");
    fireEvent.click(
      (await menuBalise("numero")).getByRole("menuitem", { name: "Retirer de ce type" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Ajouter des balises" }));
    const dialogue = within(await screen.findByRole("dialog"));
    // {{numero}}, retirée de la saisie, y est de nouveau proposée.
    fireEvent.click(await dialogue.findByRole("checkbox", { name: "Titre de client_nom" }));
    fireEvent.click(dialogue.getByRole("button", { name: "Ajouter (1)" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(table.getByText("{{client_nom}}")).toBeDefined();
    expect(
      screen.getByText("Non enregistré : « Titre de client_nom » ajoutée, « Titre de numero » retirée."),
    ).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));
    expect(await table.findByText("{{numero}}")).toBeDefined();
    expect(table.queryByText("{{client_nom}}")).toBeNull();
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
    expect(ecritures).toHaveLength(0);
  });

  it("enregistre balises et propriétés d'un geste : retraits, propriétés, puis ajouts", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    await screen.findByRole("table", { name: "Balises du type" });
    fireEvent.click(
      (await menuBalise("numero")).getByRole("menuitem", { name: "Retirer de ce type" }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Ajouter des balises" }));
    const dialogue = within(await screen.findByRole("dialog"));
    // {{numero}}, retirée de la saisie, y est de nouveau proposée.
    fireEvent.click(await dialogue.findByRole("checkbox", { name: "Titre de client_nom" }));
    fireEvent.click(dialogue.getByRole("button", { name: "Ajouter (1)" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.change(screen.getByLabelText(/^Libellé/), { target: { value: "Convention" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(3));
    expect(ecritures.map((ecriture) => ecriture.methode)).toEqual(["PUT", "PATCH", "PUT"]);
    expect(ecritures[0].corps).toEqual({ balise_ids: [] });
    expect(ecritures[1].corps).toEqual({ libelle: "Convention" });
    expect(ecritures[2].corps).toEqual({ balise_ids: [2] });
    expect(await screen.findByText("Enregistré")).toBeDefined();
  });

  it("trie par clé, garde celles qu'un template écrit, et l'état nomme les autres", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        ecritures,
        types: [{ ...CE, balises_ids: [1, 2] }, AV, RM],
        template: { cles: [{ cle: "numero", balise_id: 1 }], constats: [], constats_signature: [] },
      }),
    );
    rendre();

    const tableau = within(await screen.findByRole("table", { name: "Balises du type" }));
    await tableau.findByText("{{numero}}");
    const lignes = tableau.getAllByRole("row").slice(1);
    expect(lignes.map((ligne) => ligne.textContent?.match(/\{\{(\w+)\}\}/)?.[1])).toEqual([
      "client_nom",
      "numero",
    ]);
    // L'état du type, lu à l'ouverture, nomme la balise sans emploi.
    const absentes = await ligneEtat("Employées, absentes du template (1)");
    expect(absentes.getByText("{{client_nom}}", { selector: "code" })).toBeDefined();

    const menu = await menuBalise("numero");
    const retirer = menu.getByRole("menuitem", { name: /Retirer de ce type/ });
    expect(retirer.getAttribute("aria-disabled")).toBe("true");
    expect(retirer.textContent).toMatch(/retirez-la d'abord du template/);

    fireEvent.click(absentes.getByRole("button", { name: "Retirer {{client_nom}}" }));
    fireEvent.click(await screen.findByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({ methode: "PUT", corps: { balise_ids: [1] } });
  });

  it("ajoute des balises du référentiel, sans celles que le type ne remplirait pas", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Ajouter des balises" }));
    const dialogue = within(await screen.findByRole("dialog"));
    expect(await dialogue.findByText("{{client_nom}}")).toBeDefined();
    // Déjà employée, ou d'intervenant sur une convention : non proposée.
    expect(dialogue.queryByText("{{numero}}")).toBeNull();
    expect(dialogue.queryByText("{{adresse_intervenant}}")).toBeNull();
    // Le rang d'un avenant, sur une CE qui n'en est pas un : non proposé non plus.
    expect(dialogue.queryByText("{{rang}}")).toBeNull();

    fireEvent.click(dialogue.getByRole("checkbox"));
    fireEvent.click(dialogue.getByRole("button", { name: "Ajouter (1)" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(ecritures).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ balise_ids: [1, 2] });
  });

  it("garde les cases cochées quand on ferme l'ajout sans ajouter", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Ajouter des balises" }));
    let dialogue = within(await screen.findByRole("dialog"));
    await dialogue.findByText("{{client_nom}}");
    fireEvent.click(dialogue.getByRole("checkbox"));
    fireEvent.click(dialogue.getByRole("button", { name: "Annuler" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    fireEvent.click(screen.getByRole("button", { name: "Ajouter des balises" }));
    dialogue = within(await screen.findByRole("dialog"));
    expect(await dialogue.findByRole("button", { name: "Ajouter (1)" })).toBeDefined();
  });

  it("enchaîne deux gestes de l'état, enregistrés d'un seul remplacement", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        ecritures,
        template: {
          cles: [{ cle: "client_nom", balise_id: 2 }],
          constats: [],
          constats_signature: [],
        },
      }),
    );
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Les ajouter" }));
    // Aussitôt après : {{numero}}, absente du template, se retire — de la saisie qui vient
    // de recevoir l'ajout, pas de celle d'avant.
    fireEvent.click(await screen.findByRole("button", { name: "Retirer {{numero}}" }));
    expect(ecritures).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ balise_ids: [2] });
  });
});

describe("état du type : comparaison avec le template", () => {
  it("nomme les marqueurs du template à corriger", async () => {
    const message = "Un bloc « {{#if …}} » n'est jamais fermé.";
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        template: {
          cles: [{ cle: "numero", balise_id: 1 }],
          constats: [{ code: "bloc_non_ferme", message }],
          constats_signature: [],
        },
      }),
    );
    rendre();

    expect(await screen.findByText(message)).toBeDefined();
    expect(screen.getByText("Dans le template, à corriger (1)")).toBeDefined();
    expect(screen.queryByText(/concordent/)).toBeNull();
  });

  it("signale à part une directive de signature manquante", async () => {
    const message = "Le template ne porte pas la directive « {{#signature president}} ».";
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        template: {
          cles: [{ cle: "numero", balise_id: 1 }],
          constats: [],
          constats_signature: [{ code: "signature_absente", message }],
        },
      }),
    );
    rendre();

    expect(await screen.findByText(message)).toBeDefined();
    expect(screen.getByText("Signature électronique, à compléter (1)")).toBeDefined();
    // Non bloquant : les balises, elles, concordent toujours.
    expect(screen.getByText(/concordent/)).toBeDefined();
  });

  it("ajoute ce que le template écrit, et crée l'inconnu dans un tiroir", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        ecritures,
        template: {
          cles: [
            { cle: "numero", balise_id: 1 },
            { cle: "client_nom", balise_id: 2 },
            { cle: "date_debut", balise_id: null },
          ],
          constats: [],
          constats_signature: [],
        },
      }),
    );
    const { router } = rendre();

    const aCreer = await ligneEtat("Dans le template, à créer (1)");
    expect(aCreer.getByText("{{date_debut}}", { selector: "code" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Les ajouter" }));
    expect(await screen.findByText("Non enregistré : « Titre de client_nom » ajoutée.")).toBeDefined();

    // La clé trouvée est proposée ; la balise créée au référentiel s'ajoute à la saisie du type.
    fireEvent.click(aCreer.getByRole("button", { name: "Créer {{date_debut}}" }));
    const tiroir = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
    expect(router.state.location.search).toBe("?balise=nouvelle&cle=date_debut");
    expect(tiroir.getByLabelText<HTMLInputElement>(/^Clé/).value).toBe("date_debut");
    await choisir(tiroir.getByRole("combobox", { name: /^Provenance/ }), "Étude");
    await choisirDonnee(tiroir, "début", "Date de début");
    expect(valeurAffichee(tiroir.getByRole("combobox", { name: "Format" }))).toBe("Date");
    fireEvent.change(tiroir.getByLabelText(/^Titre/), { target: { value: "Début de l'étude" } });
    fireEvent.click(tiroir.getByRole("button", { name: "Créer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({
      methode: "POST",
      corps: { cle: "date_debut", source: "dates.debut", format: "date" },
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(router.state.location.search).toBe("");
    expect(screen.getByText(/« Début de l'étude » créée\./)).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures[1].corps).toEqual({ balise_ids: [1, 2, 99] });
  });

  it("compare les balises à chacun des templates du type", async () => {
    const lus: string[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        (url) => {
          lus.push(url);
          // Le template des études sous BC n'écrit pas {{numero}}, que le type emploie.
          return reponseJson(
            url.includes("type_contrat=BC")
              ? { cles: [], constats: [], constats_signature: [] }
              : { cles: [{ cle: "numero", balise_id: 1 }], constats: [], constats_signature: [] },
          );
        },
      ],
      ...routes({ types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    ]);
    rendre();

    // Le template du type ne sert plus qu'aux contrats sans template propre.
    expect(
      await screen.findByRole("heading", {
        name: "Template pour : Convention d'étude, Convention cadre",
      }),
    ).toBeDefined();
    expect(screen.getByRole("heading", { name: "Template pour : Bon de commande" })).toBeDefined();
    // {{numero}} sert au template du type : l'état normal d'un type à plusieurs templates, une
    // information sans alerte ni « Retirer » (la retirer l'ôterait aux deux).
    const propres = await ligneEtat("Servent seulement à un autre template du type (1)");
    expect(propres.getByText("{{numero}}")).toBeDefined();
    expect(propres.getByText(/^Information :/)).toBeDefined();
    expect(screen.getAllByText(/concordent/)).toHaveLength(2);
    expect(screen.queryByText(/Employées, absentes du template/)).toBeNull();
    expect(screen.queryByRole("button", { name: /^Retirer/ })).toBeNull();
    expect(lus.some((url) => url.includes("type_contrat=BC"))).toBe(true);
    expect(lus.some((url) => !url.includes("type_contrat"))).toBe(true);
  });

  it("nomme les balises qu'aucun des templates n'écrit, et les retire", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, [
      ["/balises-template", () => reponseJson({ cles: [], constats: [], constats_signature: [] })],
      ...routes({
        ecritures,
        types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM],
      }),
    ]);
    rendre();

    const ligne = await ligneEtat("Employées par aucun template (1)");
    // Dite une fois, en tête : pas répétée dans le bloc de chaque template.
    expect(screen.queryByText(/Employées, absentes du template/)).toBeNull();
    expect(screen.queryByText(/Servent seulement à un autre template/)).toBeNull();
    const retirer = ligne.getByRole("button", { name: "Retirer {{numero}}" });
    await waitFor(() => expect((retirer as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(retirer);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ balise_ids: [] });
  });

  it("n'annonce aucune balise sans emploi quand un template l'écrit", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        (url) =>
          reponseJson(
            url.includes("type_contrat=BC")
              ? { cles: [{ cle: "numero", balise_id: 1 }], constats: [], constats_signature: [] }
              : { cles: [], constats: [], constats_signature: [] },
          ),
      ],
      ...routes({ types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    ]);
    rendre();

    expect(
      await screen.findByText("Servent seulement à un autre template du type (1)"),
    ).toBeDefined();
    expect(screen.queryByText(/Employées par aucun template/)).toBeNull();
  });

  it("n'annonce aucune balise sans emploi avec un seul template", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({ template: { cles: [], constats: [], constats_signature: [] } }),
    );
    rendre();

    expect(await screen.findByText("Employées, absentes du template (1)")).toBeDefined();
    expect(screen.queryByText(/Employées par aucun template/)).toBeNull();
  });

  it("ne lit qu'une fois un fichier repris pour plusieurs contrats", async () => {
    const lus: string[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        (url) => {
          lus.push(url);
          return reponseJson({
            cles: [{ cle: "numero", balise_id: 1 }],
            constats: [],
            constats_signature: [],
          });
        },
      ],
      ...routes({
        types: [
          { ...CE, templates_contrat: { CE: "DRIVE-DOC-CE", CC: "DRIVE-CC", BC: "DRIVE-CC" } },
          AV,
          RM,
        ],
      }),
    ]);
    rendre();

    expect(
      await screen.findByRole("heading", { name: "Template pour : Convention d'étude" }),
    ).toBeDefined();
    expect(
      screen.getByRole("heading", { name: "Template pour : Convention cadre, Bon de commande" }),
    ).toBeDefined();
    expect(await screen.findByText(/^Vérifié à /)).toBeDefined();
    expect(lus).toHaveLength(2);
  });

  it("relit les templates à chaque « Vérifier le template », et le montre", async () => {
    let lus = 0;
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        () => {
          lus += 1;
          return reponseJson({
            cles: [{ cle: "numero", balise_id: 1 }],
            constats: [],
            constats_signature: [],
          });
        },
      ],
      ...routes(),
    ]);
    rendre();

    // L'en-tête dit la lecture en cours, puis l'heure de la dernière.
    expect(await screen.findByText("Lecture du template…")).toBeDefined();
    expect(await screen.findByText(/^Vérifié à /)).toBeDefined();
    expect(lus).toBe(1);

    // Résultat identique : la relecture a lieu quand même.
    fireEvent.click(screen.getByRole("button", { name: "Vérifier le template" }));
    await waitFor(() => expect(lus).toBe(2));
    expect(await screen.findByText(/^Vérifié à /)).toBeDefined();
  });

  it("attend la première lecture sur une seule ligne, pas un squelette de tableau", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ template: { cles: [{ cle: "numero", balise_id: 1 }], constats: [], constats_signature: [] } }));
    rendre();

    expect(await screen.findByRole("status", { name: "Lecture du template en cours" })).toBeDefined();
    expect(await screen.findByText(/concordent/)).toBeDefined();
    expect(screen.queryByRole("status", { name: "Lecture du template en cours" })).toBeNull();
  });

  it("compare un type qui n'a qu'un template de contrat", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({
        types: [{ ...CE, template_drive_file_id: null, templates_contrat: { BC: "X" } }, AV, RM],
      }),
    );
    rendre();

    const bouton = await screen.findByRole("button", { name: "Vérifier le template" });
    expect(bouton.hasAttribute("aria-describedby")).toBe(false);
  });

  it("ne compare pas un type sans template", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ types: [{ ...CE, template_drive_file_id: null }] }));
    rendre();

    const bouton = await screen.findByRole("button", { name: "Vérifier le template" });
    expect(bouton.getAttribute("aria-disabled")).toBe("true");
    expect(screen.getByText("Associez d'abord un template au type")).toBeDefined();
  });
});

describe("tiroir d'une balise", () => {
  it("s'ouvre par son adresse, depuis le titre de sa ligne, et enregistre la balise", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    const { router } = rendre();

    const lien = await screen.findByRole("link", { name: "Titre de numero" });
    expect(lien.getAttribute("href")).toBe("/types-document/1?balise=1");
    fireEvent.click(lien);

    const tiroir = within(await screen.findByRole("dialog", { name: "Titre de numero" }));
    expect(router.state.location.search).toBe("?balise=1");
    fireEvent.change(tiroir.getByLabelText("Description"), { target: { value: "Le numéro" } });
    fireEvent.click(tiroir.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({
      methode: "PUT",
      corps: { cle: "numero", description: "Le numéro", source: "etude.numero" },
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(await screen.findByText("« Titre de numero » enregistrée.")).toBeDefined();
  });

  it("demande confirmation avant de fermer une saisie, et la garde si on continue", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    const { router } = rendre("/types-document/1?balise=1");

    const tiroir = within(await screen.findByRole("dialog", { name: "Titre de numero" }));
    fireEvent.change(tiroir.getByLabelText("Description"), { target: { value: "Brouillon" } });
    fireEvent.click(tiroir.getByRole("button", { name: "Annuler" }));

    const confirmation = within(await screen.findByRole("alertdialog"));
    fireEvent.click(confirmation.getByRole("button", { name: "Continuer la saisie" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(tiroir.getByLabelText<HTMLTextAreaElement>("Description").value).toBe("Brouillon");

    fireEvent.click(tiroir.getByRole("button", { name: "Annuler" }));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Fermer sans enregistrer",
      }),
    );
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(router.state.location.search).toBe("");
  });

  it("se ferme sans question quand rien n'a changé", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    const { router } = rendre("/types-document/1?balise=1");

    const tiroir = within(await screen.findByRole("dialog", { name: "Titre de numero" }));
    fireEvent.click(tiroir.getByRole("button", { name: "Annuler" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(router.state.location.search).toBe("");
  });

  it("dit introuvable une balise inconnue de l'adresse, et se ferme", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    const { router } = rendre("/types-document/1?balise=999");

    const tiroir = within(await screen.findByRole("dialog", { name: "Balise introuvable" }));
    fireEvent.click(tiroir.getByRole("button", { name: "Fermer" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(router.state.location.search).toBe("");
  });

  it("crée une balise depuis « Nouvelle balise » et l'ajoute au type", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    fireEvent.click(await screen.findByRole("button", { name: "Nouvelle balise" }));
    const tiroir = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
    fireEvent.change(tiroir.getByLabelText(/^Clé/), { target: { value: "{{numero_bis}}" } });
    // Les accolades collées sont retirées.
    expect(tiroir.getByLabelText<HTMLInputElement>(/^Clé/).value).toBe("numero_bis");
    await choisir(tiroir.getByRole("combobox", { name: /^Provenance/ }), "Étude");
    await choisirDonnee(tiroir, "numéro", "Numéro de l'étude");
    fireEvent.change(tiroir.getByLabelText(/^Titre/), { target: { value: "Numéro bis" } });
    fireEvent.click(tiroir.getByRole("button", { name: "Créer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({
      methode: "POST",
      corps: { cle: "numero_bis", titre: "Numéro bis", source: "etude.numero" },
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures[1].corps).toEqual({ balise_ids: [1, 99] });
  });

  it("affiche le refus du serveur sous la clé", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/balises",
        (url, init) =>
          init?.method === "POST"
            ? reponseJson(
                {
                  error: {
                    code: "validation_error",
                    message: "Refus.",
                    details: { errors: [{ loc: ["body", "cle"], msg: "Clé déjà prise.", type: "x" }] },
                  },
                },
                422,
              )
            : url.endsWith("/sources")
              ? reponseJson(SOURCES)
              : reponseJson([NUMERO, CLIENT]),
      ],
      ...routes(),
    ]);
    rendre("/types-document/1?balise=nouvelle&cle=numero");

    const tiroir = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
    await choisir(await tiroir.findByRole("combobox", { name: /^Provenance/ }), "Étude");
    await choisirDonnee(tiroir, "numéro", "Numéro de l'étude");
    fireEvent.change(tiroir.getByLabelText(/^Titre/), { target: { value: "Numéro" } });
    fireEvent.click(tiroir.getByRole("button", { name: "Créer" }));

    expect(await tiroir.findByText("Clé déjà prise.")).toBeDefined();
    expect(screen.getByRole("dialog", { name: "Nouvelle balise" })).toBeDefined();
  });

  it("laisse saisir le nom interne quand HubSpot ne répond pas", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/balises/proprietes-hubspot", () => reponseErreur("hubspot_indisponible", 503)],
      ...routes(),
    ]);
    rendre("/types-document/1?balise=nouvelle");

    const tiroir = within(await screen.findByRole("dialog", { name: "Nouvelle balise" }));
    fireEvent.change(await tiroir.findByLabelText(/^Clé/), { target: { value: "nom" } });
    fireEvent.change(tiroir.getByLabelText(/^Titre/), { target: { value: "Nom du client" } });
    await choisir(tiroir.getByRole("combobox", { name: /^Provenance/ }), "Client");
    const nom = await tiroir.findByLabelText("Nom interne de la propriété");
    fireEvent.change(nom, { target: { value: "Nom" } });
    expect(tiroir.getByText("Minuscules, chiffres et _, une lettre en tête.")).toBeDefined();
    fireEvent.change(nom, { target: { value: "lastname" } });
    expect(tiroir.queryByText("Minuscules, chiffres et _, une lettre en tête.")).toBeNull();
    const creer = tiroir.getByRole("button", { name: "Créer" });
    expect(creer.getAttribute("aria-disabled") ?? String(creer.hasAttribute("disabled"))).not.toBe(
      "true",
    );
  });
});
