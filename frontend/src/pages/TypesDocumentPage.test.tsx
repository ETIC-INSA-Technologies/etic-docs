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
} from "../test/rendu";
import type { TemplateDrive, TypeDocument } from "../types/api";

function type(modifications: Partial<TypeDocument> & { id: number; code: string }): TypeDocument {
  return {
    libelle: "Convention d'étude",
    famille: "contractuel",
    role_destinataire: "signataire",
    famille_libelle: "Contractuel",
    role_destinataire_libelle: "Signataire des documents légaux",
    template_drive_file_id: null,
    generable: false,
    contrats_generables: [],
    archive: false,
    accepte_avenants: false,
    types_parents_ids: [],
    types_avenant_ids: [],
    balises_ids: [],
    nature: null,
    reference: false,
    cible: modifications.famille === "intervenant" ? "intervenant" : "etude",
    templates_contrat: {},
    created_at: "2026-08-15T00:00:00Z",
    updated_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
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
  },
];

function routes(
  types: TypeDocument[] = [CE],
  {
    templates = () => reponseJson(TEMPLATES),
    ecritures,
  }: {
    templates?: () => Response;
    /** URL, méthode et corps de chaque écriture reçue. */
    ecritures?: { url: string; methode: string; corps: Record<string, unknown> }[];
  } = {},
): [string, (url: string, init?: RequestInit) => Response][] {
  return [
    // Avant `/types-document`, dont le fragment l'attraperait.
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

  it("marque un type de référence, qui s'archive mais ne se supprime pas", async () => {
    simulerApi(MEMBRE_MANAGE, routes([{ ...CE, nature: "CE", reference: true }]));
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("Référence")).toBeDefined();
    const menu = await ouvrirMenu("CE");
    expect(menu.getByRole("menuitem", { name: "Archiver" })).toBeDefined();
    expect(menu.queryByRole("menuitem", { name: "Supprimer" })).toBeNull();
  });

  it("supprime un type après confirmation", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click((await ouvrirMenu("CE")).getByRole("menuitem", { name: "Supprimer" }));
    const boite = within(await screen.findByRole("dialog"));
    expect(boite.getByText(/Supprimer le type CE/)).toBeDefined();
    fireEvent.click(boite.getByRole("button", { name: "Supprimer" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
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
    const boite = within(await screen.findByRole("dialog"));
    fireEvent.click(boite.getByRole("button", { name: "Supprimer" }));

    expect(await boite.findByText(/Refus : conflict/)).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });
});

describe("création d'un type", () => {
  it("crée un type qui reçoit des avenants, puis ouvre sa page", async () => {
    const ecritures: { url: string; methode: string; corps: Record<string, unknown> }[] = [];
    simulerApi(MEMBRE_MANAGE, routes([CE], { ecritures }));
    const { router } = rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Code"), { target: { value: "ac" } });
    fireEvent.change(modale.getByLabelText("Libellé"), { target: { value: "Accord cadre" } });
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
    fireEvent.change(modale.getByLabelText("Code"), { target: { value: "PC" } });
    fireEvent.change(modale.getByLabelText("Libellé"), { target: { value: "Proposition" } });
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    // Le refus s'affiche sous le champ fautif, pas dans l'état d'erreur commun.
    expect((await modale.findByRole("alert")).textContent).toBe("Refus : conflict.");
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("crée un avenant : ses parents parmi les types compatibles qui reçoivent des avenants", async () => {
    const ecritures: { url: string; methode: string; corps: Record<string, unknown> }[] = [];
    simulerApi(MEMBRE_MANAGE, routes([CE, RM], { ecritures }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Code"), { target: { value: "AV" } });
    fireEvent.change(modale.getByLabelText("Libellé"), { target: { value: "Avenant" } });
    fireEvent.click(modale.getByRole("radio", { name: /Est un avenant/ }));

    // Famille contractuelle : la CE est proposée, pas le RM (famille intervenant).
    const grille = within(modale.getByRole("group", { name: "Avenant de" }));
    expect(grille.queryByText("RM")).toBeNull();
    // Sans parent coché, rien ne se crée.
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(
      true,
    );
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
