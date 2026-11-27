/**
 * Journal des erreurs : les ouvertes par défaut, étiquetées par domaine et service,
 * filtrables, détaillées sous leur ligne dépliée, marquées traitées une à une, cochées ou en
 * masse.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ErreursPage } from "./ErreursPage";
import { choisir } from "@etic-insa/ui/test/controles";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const ERREUR_SLACK = {
  id: 7,
  niveau: "warning",
  niveau_libelle: "Avertissement",
  domaine: "slack",
  domaine_libelle: "Slack",
  service: "slack",
  service_libelle: "Slack",
  code: "channel_not_found",
  logger: "app.services.notifications_slack",
  source: "notifications_slack:240",
  message: "notification Slack non envoyée",
  details: { dossier_id: 12, etape: "signe" },
  trace: null,
  correlation_id: "corr-7",
  occurrences: 3,
  premiere_occurrence: "2026-11-03T08:00:00Z",
  derniere_occurrence: "2026-11-04T09:00:00Z",
  traitee_le: null,
  traitee_par: null,
};

const ERREUR_SERVEUR = {
  ...ERREUR_SLACK,
  id: 8,
  niveau: "error",
  niveau_libelle: "Erreur",
  domaine: "api",
  domaine_libelle: "Requêtes",
  service: null,
  service_libelle: null,
  code: null,
  logger: "app.core.errors",
  message: "unhandled_exception",
  details: null,
  trace: "Traceback (most recent call last):\nValueError: x",
  occurrences: 1,
};

const PAGE = { items: [ERREUR_SLACK, ERREUR_SERVEUR], total: 2, limit: 50, offset: 0 };

/** L'API simulée, et les corps des marquages envoyés. Une erreur marquée par identifiant revient
 *  traitée dans la page relue ; `refus` fait répondre les marquages par une erreur. */
function simuler({
  refus = false,
  evenements = [],
  totalEvenements,
}: { refus?: boolean; evenements?: unknown[]; totalEvenements?: number } = {}) {
  const traitements: { ids?: number[] }[] = [];
  const simulation = simulerApi(MEMBRE_MANAGE, [
    [
      "/api/v1/audit",
      () =>
        reponseJson({
          items: evenements,
          total: totalEvenements ?? evenements.length,
          limit: 5,
          offset: 0,
        }),
    ],
    [
      "/api/v1/erreurs/traitement",
      (_url, init) => {
        traitements.push(JSON.parse(String(init?.body)));
        return refus
          ? reponseJson({ error: { code: "conflict", message: "Marquage refusé." } }, 409)
          : reponseJson({ traitees: 1 });
      },
    ],
    [
      "/api/v1/erreurs",
      () => {
        const traitees = new Set(refus ? [] : traitements.flatMap((corps) => corps.ids ?? []));
        const items = PAGE.items.map((erreur) =>
          traitees.has(erreur.id) ? { ...erreur, traitee_le: "2026-11-05T08:00:00Z" } : erreur,
        );
        return reponseJson({ ...PAGE, items });
      },
    ],
  ]);
  return { ...simulation, traitements };
}

describe("journal des erreurs", () => {
  it("demande les ouvertes par défaut et montre les deux étiquettes", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    const ligne = (await screen.findByText("notification Slack non envoyée")).closest("tr")!;
    expect(simulation.appels.some((a) => a.url.includes("traitee=false"))).toBe(true);
    expect(within(ligne).getAllByText("Slack")).toHaveLength(2);
    expect(within(ligne).getByText("Avertissement")).toBeDefined();
    expect(within(ligne).getByText("3")).toBeDefined();
    // Toutes ouvertes : la colonne État ne dirait rien.
    expect(screen.queryByRole("columnheader", { name: "État" })).toBeNull();
  });

  it("déplie le contexte et la trace de la dernière occurrence sous la ligne", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    const message = await screen.findByText("unhandled_exception");
    // Repliée, la ligne tronque son message.
    expect(message.className).toContain("truncate");
    fireEvent.click(message.closest("tr")!);
    expect(await screen.findByText(/ValueError: x/)).toBeDefined();
    // Le message n'est pas répété dans le détail : il s'affiche en entier dans la ligne. Une
    // cellule de tableau est en `nowrap` : sans `whitespace-normal`, il déborderait sur les
    // colonnes voisines au lieu de passer à la ligne.
    expect(screen.getAllByText("unhandled_exception")).toHaveLength(1);
    const deplie = screen.getByText("unhandled_exception").className;
    expect(deplie).not.toContain("truncate");
    expect(deplie).toContain("whitespace-normal");
    expect(screen.getByText("Aucun contexte.")).toBeDefined();
    expect(screen.getByText(/app\.core\.errors/)).toBeDefined();
    const bouton = screen.getByRole("button", { name: /^Détail de l'erreur « unhandled_exception/ });
    expect(bouton.getAttribute("aria-expanded")).toBe("true");

    // Une seule ligne dépliée : ouvrir l'autre replie la première.
    fireEvent.click(screen.getByRole("button", { name: /^Détail de l'erreur « notification/ }));
    await waitFor(() => expect(screen.queryByText(/ValueError: x/)).toBeNull());
    expect(await screen.findByText(/dossier_id/)).toBeDefined();
  });

  it("ne reprend dans le détail que les champs dont la colonne est masquée", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click((await screen.findByText("unhandled_exception")).closest("tr")!);
    await screen.findByText(/ValueError: x/);
    // Par défaut, seule la première occurrence n'est pas une colonne.
    expect(screen.getByText("Première occurrence")).toBeDefined();
    for (const libelle of ["Gravité", "Domaine", "Service", "Occurrences", "Dernière occurrence"]) {
      expect(screen.queryByText(libelle, { selector: "dt" })).toBeNull();
    }
  });

  it("liste l'action de la même requête dans le journal du détail", async () => {
    simuler({
      evenements: [
        {
          id: 1,
          horodatage: "2026-11-04T08:59:59Z",
          action: "etude.import",
          action_libelle: "Import d'une étude",
          acteur_type: "membre",
          acteur_type_libelle: "Membre",
          acteur_id: "m1",
          acteur_nom: "Alice Martin",
          cible_type: "etude",
          cible_libelle: "Étude",
          cible_id: "12",
          correlation_id: "corr-7",
        },
      ],
      totalEvenements: 6,
    });
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click((await screen.findByText("notification Slack non envoyée")).closest("tr")!);
    expect(await screen.findByText("Journal")).toBeDefined();
    expect(screen.getByText("Import d'une étude")).toBeDefined();
    expect(screen.getByText("Alice Martin")).toBeDefined();
    const lien = screen.getByRole("link", { name: "Voir dans le journal" });
    expect(lien.getAttribute("href")).toBe("/audit?correlation_id=corr-7");
  });

  it("n'affiche pas de journal quand la corrélation n'a aucun événement", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click((await screen.findByText("notification Slack non envoyée")).closest("tr")!);
    await screen.findByText(/dossier_id/);
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("correlation_id=corr-7"))).toBe(true),
    );
    expect(screen.queryByText("Journal")).toBeNull();
  });

  it("copie l'erreur entière en brut, comme un journal de conteneur", async () => {
    simuler();
    const copies: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (texte: string) => void copies.push(texte) },
    });
    rendrePage(<ErreursPage />, "/erreurs");

    // Sans déplier la ligne.
    const ligne = (await screen.findByText("notification Slack non envoyée")).closest("tr")!;
    fireEvent.click(within(ligne).getByRole("button", { name: "Copier l'erreur" }));

    await waitFor(() => expect(copies).toHaveLength(1));
    expect(copies[0]).toBe(
      [
        "2026-11-04T09:00:00Z WARNING app.services.notifications_slack " +
          "notification Slack non envoyée",
        "source=notifications_slack:240 domaine=slack service=slack code=channel_not_found " +
          "correlation_id=corr-7 occurrences=3 premiere_occurrence=2026-11-03T08:00:00Z",
        '{"dossier_id":12,"etape":"signe"}',
      ].join("\n"),
    );
  });

  it("copie en brut toute la liste filtrée, relue au serveur sans la pagination", async () => {
    const simulation = simuler();
    const copies: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (texte: string) => void copies.push(texte) },
    });
    rendrePage(<ErreursPage />, "/erreurs?domaine=slack");
    await screen.findByText("notification Slack non envoyée");

    fireEvent.click(screen.getByRole("button", { name: "Tout copier" }));

    await waitFor(() => expect(copies).toHaveLength(1));
    const lecture = simulation.appels.find((a) => a.url.includes("limit=200"))!;
    expect(lecture.url).toContain("domaine=slack");
    expect(lecture.url).toContain("offset=0");
    const blocs = copies[0].split("\n\n");
    expect(blocs).toHaveLength(2);
    expect(blocs[0]).toMatch(/^2026-11-04T09:00:00Z WARNING .* notification Slack non envoyée\n/);
    expect(blocs[1]).toContain("ERROR app.core.errors unhandled_exception");
    expect(blocs[1]).toContain("Traceback (most recent call last):\nValueError: x");
    expect(await screen.findByRole("button", { name: "Copié" })).toBeDefined();
  });

  it("filtre par domaine et par état, dans l'URL et la requête", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<ErreursPage />, "/erreurs");
    await screen.findByText("notification Slack non envoyée");

    await choisir(screen.getByRole("combobox", { name: "Domaine" }), "Slack");
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("domaine=slack"))).toBe(true),
    );

    await choisir(screen.getByRole("combobox", { name: "État" }), "Toutes");
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (a) => a.url.includes("domaine=slack") && !a.url.includes("traitee="),
        ),
      ).toBe(true),
    );
    expect(router.state.location.search).toContain("etat=toutes");
    expect(await screen.findByRole("columnheader", { name: "État" })).toBeDefined();
  });

  it("marque une erreur traitée depuis sa ligne", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    const ligne = (await screen.findByText("notification Slack non envoyée")).closest("tr")!;
    fireEvent.click(within(ligne).getByRole("button", { name: "Marquer traitée" }));

    await waitFor(() => expect(simulation.traitements).toEqual([{ ids: [7] }]));
  });

  it("marque traitées les erreurs cochées", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click(
      await screen.findByRole("checkbox", { name: /^Sélectionner l'erreur « notification/ }),
    );
    fireEvent.click(screen.getByRole("checkbox", { name: /^Sélectionner l'erreur « unhandled/ }));
    expect(await screen.findByText(/2 erreurs sélectionnées/)).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Marquer traitées" }));

    await waitFor(() => expect(simulation.traitements).toEqual([{ ids: [7, 8] }]));
    // Fait : la sélection est vidée, la barre disparaît.
    await waitFor(() => expect(screen.queryByText(/erreurs? sélectionnées?/)).toBeNull());
  });

  it("garde la sélection et dit le refus quand le marquage des cochées échoue", async () => {
    simuler({ refus: true });
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click(
      await screen.findByRole("checkbox", { name: /^Sélectionner l'erreur « notification/ }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Marquer traitées" }));

    expect(await screen.findByText("Marquage refusé.")).toBeDefined();
    expect(screen.getByText(/1 erreur sélectionnée/)).toBeDefined();
  });

  it("retire de la sélection une erreur cochée puis traitée depuis sa ligne", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs?etat=toutes");

    fireEvent.click(
      await screen.findByRole("checkbox", { name: /^Sélectionner l'erreur « notification/ }),
    );
    expect(await screen.findByText(/1 erreur sélectionnée/)).toBeDefined();
    const ligne = screen.getByText("notification Slack non envoyée").closest("tr")!;
    fireEvent.click(within(ligne).getByRole("button", { name: "Marquer traitée" }));

    // Relue traitée, elle reste affichée parmi « Toutes », sans bouton ni place dans la sélection.
    await waitFor(() =>
      expect(within(ligne).queryByRole("button", { name: "Marquer traitée" })).toBeNull(),
    );
    expect(within(ligne).getByText("Traitée")).toBeDefined();
    await waitFor(() => expect(screen.queryByText(/erreurs? sélectionnées?/)).toBeNull());
  });

  it("ne propose pas de cases parmi les seules traitées", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs?etat=traitees");
    await screen.findByText("notification Slack non envoyée");

    expect(screen.queryAllByRole("checkbox")).toHaveLength(0);
  });

  it("marque toutes les ouvertes du filtre après confirmation", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs?service=slack");
    await screen.findByText("notification Slack non envoyée");

    fireEvent.click(screen.getByRole("button", { name: "Tout marquer traité" }));
    const dialogue = within(await screen.findByRole("alertdialog"));
    expect(
      dialogue.getByText(/Les 2 erreurs ouvertes de la liste seront marquées traitées/),
    ).toBeDefined();
    fireEvent.click(dialogue.getByRole("button", { name: "Marquer traité" }));

    await waitFor(() => expect(simulation.traitements).toHaveLength(1));
    expect(simulation.traitements[0]).toMatchObject({ service: "slack" });
  });

  it("ne propose pas le marquage en masse sur les traitées", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs?etat=traitees");
    await screen.findByText("notification Slack non envoyée");

    expect(screen.queryByRole("button", { name: "Tout marquer traité" })).toBeNull();
  });
});
