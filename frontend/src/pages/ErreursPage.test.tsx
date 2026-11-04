/**
 * Journal des erreurs : les ouvertes par défaut, étiquetées par domaine et service,
 * filtrables, marquées traitées une à une ou en masse.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ErreursPage } from "./ErreursPage";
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

function simuler() {
  return simulerApi(MEMBRE_MANAGE, [
    ["/api/v1/erreurs/traitement", () => reponseJson({ traitees: 1 })],
    ["/api/v1/erreurs", () => reponseJson(PAGE)],
  ]);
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
  });

  it("déplie le contexte et la trace de la dernière occurrence", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    fireEvent.click((await screen.findByText("unhandled_exception")).closest("tr")!);
    expect(screen.getByText(/ValueError: x/)).toBeDefined();
    expect(screen.getByText("Aucun contexte.")).toBeDefined();
  });

  it("filtre par domaine et par état, dans l'URL et la requête", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");
    await screen.findByText("notification Slack non envoyée");

    fireEvent.change(screen.getByLabelText("Domaine"), { target: { value: "slack" } });
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("domaine=slack"))).toBe(true),
    );

    fireEvent.change(screen.getByLabelText("État"), { target: { value: "toutes" } });
    await waitFor(() =>
      expect(
        simulation.appels.some(
          (a) => a.url.includes("domaine=slack") && !a.url.includes("traitee="),
        ),
      ).toBe(true),
    );
  });

  it("marque une erreur traitée depuis sa ligne", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs");

    const ligne = (await screen.findByText("notification Slack non envoyée")).closest("tr")!;
    fireEvent.click(within(ligne).getByRole("button", { name: "Marquer traitée" }));

    await waitFor(() => {
      const appel = simulation.appels.find(
        (a) => a.url.includes("/erreurs/traitement") && a.methode === "POST",
      );
      expect(appel).toBeDefined();
    });
  });

  it("marque toutes les ouvertes du filtre après confirmation", async () => {
    const simulation = simuler();
    rendrePage(<ErreursPage />, "/erreurs?service=slack");
    await screen.findByText("notification Slack non envoyée");

    fireEvent.click(screen.getByRole("button", { name: "Tout marquer traité" }));
    expect(screen.getByText("Marquer traitées les 2 erreurs ouvertes de la liste ?")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Marquer traité" }));

    await waitFor(() =>
      expect(
        simulation.appels.some((a) => a.url.includes("/erreurs/traitement") && a.methode === "POST"),
      ).toBe(true),
    );
  });

  it("ne propose pas le marquage en masse sur les traitées", async () => {
    simuler();
    rendrePage(<ErreursPage />, "/erreurs?etat=traitees");
    await screen.findByText("notification Slack non envoyée");

    expect(screen.queryByRole("button", { name: "Tout marquer traité" })).toBeNull();
  });
});
