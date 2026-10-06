/**
 * Référentiel des types de documents — ADM-03, MET-04, MET-05.
 *
 * Critère d'acceptation : « création, modification, archivage et suppression d'un
 * type ; association d'un template existant du Drive ; liste des balises éditable
 * et persistée ». La suppression d'un type encore utilisé est refusée par le serveur.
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
import type { Balise, SourceBalise, TemplateDrive, TypeDocument } from "../types/api";

const TYPE = {
  id: 1,
  code: "CE",
  libelle: "Convention d'étude",
  famille: "contractuel",
  role_destinataire: "signataire",
  famille_libelle: "Contractuel",
  role_destinataire_libelle: "Signataire des documents légaux",
  template_drive_file_id: null,
  generable: false,
  archive: false,
  created_at: "2026-08-15T00:00:00Z",
  updated_at: "2026-08-15T00:00:00Z",
  // `satisfies` confronte la forme au contrat généré : un champ ajouté ou renommé côté API
  // casse la compilation ici au lieu de laisser les tests tourner sur une forme périmée.
} satisfies TypeDocument;

/**
 * Catalogue des sources (ADM-03, GEN-02) : ce que l'écran propose en liste déroulante.
 * Deux entrées suffisent à couvrir ce qui compte — une donnée à format unique et une liste
 * indexable, qui fait apparaître le rang.
 */
const SOURCES: SourceBalise[] = [
  {
    chemin: "client.nom",
    libelle: "Nom du client",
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
    chemin: "phases",
    libelle: "Phases de l'étude",
    origine: "phasage",
    origine_libelle: "Phasage technique",
    format_defaut: "liste",
    formats_admis: ["liste"],
    liste: true,
    intervenant: false,
    indexable: true,
    formats_admis_element: ["texte"],
    format_defaut_element: "texte",
  },
];

/**
 * Templates servis par le Drive (ADM-03) : ce que l'écran propose en liste déroulante. Un
 * Google Docs et un Google Slides — les deux seuls formats que le serveur liste, et les deux
 * groupes de la liste.
 */
const TEMPLATES: TemplateDrive[] = [
  {
    drive_file_id: "DRIVE-DOC-CE",
    nom: "Convention d'étude 2026",
    mime_type: "application/vnd.google-apps.document",
    type_libelle: "Google Docs",
  },
  {
    drive_file_id: "DRIVE-SLIDES-PC",
    nom: "Proposition commerciale",
    mime_type: "application/vnd.google-apps.presentation",
    type_libelle: "Google Slides",
  },
];

function balise(modifications: Partial<Balise> & { cle: string }): Balise {
  return {
    id: 1,
    type_document_id: 1,
    description: null,
    source: null,
    format: "texte",
    format_libelle: "Texte",
    ordre: 0,
    created_at: "2026-08-15T00:00:00Z",
    ...modifications,
  };
}

function routes(
  balises: Balise[] = [],
  {
    type = TYPE,
    templates = () => reponseJson(TEMPLATES),
    ecritures,
  }: {
    /** Le type du référentiel, pour en varier le template associé. */
    type?: TypeDocument;
    /** Réponse de la liste des templates du Drive — un 502 simule Google qui ne répond pas. */
    templates?: () => Response;
    /** Corps JSON de chaque écriture reçue, quand un test doit vérifier ce qui est ENVOYÉ. */
    ecritures?: Record<string, unknown>[];
  } = {},
): [string, (url: string, init?: RequestInit) => Response][] {
  return [
    // Déclaré AVANT `/balises` : le catalogue n'est pas la liste des balises d'un type.
    ["/sources-balises", () => reponseJson(SOURCES)],
    // Déclaré AVANT `/types-document`, dont le fragment l'attraperait : la liste des
    // templates du Drive n'est pas celle des types.
    ["/types-document/templates", templates],
    ["/balises", () => reponseJson(balises)],
    [
      "/types-document",
      (_url, init) => {
        if (init?.body) ecritures?.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        return init && init.method !== "GET" ? reponseJson(type) : reponseJson([type]);
      },
    ],
  ];
}

describe("référentiel des types de documents", () => {
  it("affiche le référentiel et son rôle MÉTIER (MET-04, §5.2)", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("CE")).toBeDefined();
    expect(screen.getByText("Signataire des documents légaux")).toBeDefined();
    // Le nom interne HubSpot ne sort jamais côté front (MET-03).
    expect(screen.queryByText(/signataire_decideur/)).toBeNull();
  });

  it("archive un type sans le supprimer (ADM-03)", async () => {
    const ecritures: Record<string, unknown>[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, routes([], { ecritures }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Archiver" }));

    await waitFor(() => expect(ecritures).toEqual([{ archive: true }]));
    expect(simulation.appels.every((appel) => appel.methode !== "DELETE")).toBe(true);
  });

  it("propose de désarchiver un type archivé", async () => {
    simulerApi(MEMBRE_MANAGE, routes([], { type: { ...TYPE, archive: true } }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByRole("button", { name: "Désarchiver" })).toBeDefined();
    expect(screen.getByText("Archivé")).toBeDefined();
  });

  it("supprime un type après confirmation, sans ouvrir sa modification", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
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
            : reponseJson(TYPE),
      ],
      ...routes(),
    ]);
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Supprimer" }));
    const boite = within(await screen.findByRole("dialog"));
    fireEvent.click(boite.getByRole("button", { name: "Supprimer" }));

    expect(await boite.findByText(/Refus : conflict/)).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("crée un type depuis le formulaire (ADM-03)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau type" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Code"), { target: { value: "BC" } });
    fireEvent.change(modale.getByLabelText("Libellé affiché"), {
      target: { value: "Bon de commande" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.methode === "POST")).toBe(true),
    );
  });

  it("fige le code à la modification (le changer romprait les documents classés)", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    // Pas de bouton « Modifier » : c'est la ligne elle-même qui ouvre le type.
    fireEvent.click(await screen.findByText("CE"));
    const modale = within(screen.getByRole("dialog"));

    expect((modale.getByLabelText("Code") as HTMLInputElement).disabled).toBe(true);
    expect((modale.getByLabelText("Code") as HTMLInputElement).value).toBe("CE");
  });

  it("associe un template CHOISI dans la liste du Drive, jamais saisi (ADM-03)", async () => {
    const ecritures: Record<string, unknown>[] = [];
    simulerApi(MEMBRE_MANAGE, routes([], { ecritures }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByText("CE"));
    const modale = within(screen.getByRole("dialog"));
    const champ = await modale.findByLabelText<HTMLSelectElement>("Template Drive");

    // Une liste déroulante, pas un champ de saisie : c'est l'identifiant tapé à la main
    // qu'ADM-03 supprime.
    expect(champ.tagName).toBe("SELECT");
    // Les templates sont nommés et groupés par format — le type MIME ne sort jamais.
    expect(modale.getByRole("group", { name: "Google Docs" })).toBeDefined();
    expect(modale.getByRole("group", { name: "Google Slides" })).toBeDefined();
    expect(modale.getByRole("option", { name: "Convention d'étude 2026" })).toBeDefined();
    expect(modale.getByRole("option", { name: "Aucun template" })).toBeDefined();

    fireEvent.change(champ, { target: { value: "DRIVE-SLIDES-PC" } });
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]["template_drive_file_id"]).toBe("DRIVE-SLIDES-PC");
  });

  it("affiche le NOM du template associé, pas son identifiant Drive", async () => {
    const type = { ...TYPE, template_drive_file_id: "DRIVE-DOC-CE" };
    simulerApi(MEMBRE_MANAGE, routes([], { type }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("Convention d'étude 2026")).toBeDefined();
    expect(screen.queryByText("DRIVE-DOC-CE")).toBeNull();
  });

  it("signale un template disparu du Drive sans l'effacer (ADM-03)", async () => {
    // Le type désigne un fichier que le Drive ne propose plus : déplacé, mis à la corbeille
    // ou supprimé depuis son association.
    const type = { ...TYPE, template_drive_file_id: "DRIVE-DISPARU" };
    const ecritures: Record<string, unknown>[] = [];
    simulerApi(MEMBRE_MANAGE, routes([], { type, ecritures }));
    rendrePage(<TypesDocumentPage />, "/types-document");

    // Ni « aucun » ni un silence : la liste le dit.
    expect(await screen.findByText("Introuvable dans le Drive")).toBeDefined();

    fireEvent.click(screen.getByText("CE"));
    const modale = within(screen.getByRole("dialog"));
    const champ = await modale.findByLabelText<HTMLSelectElement>("Template Drive");

    // L'association reste sélectionnée et signalée fautive, au lieu de retomber sur
    // « Aucun template » — ce qui l'effacerait au premier enregistrement. Attendu que la
    // liste soit là : avant elle, l'écran ne sait pas encore que le fichier a disparu.
    await waitFor(() => expect(champ.disabled).toBe(false));
    expect(champ.value).toBe("DRIVE-DISPARU");
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    expect(modale.getByText(/n'est plus dans le dossier Templates/)).toBeDefined();

    // Enregistrer un autre champ ne détache pas le template : il n'est pas envoyé.
    fireEvent.change(modale.getByLabelText("Libellé affiché"), {
      target: { value: "Convention" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).not.toHaveProperty("template_drive_file_id");
    expect(ecritures[0]["libelle"]).toBe("Convention");
  });

  it("reste utilisable quand le Drive ne répond pas (ADM-03, NFR-06)", async () => {
    const type = { ...TYPE, template_drive_file_id: "DRIVE-DOC-CE" };
    const ecritures: Record<string, unknown>[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routes([], {
        type,
        ecritures,
        templates: () =>
          reponseErreur("external_service_unavailable", 502, { service: "drive" }),
      }),
    );
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByText("CE"));
    const modale = within(screen.getByRole("dialog"));

    // Pas de liste, et surtout pas de champ de saisie en secours.
    await waitFor(() =>
      expect(modale.getByText(/liste des templates est indisponible/)).toBeDefined(),
    );
    expect(modale.queryByLabelText("Template Drive")).toBeNull();

    // Un membre doit pouvoir corriger un libellé alors que Google tousse — et le template
    // déjà associé n'est pas envoyé, donc ni revérifié ni effacé.
    fireEvent.change(modale.getByLabelText("Libellé affiché"), {
      target: { value: "Convention d'étude signée" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({
      libelle: "Convention d'étude signée",
      famille: "contractuel",
      role_destinataire: "signataire",
    });
  });

  it("configure une balise avec sa source et son format (ADM-03, §8.3)", async () => {
    // La source est CHOISIE dans le catalogue : l'écran n'offre pas de champ libre, et le
    // corps envoyé porte le chemin, le format et l'ordre d'affichage.
    let envoye: unknown = null;
    simulerApi(MEMBRE_MANAGE, [
      ["/sources-balises", () => reponseJson(SOURCES)],
      [
        "/balises",
        (_url, init) => {
          if (init?.method === "PUT") envoye = JSON.parse(String(init.body));
          return reponseJson([]);
        },
      ],
      ...routes().slice(2),
    ]);
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Balises" }));
    fireEvent.click(await screen.findByRole("button", { name: "Ajouter une balise" }));
    fireEvent.change(screen.getByLabelText("Clé"), { target: { value: "client_nom" } });
    // Le menu propose les libellés lisibles du catalogue, jamais les chemins.
    fireEvent.change(screen.getByLabelText("Donnée affichée"), {
      target: { value: "client.nom" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer les balises" }));

    await waitFor(() => expect(envoye).not.toBeNull());
    expect(envoye).toEqual({
      balises: [
        {
          cle: "client_nom",
          description: null,
          source: "client.nom",
          format: "texte",
          ordre: 0,
        },
      ],
    });
  });

  it("limite les formats à ceux que la source admet, et demande le rang d'une liste", async () => {
    simulerApi(MEMBRE_MANAGE, routes());
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Balises" }));
    fireEvent.click(await screen.findByRole("button", { name: "Ajouter une balise" }));

    // Sans source, rien n'est vérifiable : les quatre formats restent proposés.
    const format = screen.getByLabelText("Format") as HTMLSelectElement;
    expect(format.options).toHaveLength(4);
    expect(screen.queryByLabelText("Rang")).toBeNull();

    fireEvent.change(screen.getByLabelText("Donnée affichée"), { target: { value: "phases" } });
    // Une liste n'admet que le format « Liste », et se laisse désigner un élément par son rang.
    expect([...format.options].map((option) => option.value)).toEqual(["liste"]);
    expect(screen.getByLabelText("Rang")).toBeDefined();
  });

  it("signale les balises à configurer, qui empêchent toute génération (GEN-04)", async () => {
    // Une balise sans source est acceptée par le serveur — c'est l'état des balises du
    // Lot 1 — mais aucun document du type ne se génère tant qu'il en reste une.
    simulerApi(
      MEMBRE_MANAGE,
      routes([
        balise({ cle: "client_nom", source: "client.nom" }),
        balise({ id: 2, cle: "date_signature", ordre: 1 }),
      ]),
    );
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Balises" }));

    expect(await screen.findByText("1 balise à configurer")).toBeDefined();
    expect(
      screen.getByText(/aucun document de ce type ne peut être généré/i),
    ).toBeDefined();
  });

  it("désactive l'enregistrement des balises une fois la liste enregistrée", async () => {
    // Le serveur rogne les espaces d'une description : « Enregistrer » ne doit pas rester
    // actif sur une liste qu'il vient d'enregistrer.
    let stockees: Balise[] = [];
    simulerApi(MEMBRE_MANAGE, [
      ["/sources-balises", () => reponseJson(SOURCES)],
      [
        "/balises",
        (_url, init) => {
          if (init?.method === "PUT") {
            const corps = JSON.parse(String(init.body)) as { balises: Partial<Balise>[] };
            stockees = corps.balises.map((ligne, index) =>
              balise({ ...ligne, cle: String(ligne.cle), id: index + 1 }),
            );
          }
          return reponseJson(stockees);
        },
      ],
      ...routes().slice(2),
    ]);
    rendrePage(<TypesDocumentPage />, "/types-document");

    fireEvent.click(await screen.findByRole("button", { name: "Balises" }));
    fireEvent.click(await screen.findByRole("button", { name: "Ajouter une balise" }));
    const bouton = screen.getByRole("button", {
      name: "Enregistrer les balises",
    }) as HTMLButtonElement;

    fireEvent.change(screen.getByLabelText("Clé"), { target: { value: "client_nom" } });
    fireEvent.change(screen.getByLabelText("Description"), {
      target: { value: "  Nom du client  " },
    });
    fireEvent.change(screen.getByLabelText("Donnée affichée"), {
      target: { value: "client.nom" },
    });
    expect(bouton.disabled).toBe(false);
    fireEvent.click(bouton);

    expect(await screen.findByText("Balises enregistrées.")).toBeDefined();
    expect(bouton.disabled).toBe(true);
    expect(stockees.map((ligne) => [ligne.cle, ligne.description, ligne.source])).toEqual([
      ["client_nom", "Nom du client", "client.nom"],
    ]);

    // Une vraie modification, elle, réactive le bouton.
    fireEvent.change(screen.getByLabelText("Clé"), { target: { value: "client_raison" } });
    expect(bouton.disabled).toBe(false);
  });
});

describe("types d'avenant (§5.3)", () => {
  const TYPE_CC = { ...TYPE, id: 3, code: "CC", libelle: "Convention cadre" };
  const TYPE_AV = { ...TYPE, id: 2, code: "AV", libelle: "Avenant", types_parents_ids: [1, 3] };

  /** Le référentiel CE, AV, CC ; `parents` répond au `PUT …/parents` et en garde le corps. */
  function routesAvenants(
    parents: (url: string, init?: RequestInit) => Response,
  ): [string, (url: string, init?: RequestInit) => Response][] {
    return [
      ["/parents", parents],
      ["/types-document/templates", () => reponseJson(TEMPLATES)],
      [
        "/types-document",
        (_url, init) =>
          init && init.method !== "GET"
            ? reponseJson(TYPE_AV)
            : reponseJson([TYPE, TYPE_AV, TYPE_CC]),
      ],
    ];
  }

  async function ouvrirAvenant() {
    rendrePage(<TypesDocumentPage />, "/types-document");
    fireEvent.click(await screen.findByText("AV"));
    return within(screen.getByRole("dialog"));
  }

  it("affiche les types qu'un avenant complète", async () => {
    simulerApi(MEMBRE_MANAGE, routesAvenants(() => reponseJson(TYPE_AV)));
    rendrePage(<TypesDocumentPage />, "/types-document");

    expect(await screen.findByText("CE, CC")).toBeDefined();
  });

  it("enregistre les types cochés, en remplacement intégral", async () => {
    const corps: unknown[] = [];
    simulerApi(
      MEMBRE_MANAGE,
      routesAvenants((_url, init) => {
        corps.push(JSON.parse(String(init?.body)));
        return reponseJson({ ...TYPE_AV, types_parents_ids: [1] });
      }),
    );
    const modale = await ouvrirAvenant();

    const cc = modale.getByRole("checkbox", { name: /CC/ }) as HTMLInputElement;
    expect(cc.checked).toBe(true);
    fireEvent.click(cc);
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toEqual([{ type_parent_ids: [1] }]));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("n'envoie pas les liens quand ils n'ont pas changé", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, routesAvenants(() => reponseJson(TYPE_AV)));
    const modale = await ouvrirAvenant();

    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(simulation.appels.some((appel) => appel.url.includes("/parents"))).toBe(false);
  });

  it("affiche sur le champ le refus de validation du serveur", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesAvenants(() =>
        reponseErreur("validation_error", 422, {
          errors: [
            {
              loc: ["body", "type_parent_ids"],
              msg: "Un type ne peut pas être un avenant de lui-même.",
              type: "lien_vers_soi_meme",
            },
          ],
        }),
      ),
    );
    const modale = await ouvrirAvenant();

    fireEvent.click(modale.getByRole("checkbox", { name: /CE/ }));
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    expect(
      await modale.findByText("Un type ne peut pas être un avenant de lui-même."),
    ).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });

  it("affiche sur le champ un conflit qui tient aux liens", async () => {
    simulerApi(
      MEMBRE_MANAGE,
      routesAvenants(() => reponseErreur("conflict", 409, { raison: "lien_utilise" })),
    );
    const modale = await ouvrirAvenant();

    fireEvent.click(modale.getByRole("checkbox", { name: /CC/ }));
    fireEvent.click(modale.getByRole("button", { name: "Enregistrer" }));

    const refus = await modale.findByText("Refus : conflict.");
    expect(refus.closest("fieldset")).not.toBeNull();
  });

  it("ne propose pas un avenant comme type complété, ni le type lui-même", async () => {
    simulerApi(MEMBRE_MANAGE, routesAvenants(() => reponseJson(TYPE_AV)));
    rendrePage(<TypesDocumentPage />, "/types-document");
    fireEvent.click(await screen.findByText("CC"));
    const modale = within(screen.getByRole("dialog"));

    expect(modale.getByRole("checkbox", { name: /CE/ })).toBeDefined();
    expect(modale.queryByRole("checkbox", { name: /AV/ })).toBeNull();
    expect(modale.queryByRole("checkbox", { name: /CC/ })).toBeNull();
  });
});
