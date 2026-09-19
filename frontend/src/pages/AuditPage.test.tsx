/**
 * Journal d'audit — NFR-04, lecture seule. Lignes compactes qui se déplient d'un
 * clic ; tri par en-tête ; filtres combinables portés par l'URL.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AuditPage } from "./AuditPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const EVENEMENTS = {
  items: [
    {
      id: 11,
      horodatage: "2026-09-10T08:00:00Z",
      acteur_type: "membre",
      acteur_type_libelle: "Membre",
      acteur_id: "m-1",
      action: "document.statut",
      action_libelle: "Changement de statut",
      cible_type: "document",
      cible_id: "42",
      details: { avant: "brouillon", apres: "envoye" },
      correlation_id: "corr-11",
    },
    {
      id: 12,
      horodatage: "2026-09-10T09:00:00Z",
      acteur_type: "systeme",
      acteur_type_libelle: "Système",
      acteur_id: null,
      action: "incoherence.levee",
      action_libelle: "Incohérence levée",
      cible_type: "incoherence",
      cible_id: "7",
      details: null,
      correlation_id: null,
    },
  ],
  total: 2,
  limit: 50,
  offset: 0,
};

describe("journal d'audit", () => {
  it("déplie le détail d'un événement au clic sur sa ligne, une seule ligne à la fois", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/audit", () => reponseJson(EVENEMENTS)]]);
    rendrePage(<AuditPage />, "/audit");

    const ligne = (await screen.findByText("Changement de statut")).closest("tr");
    expect(ligne).not.toBeNull();
    // Aucun bouton « Détails » : la ligne elle-même est l'affordance.
    expect(screen.queryByRole("button", { name: /détails/i })).toBeNull();
    expect(screen.queryByText(/"apres": "envoye"/)).toBeNull();

    fireEvent.click(ligne!);
    expect(screen.getByText(/"apres": "envoye"/)).toBeDefined();
    expect(ligne!.getAttribute("aria-expanded")).toBe("true");
    // Chevron de la ligne ouverte en accent foncé : l'orange seul tombe sous
    // les 3:1 exigés d'une icône porteuse d'état.
    const chevron = ligne!.querySelector("svg");
    expect(chevron?.getAttribute("class")?.split(/\s+/)).toContain("text-accent-fort");
    expect(chevron?.getAttribute("class")?.split(/\s+/)).not.toContain("text-accent");

    // Déplier une autre ligne referme la première.
    fireEvent.click(screen.getByText("Incohérence levée").closest("tr")!);
    expect(screen.queryByText(/"apres": "envoye"/)).toBeNull();
    expect(screen.getByText("Aucun détail enregistré avec cet événement.")).toBeDefined();

    // Un second clic replie.
    fireEvent.click(screen.getByText("Incohérence levée").closest("tr")!);
    expect(screen.queryByText("Aucun détail enregistré avec cet événement.")).toBeNull();
  });

  it("trie par en-tête de colonne et le dit au serveur", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/audit", () => reponseJson(EVENEMENTS)]]);
    rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Changement de statut");
    // Tri par défaut : horodatage décroissant.
    expect(
      simulation.appels.some((a) => a.url.includes("tri=horodatage") && a.url.includes("sens=desc")),
    ).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: /^Action/ }));

    await waitFor(() =>
      expect(
        simulation.appels.some((a) => a.url.includes("tri=action") && a.url.includes("sens=asc")),
      ).toBe(true),
    );
    expect(screen.getByRole("columnheader", { name: /^Action/ }).getAttribute("aria-sort")).toBe(
      "ascending",
    );

    // Second clic sur la même colonne : sens inversé.
    fireEvent.click(screen.getByRole("button", { name: /^Action/ }));
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("tri=action") && a.url.includes("sens=desc"))).toBe(
        true,
      ),
    );
  });

  it("masque et réaffiche une colonne depuis le sélecteur de colonnes", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/audit", () => reponseJson(EVENEMENTS)]]);
    rendrePage(<AuditPage />, "/audit");

    await screen.findByText("Changement de statut");
    expect(screen.getByRole("columnheader", { name: /^Cible/ })).toBeDefined();

    fireEvent.click(screen.getByRole("checkbox", { name: "Cible" }));
    expect(screen.queryByRole("columnheader", { name: /^Cible/ })).toBeNull();

    fireEvent.click(screen.getByRole("checkbox", { name: "Cible" }));
    expect(screen.getByRole("columnheader", { name: /^Cible/ })).toBeDefined();
  });

  it("n'envoie un filtre qu'après la pause de frappe, puis ramène en première page", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/audit", () => reponseJson(EVENEMENTS)]]);
    rendrePage(<AuditPage />, "/audit?offset=50");

    await screen.findByText("Changement de statut");
    fireEvent.change(screen.getByLabelText("Action"), { target: { value: "json.edition" } });

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (a) => a.url.includes("action=json.edition") && !a.url.includes("offset=50"),
        ),
      ).toBe(true),
    );
  });
});
