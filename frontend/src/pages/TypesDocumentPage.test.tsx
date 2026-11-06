/**
 * Liste des types de documents — ADM-03, MET-04, MET-05, décision §15.15.
 *
 * Une liste à parcourir et à chercher : un clic ouvre la page du type, les actions rares
 * (archiver, supprimer) sont dans un menu par ligne, le template se lit en un badge. La
 * création demande l'essentiel, dont la place du type parmi les avenants.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { TypesDocumentPage } from "./TypesDocumentPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
  typeDocument,
} from "../test/rendu";
import type { TemplateDrive, TypeDocument } from "../types/api";

/** Ici, un type sans template : ni générable ni rattaché au Drive, sauf précision. */
function type(modifications: Partial<TypeDocument> & { id: number; code: string }): TypeDocument {
  return typeDocument({
    template_drive_file_id: null,
    generable: false,
    contrats_generables: [],
    ...modifications,
  });
}

const CE = type({ id: 1, code: "CE", accepte_avenants: true, balises_ids: [1, 2, 3] });
const RM = type({
  id: 2,
  code: "RM",
  libelle: "Récapitulatif de mission",
  famille: "intervenant",
  famille_libelle: "Intervenant",
  accepte_avenants: true,
});

const TEMPLATES: TemplateDrive[] = [
  {
    drive_file_id: "DRIVE-DOC-CE",
    nom: "Convention d'étude 2026",
    mime_type: "application/vnd.google-apps.document",
    type_libelle: "Google Docs",
    lien_drive: "https://drive.google.com/open?id=DRIVE-DOC-CE",
  },
];

const DOSSIER_TEMPLATES = "https://drive.google.com/open?id=DOSSIER-TEMPLATES";

function routes(
  types: TypeDocument[] = [CE],
  {
    templates = () => reponseJson(TEMPLATES),
    dossier = () => reponseJson({ lien_drive: DOSSIER_TEMPLATES }),
    ecritures,
  }: {
    templates?: () => Response;
    dossier?: () => Response;
    /** URL, méthode et corps de chaque écriture reçue. */
    ecritures?: { url: string; methode: string; corps: Record<string, unknown> }[];
  } = {},
): [string, (url: string, init?: RequestInit) => Response][] {
  return [
    // Du plus précis au plus général : le premier fragment trouvé dans l'URL répond.
    ["/types-document/templates/dossier", dossier],
    ["/types-document/templates", templates],
    [
      "/types-document",
      (url, init) => {
        if (init?.method && init.method !== "GET") {
          ecritures?.push({
            url,
            methode: init.method,
            corps: init.body ? (JSON.parse(String(init.body)) as Record<string, unknown>) : {},
          });
          return init.method === "POST"
            ? reponseJson(type({ id: 9, code: "AV", libelle: "Avenant" }), 201)
            : reponseJson(types[0]);
        }
        return reponseJson(types);
      },
    ],
  ];
}

async function ouvrirMenu(code: string) {
  fireEvent.click(await screen.findByRole("button", { name: `Actions sur le type ${code}` }));
  return within(screen.getByRole("menu"));
}

describe("liste des types de documents", () => {
  it("montre le minimum par défaut : code, libellé, template en badge, nombre de balises", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("CE")).toBeDefined();
    expect(screen.getByText("Convention d'étude")).toBeDefined();
    expect(screen.getByText("Aucun")).toBeDefined();
    expect(screen.getByText("3")).toBeDefined();
    // Famille et destinataire sont des colonnes facultatives, masquées par défaut.
    expect(screen.queryByText("Signataire des documents légaux")).toBeNull();
    // Une seule commande par ligne : le menu, pas trois liens côte à côte.
    expect(screen.queryByRole("button", { name: "Archiver" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Supprimer" })).toBeNull();
  });

  it("dit si le template est rattaché ou introuvable, sans afficher son nom", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes([
        { ...CE, template_drive_file_id: "DRIVE-DOC-CE" },
        { ...RM, template_drive_file_id: "DRIVE-DISPARU" },
      ]),
    );
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("Rattaché")).toBeDefined();
    expect(screen.getByText("Introuvable")).toBeDefined();
    expect(screen.queryByText("Convention d'étude 2026")).toBeNull();
  });

  it("nomme en infobulle le template de chaque contrat", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes(
        [{ ...CE, template_drive_file_id: "DRIVE-DOC-CE", templates_contrat: { BC: "DRIVE-DOC-BC" } }],
        {
          templates: () =>
            reponseJson([
              ...TEMPLATES,
              {
                drive_file_id: "DRIVE-DOC-BC",
                nom: "Bon de commande 2026",
                mime_type: "application/vnd.google-apps.document",
                type_libelle: "Google Docs",
                lien_drive: "https://drive.google.com/open?id=DRIVE-DOC-BC",
              },
            ]),
        },
      ),
    );
    rendrePage(<TypesDocumentPage />, "/types-document");

    const badge = await screen.findByText("Rattaché");
    expect(badge.getAttribute("title")).toBe("Convention d'étude 2026 · BC : Bon de commande 2026");
  });

  it("ouvre le dossier des templates, et un template rattaché d'un clic sur son badge", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes(
        [
          { ...CE, template_drive_file_id: "DRIVE-DOC-CE" },
          { ...RM, template_drive_file_id: "DRIVE-DOC-CE", templates_contrat: { BC: "DRIVE-DOC-BC" } },
        ],
        {
          templates: () =>
            reponseJson([
              ...TEMPLATES,
              { ...TEMPLATES[0], drive_file_id: "DRIVE-DOC-BC", nom: "Bon de commande 2026" },
            ]),
        },
      ),
    );
    const { router } = rendrePage(<TypesDocumentPage />, "/types-document");

    const dossier = await screen.findByRole("link", {
      name: "Dossier des templates (nouvel onglet)",
    });
    expect(dossier.getAttribute("href")).toBe(DOSSIER_TEMPLATES);
    expect(dossier.getAttribute("target")).toBe("_blank");
    const [unique, parContrat] = await screen.findAllByText("Rattaché");
    const lien = unique.closest("a");
    expect(lien?.getAttribute("href")).toBe("https://drive.google.com/open?id=DRIVE-DOC-CE");
    // Un par contrat : la page du type les nomme chacun, le badge n'en choisit pas un.
    expect(parContrat.closest("a")).toBeNull();

    // Le lien ouvre le template, pas la page du type.
    fireEvent.click(unique);
    expect(router.state.location.pathname).toBe("/types-document");
  });

  it("se passe du lien du dossier quand le Drive ne répond pas", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes([CE], { dossier: () => reponseErreur("external_service_unavailable", 502) }),
    );
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("CE")).toBeDefined();
    expect(screen.queryByRole("link", { name: /^Dossier des templates/ })).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("ne prétend pas un template introuvable quand le Drive ne répond pas", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routes([{ ...CE, template_drive_file_id: "DRIVE-DOC-CE" }], {
        templates: () => reponseErreur("external_service_unavailable", 502),
      }),
    );
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("Associé")).toBeDefined();
    expect(screen.queryByText("Introuvable")).toBeNull();
  });

  it("ouvre la page du type d'un clic sur la ligne", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    const { router } = rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByText("CE"));

    await waitFor(() => expect(router.state.location.pathname).toBe("/types-document/1"));
  });

  it("cherche par code ou libellé", async () => {
    simulerApi(MEMBRE_MANAGE, routes([CE, RM]));
    rendrePage(<TypesDocumentPage />, "/types-document?recherche=mission");

    expect(await screen.findByText("RM")).toBeDefined();
    expect(screen.queryByText("CE")).toBeNull();
  });

  it("cherche aussi par le code affiché", async () => {
    const CEAV = type({ id: 3, code: "CEAV", code_affiche: "CE AV", libelle: "Avenant" });
    simulerApi(MEMBRE_MANAGE, routes([CE, CEAV]));
    rendrePage(<TypesDocumentPage />, "/types-document?recherche=ce%20av");

    expect(await screen.findByText("CE AV")).toBeDefined();
    expect(screen.queryByText("CE")).toBeNull();
  });

  it("archive un type depuis son menu, sans le supprimer", async () => {
    const ecritures: { url: string; methode: string; corps: Record<string, unknown> }[] = [];
    simulerApi(MEMBRE_MANAGE, routes([CE], { ecritures }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click((await ouvrirMenu("CE")).getByRole("menuitem", { name: "Archiver" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({ methode: "PATCH", corps: { archive: true } });
  });

  it("marque un type archivé et propose de le désarchiver", async () => {
    simulerApi(MEMBRE_MANAGE, routes([{ ...CE, archive: true }]));
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("Archivé")).toBeDefined();
    expect((await ouvrirMenu("CE")).getByRole("menuitem", { name: "Désarchiver" })).toBeDefined();
  });

  it("dit l'origine d'un type à la demande ; un type de référence s'archive mais ne se supprime pas", async () => {
    simulerApi(MEMBRE_MANAGE, routes([{ ...CE, nature: "CE", reference: true }]));
    rendrePage(<TypesDocumentPage />, "/types-document");

    // Presque tous les types sont de référence : pas de badge sur chaque ligne (R16).
    await screen.findByText("Convention d'étude");
    expect(screen.queryByText("Référence")).toBeNull();
    const menu = await ouvrirMenu("CE");
    expect(menu.getByRole("menuitem", { name: "Archiver" })).toBeDefined();
    // Comme sur la page du type : visible, verrouillée, avec sa raison (R2).
    const supprimer = menu.getByRole("menuitem", { name: /^Supprimer/ });
    expect(supprimer.getAttribute("aria-disabled")).toBe("true");
    expect(supprimer.textContent).toContain("ne se supprime pas");
  });

  it("supprime un type après confirmation", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click((await ouvrirMenu("CE")).getByRole("menuitem", { name: "Supprimer" }));
    const boite = within(await screen.findByRole("alertdialog"));
    expect(boite.getByText(/Le type CE — Convention d'étude/)).toBeDefined();
    fireEvent.click(boite.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(
      simulation.appels.some(
        (appel) => appel.methode === "DELETE" && appel.url.endsWith("/types-document/1"),
      ),
    ).toBe(true);
  });

  it("garde la confirmation ouverte sur le refus d'un type encore utilisé", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/types-document/1",
        (_url, init) =>
          init?.method === "DELETE"
            ? reponseErreur("conflict", 409, { raison: "type_utilise", nb_documents: 2 })
            : reponseJson(CE),
      ],
      ...routes(),
    ]);
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click((await ouvrirMenu("CE")).getByRole("menuitem", { name: "Supprimer" }));
    const boite = within(await screen.findByRole("alertdialog"));
    fireEvent.click(boite.getByRole("button", { name: "Supprimer" }));

    expect(await boite.findByText(/Refus : conflict/)).toBeDefined();
    expect(screen.getByRole("alertdialog")).toBeDefined();
  });
});

describe("création d'un type", () => {
  it("crée un type qui reçoit des avenants, puis ouvre sa page", async () => {
    const ecritures: { url: string; methode: string; corps: Record<string, unknown> }[] = [];
    simulerApi(MEMBRE_MANAGE, routes([CE], { ecritures }));
    const { router } = rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText(/^Code/), { target: { value: "ac" } });
    fireEvent.change(modale.getByLabelText(/^Libellé/), { target: { value: "Accord cadre" } });
    fireEvent.click(modale.getByRole("radio", { name: /Reçoit des avenants/ }));
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    await waitFor(() => expect(router.state.location.pathname).toBe("/types-document/9"));
    expect(ecritures).toHaveLength(1);
    expect(ecritures[0].corps).toMatchObject({
      code: "ac",
      libelle: "Accord cadre",
      accepte_avenants: true,
    });
  });

  it("dit sous le code qu'il appartient à un type de référence", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/types-document",
        (_url, init) =>
          init?.method === "POST"
            ? reponseErreur("conflict", 409, { raison: "code_reserve", code: "PC" })
            : reponseJson([CE]),
      ],
      ...routes([CE]),
    ]);
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText(/^Code/), { target: { value: "PC" } });
    fireEvent.change(modale.getByLabelText(/^Libellé/), { target: { value: "Proposition" } });
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    // Le refus s'affiche sous le champ fautif, pas dans un bandeau d'erreur commun.
    expect(await modale.findByText("Refus : conflict.")).toBeDefined();
    await waitFor(() =>
      expect(modale.getByLabelText(/^Code/).getAttribute("aria-invalid")).toBe("true"),
    );
    expect(modale.queryByRole("alert")).toBeNull();
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("crée un avenant : ses parents parmi les types compatibles qui reçoivent des avenants", async () => {
    const ecritures: { url: string; methode: string; corps: Record<string, unknown> }[] = [];
    simulerApi(MEMBRE_MANAGE, routes([CE, RM], { ecritures }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText(/^Code/), { target: { value: "AV" } });
    fireEvent.change(modale.getByLabelText(/^Libellé/), { target: { value: "Avenant" } });
    fireEvent.click(modale.getByRole("radio", { name: /Est un avenant/ }));

    // Famille contractuelle : la CE est proposée, pas le RM (famille intervenant).
    const grille = within(modale.getByRole("group", { name: /^Avenant de/ }));
    expect(grille.queryByText("RM")).toBeNull();
    // Sans parent coché, rien ne se crée.
    const creer = modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement;
    expect(creer.disabled || creer.getAttribute("aria-disabled") === "true").toBe(true);
    fireEvent.click(grille.getByRole("checkbox"));
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    // Une seule écriture : l'avenant naît lié, rien ne peut rester à moitié configuré.
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toMatchObject({
      methode: "POST",
      corps: { code: "AV", accepte_avenants: false, types_parents_ids: [1] },
    });
  });
});
