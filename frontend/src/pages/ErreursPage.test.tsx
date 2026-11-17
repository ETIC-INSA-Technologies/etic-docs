/**
 * Journal des erreurs : les ouvertes par défaut, étiquetées par domaine et service,
 * filtrables, détaillées dans un tiroir, marquées traitées une à une ou en masse.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ErreursPage } from "./ErreursPage";
import { appuyer, choisir } from "@etic-insa/ui/test/controles";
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

/** L'API simulée, et les corps des marquages envoyés. */
function simuler() {
  const traitements: unknown[] = [];
  const simulation = simulerApi(MEMBRE_MANAGE, [
    [
      "/api/v1/erreurs/traitement",
      (_url, init) => {
        traitements.push(JSON.parse(String(init?.body)));
        return reponseJson({ traitees: 1 });
      },
    ],
    ["/api/v1/erreurs", () => reponseJson(PAGE)],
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

  it("ouvre le contexte et la trace de la dernière occurrence dans un tiroir", async () => {
    simuler();
    const { router } = rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click((await screen.findByText("unhandled_exception")).closest("tr")!);
    await waitFor(() => expect(router.state.location.search).toBe("?erreur=8"));
    const tiroir = within(await screen.findByRole("dialog"));
    expect(tiroir.getByText(/ValueError: x/)).toBeDefined();
    expect(tiroir.getByText("Aucun contexte.")).toBeDefined();
    // L'origine dans le code, sous « Détails techniques », est dépliée d'emblée.
    const repli = tiroir.getByRole("button", { name: "Détails techniques" });
    expect(repli.getAttribute("aria-expanded")).toBe("true");
    expect(tiroir.getByText(/app\.core\.errors/)).toBeDefined();
  });

  it("copie l'erreur entière en brut, comme un journal de conteneur", async () => {
    simuler();
    const copies: string[] = [];
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText: async (texte: string) => void copies.push(texte) },
    });
    rendrePage(<ErreursPage />, "/erreurs?erreur=7");

    const tiroir = within(await screen.findByRole("dialog"));
    fireEvent.click(await tiroir.findByRole("button", { name: "Copier l'erreur" }));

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

    fireEvent.click(screen.getByRole("button", { name: "Copier" }));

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

  it("marque une erreur traitée depuis le menu de sa ligne", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click(
      await screen.findByRole("button", {
        name: "Actions pour « notification Slack non envoyée »",
      }),
    );
    appuyer(await screen.findByRole("menuitem", { name: "Marquer traitée" }));

    await waitFor(() => expect(simulation.traitements).toEqual([{ ids: [7] }]));
  });

  it("marque une erreur traitée depuis son tiroir", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs?erreur=7");

    const tiroir = within(await screen.findByRole("dialog"));
    fireEvent.click(await tiroir.findByRole("button", { name: "Marquer traitée" }));

    await waitFor(() => expect(simulation.traitements).toEqual([{ ids: [7] }]));
    // Traitée : le bouton quitte le tiroir.
    await waitFor(() => expect(tiroir.queryByRole("button", { name: "Marquer traitée" })).toBeNull());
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
