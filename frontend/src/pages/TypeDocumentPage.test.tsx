/**
 * Page d'un type de document — ADM-03, décision §15.15 : ses informations, ses balises
 * (choisies dans le référentiel, comparées au template), sa place parmi les avenants.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TypeDocumentPage } from "./TypeDocumentPage";
import {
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
  sources: [],
  formats_propriete: ["texte", "montant", "date"],
};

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

const DOSSIER_TEMPLATES = "https://drive.google.com/open?id=DOSSIER-TEMPLATES";

type Ecriture = { url: string; methode: string; corps: Record<string, unknown> };

function routes({
  types = [CE, AV, RM],
  referentiel = [NUMERO, CLIENT, ADRESSE_INTERVENANT, RANG],
  template = { cles: [], constats: [], constats_signature: [] },
  avenants = () => reponseJson(CE),
  ecritures,
}: {
  types?: TypeDocument[];
  /** Le référentiel des balises ; la sélection du type se lit sur `balises_ids`. */
  referentiel?: Balise[];
  template?: BalisesTemplate;
  avenants?: () => Response;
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
    ["/api/v1/balises", () => reponseJson(referentiel)],
    [
      "/types-document",
      (url, init) => {
        if (init?.method && init.method !== "GET") {
          noter(url, init);
          return reponseJson(types[0]);
        }
        return reponseJson(types);
      },
    ],
  ];
}

function rendre(id = 1) {
  return rendrePage(<TypeDocumentPage />, `/types-document/${id}`, "types-document/:id");
}

describe("page d'un type de document", () => {
  it("présente le type et ses trois onglets", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    expect(await screen.findByRole("heading", { name: "Convention d'étude" })).toBeDefined();
    expect(screen.getByRole("tab", { name: "Informations" })).toBeDefined();
    expect(screen.getByRole("tab", { name: "Balises (1)" })).toBeDefined();
    expect(screen.getByRole("tab", { name: "Avenants" })).toBeDefined();
  });

  it("dit qu'un type inconnu est introuvable", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre(42);

    expect(await screen.findByText("Type introuvable")).toBeDefined();
  });

  it("n'envoie que les informations modifiées, code figé", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    const code = await screen.findByLabelText<HTMLInputElement>("Code");
    expect(code.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Libellé"), {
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
  });

  it("présente un type de référence : badge, famille figée, pas de suppression", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({ types: [{ ...CE, nature: "CE", reference: true }, AV, RM] }),
    );
    rendre();

    expect(await screen.findByText("Référence")).toBeDefined();
    expect(screen.getByLabelText<HTMLSelectElement>("Famille").disabled).toBe(true);
    expect(screen.getByLabelText<HTMLSelectElement>("Destinataire par défaut").disabled).toBe(
      false,
    );
    fireEvent.click(screen.getByRole("button", { name: "Actions sur le type CE" }));
    expect(await screen.findByRole("menuitem", { name: "Archiver" })).toBeDefined();
    expect(screen.queryByRole("menuitem", { name: "Supprimer" })).toBeNull();
  });

  it("montre un seul template pour tous les contrats tant que la case n'est pas cochée", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    const champ = await screen.findByLabelText<HTMLSelectElement>(
      "Template pour tous les contrats",
    );
    await waitFor(() => expect(champ.value).toBe("DRIVE-DOC-CE"));
    expect(
      screen.getByLabelText<HTMLInputElement>("Le template dépend du type de contrat").checked,
    ).toBe(false);
    expect(screen.queryByLabelText("Bon de commande (BC)")).toBeNull();
  });

  it("ouvre le template choisi dans le Drive", async () => {
    // Le nom du lien dit quel sélecteur il suit : il y en a un par contrat.
    const OUVRIR = "Ouvrir le template, Template pour tous les contrats";
    simulerApi(MEMBRE_MANAGE, routes());
    rendre();

    const ouvrir = await screen.findByRole("link", { name: OUVRIR });
    expect(ouvrir.getAttribute("href")).toBe("https://drive.google.com/open?id=DRIVE-DOC-CE");
    // Le dossier des templates s'ouvre depuis la liste des types, pas d'ici.
    expect(screen.queryByRole("link", { name: "Dossier des templates" })).toBeNull();

    // Le lien suit le choix, avant même l'enregistrement.
    const champ = screen.getByLabelText<HTMLSelectElement>("Template pour tous les contrats");
    fireEvent.change(champ, { target: { value: "DRIVE-DOC-BC" } });
    expect(
      screen.getByRole("link", { name: OUVRIR }).getAttribute("href"),
    ).toBe("https://drive.google.com/open?id=DRIVE-DOC-BC");
    fireEvent.change(champ, { target: { value: "" } });
    expect(screen.queryByRole("link", { name: OUVRIR })).toBeNull();
  });

  it("cocher la case reprend le template dans chaque contrat, sans rien modifier", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    await screen.findByLabelText("Template pour tous les contrats");
    fireEvent.click(screen.getByLabelText("Le template dépend du type de contrat"));

    expect(screen.queryByLabelText("Template pour tous les contrats")).toBeNull();
    const bc = screen.getByLabelText<HTMLSelectElement>("Bon de commande (BC)");
    expect(bc.value).toBe("DRIVE-DOC-CE");
    expect(screen.getByLabelText<HTMLSelectElement>("Convention cadre (CC)").value).toBe(
      "DRIVE-DOC-CE",
    );
    // Chaque contrat retient le même template qu'avant : rien à enregistrer.
    const enregistrer = screen.getByRole<HTMLButtonElement>("button", { name: "Enregistrer" });
    expect(enregistrer.disabled).toBe(true);

    await within(bc).findByRole("option", { name: "Bon de commande 2026" });
    fireEvent.change(bc, { target: { value: "DRIVE-DOC-BC" } });
    fireEvent.click(enregistrer);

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

    const ce = await screen.findByLabelText<HTMLSelectElement>("Convention d'étude (CE)");
    // Le contrat sans template propre affiche celui qu'il retient : celui du type.
    await waitFor(() => expect(ce.value).toBe("DRIVE-DOC-CE"));
    expect(screen.getByLabelText<HTMLSelectElement>("Bon de commande (BC)").value).toBe(
      "DRIVE-DOC-BC",
    );

    fireEvent.change(screen.getByLabelText("Libellé"), { target: { value: "Convention" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Les templates ne changent pas : ils ne partent pas.
    expect(ecritures[0].corps).toEqual({ libelle: "Convention" });
  });

  it("recocher après avoir choisi un template pour tous le reprend dans chaque contrat", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes({ types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    );
    rendre();

    await screen.findByLabelText("Bon de commande (BC)");
    const caseContrat = screen.getByLabelText("Le template dépend du type de contrat");
    fireEvent.click(caseContrat);
    const champ = screen.getByLabelText<HTMLSelectElement>("Template pour tous les contrats");
    await within(champ).findByRole("option", { name: "Bon de commande 2026" });
    fireEvent.change(champ, { target: { value: "DRIVE-DOC-BC" } });
    fireEvent.click(caseContrat);

    expect(screen.getByLabelText<HTMLSelectElement>("Convention d'étude (CE)").value).toBe(
      "DRIVE-DOC-BC",
    );
  });

  it("ne laisse pas basculer quand la liste des templates est injoignable", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/types-document/templates", () => reponseJson({ detail: "drive" }, 502)],
      ...routes(),
    ]);
    rendre();

    await screen.findByRole("button", { name: "Réessayer" });
    expect(
      screen.getByLabelText<HTMLInputElement>("Le template dépend du type de contrat").disabled,
    ).toBe(true);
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

    const champ = await screen.findByLabelText<HTMLSelectElement>("Convention cadre (CC)");
    await waitFor(() => expect(champ.value).toBe("DRIVE-DOC-CE"));
    expect(
      within(champ).getByRole("option", { name: "Aucun — type non proposé pour ce contrat" }),
    ).toBeDefined();
    fireEvent.change(champ, { target: { value: "" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ templates_contrat: { CC: null } });
  });

  it("décocher la case reprend le template d'un contrat pour tous", async () => {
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
    fireEvent.click(screen.getByLabelText("Le template dépend du type de contrat"));
    const champ = screen.getByLabelText<HTMLSelectElement>("Template pour tous les contrats");
    await waitFor(() => expect(champ.value).toBe("DRIVE-DOC-BC"));
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({
      template_drive_file_id: "DRIVE-DOC-BC",
      templates_contrat: { BC: null },
    });
  });
});

describe("onglet Avenants", () => {
  it("choisit les avenants qui complètent un type qui en reçoit", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Avenants" }));
    const panneau = within(screen.getByRole("tabpanel", { name: "Avenants" }));
    expect((panneau.getByRole("radio", { name: /Reçoit des avenants/ }) as HTMLInputElement).checked).toBe(true);
    // Deux colonnes de types compatibles : AV, pas le RM (famille intervenant).
    const grille = within(panneau.getByRole("group", { name: "Avenants qui le complètent" }));
    expect(grille.queryByText("RM")).toBeNull();
    fireEvent.click(grille.getByRole("checkbox"));
    fireEvent.click(panneau.getByRole("button", { name: "Enregistrer" }));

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

    fireEvent.click(await screen.findByRole("tab", { name: "Avenants" }));
    const panneau = within(screen.getByRole("tabpanel", { name: "Avenants" }));
    fireEvent.click(panneau.getByRole("radio", { name: /Aucun/ }));
    fireEvent.click(panneau.getByRole("button", { name: "Enregistrer" }));

    expect(await panneau.findByText(/Refus : conflict/)).toBeDefined();
  });
});

describe("onglet Balises", () => {
  it("liste les balises du type et en retire une d'un geste", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    expect(within(await screen.findByRole("table")).getByText("{{numero}}")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Retirer {{numero}} de ce type" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({ methode: "PUT", corps: { balise_ids: [] } });
  });

  it("trie par clé, garde celles qu'un template écrit, et la comparaison ouverte nomme les autres", async () => {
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

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (2)" }));
    const retirerNumero = await screen.findByRole("button", {
      name: "Retirer {{numero}} de ce type",
    });
    await waitFor(() => expect(retirerNumero.hasAttribute("disabled")).toBe(true));
    expect(retirerNumero.getAttribute("title")).toMatch(/retirez-la d'abord du template/);
    expect(retirerNumero.getAttribute("aria-describedby")).toBe("balise-ecrite-1");

    const lignes = screen.getAllByRole("row").slice(1);
    expect(lignes.map((ligne) => ligne.textContent?.match(/\{\{(\w+)\}\}/)?.[1])).toEqual([
      "client_nom",
      "numero",
    ]);
    // Ouverte d'office : c'est elle, et non la liste, qui nomme la balise sans emploi.
    const absentes = (await screen.findByText("Employées, absentes du template (1)")).closest(
      "section",
    )!;
    expect(within(absentes).getByText("{{client_nom}}")).toBeDefined();

    fireEvent.click(screen.getByRole("button", { name: "Retirer {{client_nom}} de ce type" }));
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({ methode: "PUT", corps: { balise_ids: [1] } });
  });

  it("ajoute des balises du référentiel, sans celles que le type ne remplirait pas", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, routes({ ecritures }));
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Ajouter des balises" }));
    const modale = within(screen.getByRole("dialog"));
    expect(await modale.findByText("{{client_nom}}")).toBeDefined();
    // Déjà employée, ou d'intervenant sur une convention : non proposée.
    expect(modale.queryByText("{{numero}}")).toBeNull();
    expect(modale.queryByText("{{adresse_intervenant}}")).toBeNull();
    // Le rang d'un avenant, sur une CE qui n'en est pas un : non proposé non plus.
    expect(modale.queryByText("{{rang}}")).toBeNull();

    fireEvent.click(modale.getByRole("checkbox"));
    fireEvent.click(modale.getByRole("button", { name: "Ajouter (1)" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ balise_ids: [1, 2] });
  });

  it("enchaîne deux gestes sans que le second efface le premier", async () => {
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

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));
    fireEvent.click(await screen.findByRole("button", { name: "Les ajouter" }));
    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Aussitôt après : {{numero}}, absente du template, se retire — de la sélection qui vient
    // d'être enregistrée, pas de celle d'avant.
    const retirer = await screen.findByRole("button", { name: "Retirer" });
    await waitFor(() => expect((retirer as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(retirer);

    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures[0].corps).toEqual({ balise_ids: [1, 2] });
    expect(ecritures[1].corps).toEqual({ balise_ids: [2] });
  });

  it("compare au template : nomme ses marqueurs à corriger", async () => {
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

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

    expect(await screen.findByText(message)).toBeDefined();
    expect(screen.getByText("Dans le template, à corriger (1)")).toBeDefined();
    expect(screen.queryByText(/concordent/)).toBeNull();
  });

  it("compare au template : signale à part une directive de signature manquante (SIG-03)", async () => {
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

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

    expect(await screen.findByText(message)).toBeDefined();
    expect(screen.getByText("Signature électronique, à compléter (1)")).toBeDefined();
    // Non bloquant : les balises, elles, concordent toujours.
    expect(screen.getByText(/concordent/)).toBeDefined();
  });

  it("compare au template : ajoute ce qu'il écrit, propose de créer l'inconnu", async () => {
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
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

    expect(await screen.findByText("{{date_debut}}")).toBeDefined();
    expect(screen.getByRole("button", { name: "Créer" })).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Les ajouter" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ balise_ids: [1, 2] });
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
            url.includes("type_contrat=BC") ? { cles: [] } : { cles: [{ cle: "numero", balise_id: 1 }] },
          );
        },
      ],
      ...routes({ types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

    // Le template du type ne sert plus qu'aux contrats sans template propre.
    expect(
      await screen.findByRole("heading", {
        name: "Template pour : Convention d'étude, Convention cadre",
      }),
    ).toBeDefined();
    expect(screen.getByRole("heading", { name: "Template pour : Bon de commande" })).toBeDefined();
    expect(await screen.findByText("Employées, absentes du template (1)")).toBeDefined();
    expect(screen.getAllByText(/concordent/)).toHaveLength(1);
    // {{numero}} sert au template du type : la retirer depuis le bloc BC l'ôterait aux deux.
    expect(screen.queryByRole("button", { name: "Retirer" })).toBeNull();
    expect(lus.some((url) => url.includes("type_contrat=BC"))).toBe(true);
    expect(lus.some((url) => !url.includes("type_contrat"))).toBe(true);
  });

  it("nomme les balises qu'aucun des templates n'écrit, et les retire", async () => {
    const ecritures: Ecriture[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        () => reponseJson({ cles: [], constats: [], constats_signature: [] }),
      ],
      ...routes({
        ecritures,
        types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM],
      }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

    expect(await screen.findByText("Employées par aucun template (1)")).toBeDefined();
    const retirer = await screen.findByRole("button", { name: "Retirer" });
    await waitFor(() => expect((retirer as HTMLButtonElement).disabled).toBe(false));
    fireEvent.click(retirer);
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0].corps).toEqual({ balise_ids: [] });
  });

  it("n'annonce aucune balise sans emploi quand un template l'écrit", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        (url) =>
          reponseJson(
            url.includes("type_contrat=BC") ? { cles: [{ cle: "numero", balise_id: 1 }] } : { cles: [] },
          ),
      ],
      ...routes({ types: [{ ...CE, templates_contrat: { BC: "DRIVE-DOC-BC" } }, AV, RM] }),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

    expect(await screen.findByText("Employées, absentes du template (1)")).toBeDefined();
    expect(screen.queryByText(/Employées par aucun template/)).toBeNull();
  });

  it("n'annonce aucune balise sans emploi avec un seul template", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ template: { cles: [], constats: [], constats_signature: [] } }));
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    fireEvent.click(await screen.findByRole("button", { name: "Comparer au template" }));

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
          return reponseJson({ cles: [{ cle: "numero", balise_id: 1 }] });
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

    // Ouverte d'office : l'onglet et la comparaison partagent les mêmes lectures.
    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));

    expect(
      await screen.findByRole("heading", { name: "Template pour : Convention d'étude" }),
    ).toBeDefined();
    expect(
      screen.getByRole("heading", { name: "Template pour : Convention cadre, Bon de commande" }),
    ).toBeDefined();
    expect(await screen.findByText(/^Relu à /)).toBeDefined();
    expect(lus).toHaveLength(2);
  });

  it("relit les templates à chaque « Comparer au template », et le montre", async () => {
    let lus = 0;
    simulerApi(MEMBRE_MANAGE, [
      [
        "/balises-template",
        () => {
          lus += 1;
          return reponseJson({ cles: [{ cle: "numero", balise_id: 1 }] });
        },
      ],
      ...routes(),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    expect(await screen.findByText(/^Relu à /)).toBeDefined();
    expect(lus).toBe(1);

    // Déjà ouverte, résultat identique : la relecture a lieu, et l'en-tête le dit.
    fireEvent.click(screen.getByRole("button", { name: "Comparer au template" }));
    expect(await screen.findByText("Lecture du template…")).toBeDefined();
    expect(await screen.findByText(/^Relu à /)).toBeDefined();
    expect(lus).toBe(2);
  });

  it("attend la première lecture sur une seule ligne, pas un squelette de tableau", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/balises-template", () => reponseJson({ cles: [{ cle: "numero", balise_id: 1 }] })],
      ...routes(),
    ]);
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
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

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    const bouton = await screen.findByRole("button", { name: "Comparer au template" });
    expect((bouton as HTMLButtonElement).disabled).toBe(false);
  });

  it("ne compare pas un type sans template", async () => {
    simulerApi(MEMBRE_MANAGE, routes({ types: [{ ...CE, template_drive_file_id: null }] }));
    rendre();

    fireEvent.click(await screen.findByRole("tab", { name: "Balises (1)" }));
    const bouton = await screen.findByRole("button", { name: "Comparer au template" });
    expect((bouton as HTMLButtonElement).disabled).toBe(true);
  });
});
