/**
 * Incohérences — cahier §5.1.1. La liste ne corrige rien : chaque ligne dit quoi faire, son
 * détail mène à la fiche de l'étude où la correction se fait ; la seule action de la page
 * vérifie que la transaction de chaque étude existe encore.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { IncoherencesPage } from "./IncoherencesPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const INCOHERENCE = {
  id: 7,
  nature: "numero_divergent",
  nature_libelle: "Transaction renommée",
  hubspot_deal_id: "DEAL-0421",
  etude_id: 3,
  etude_numero: "0421",
  comparaison: [{ libelle: "Identifiant", etic_docs: "0421", hubspot: "0422" }],
  message: "Corrigez le nom de la transaction dans HubSpot.",
  details: {},
  detectee_at: "2026-09-13T10:00:00Z",
  verifiee_at: "2026-09-13T10:00:00Z",
  levee_at: null,
};

const INCOHERENCES = { items: [INCOHERENCE], total: 1, limit: 25, offset: 0 };

function simuler() {
  return simulerApi(MEMBRE_MANAGE, [["/api/v1/incoherences", () => reponseJson(INCOHERENCES)]]);
}

describe("écran des incohérences", () => {
  it("dit la nature, l'étude, l'état et quoi faire", async () => {
    simuler();
    rendrePage(<IncoherencesPage />, "/incoherences");

    expect(await screen.findByText("Transaction renommée")).toBeDefined();
    expect(screen.getByText("Corrigez le nom de la transaction dans HubSpot.")).toBeDefined();
    expect(screen.getByRole("link", { name: "0421" }).getAttribute("href")).toBe("/etudes/3");
    // Sans les levées, toutes sont ouvertes : pas de colonne État.
    expect(screen.queryByText("Ouverte")).toBeNull();
    expect(screen.queryByRole("columnheader", { name: /État/ })).toBeNull();
    // L'écart côte à côte est réservé au détail (R8).
    expect(screen.queryByText("0422")).toBeNull();
  });

  it("n'offre aucune action de correction dans la liste, même à un manage", async () => {
    simuler();
    rendrePage(<IncoherencesPage />, "/incoherences");

    await screen.findByText("Transaction renommée");
    expect(
      screen.queryAllByRole("button").filter((b) => /corriger|renum/i.test(b.textContent ?? "")),
    ).toEqual([]);
  });

  it("ouvre le détail d'une ligne : l'écart côte à côte et le chemin vers la fiche", async () => {
    simuler();
    const { router } = rendrePage(<IncoherencesPage />, "/incoherences");

    fireEvent.click(await screen.findByRole("button", { name: "Transaction renommée" }));
    await waitFor(() => expect(router.state.location.search).toBe("?incoherence=7"));

    const tiroir = within(await screen.findByRole("dialog"));
    expect(tiroir.getByText("0422")).toBeDefined();
    const traiter = tiroir.getByRole("link", { name: "Traiter dans la fiche de l'étude" });
    expect(traiter.getAttribute("href")).toBe("/etudes/3");
    // La transaction, absente de l'écart, est dans les détails techniques, une seule fois.
    expect(tiroir.queryByText("DEAL-0421")).toBeNull();
    fireEvent.click(tiroir.getByRole("button", { name: "Détails techniques" }));
    expect(tiroir.getAllByText("DEAL-0421")).toHaveLength(1);
  });

  it("ne répète pas dans les détails techniques la transaction que l'écart montre", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/incoherences",
        () =>
          reponseJson({
            ...INCOHERENCES,
            items: [
              {
                ...INCOHERENCE,
                comparaison: [{ libelle: "Transaction", hubspot: "Supprimée", etic_docs: "DEAL-0421" }],
              },
            ],
          }),
      ],
    ]);
    rendrePage(<IncoherencesPage />, "/incoherences?incoherence=7");

    const tiroir = within(await screen.findByRole("dialog"));
    expect(await tiroir.findAllByText("DEAL-0421")).toHaveLength(1);
    expect(tiroir.queryByRole("button", { name: "Détails techniques" })).toBeNull();
  });

  it("dit une incohérence de l'adresse introuvable dans la liste", async () => {
    simuler();
    rendrePage(<IncoherencesPage />, "/incoherences?incoherence=99");

    expect(await screen.findByText("Incohérence introuvable")).toBeDefined();
  });

  it("n'affiche que les incohérences ouvertes par défaut", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<IncoherencesPage />, "/incoherences");

    await screen.findByText("Transaction renommée");
    expect(simulation.appels.some((a) => a.url.includes("ouvertes_seulement=true"))).toBe(true);

    fireEvent.click(screen.getByRole("button", { name: "Toutes" }));
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("ouvertes_seulement=false"))).toBe(true),
    );
    expect(router.state.location.search).toBe("?toutes=1");
    // Avec les levées, l'état distingue les lignes.
    expect(await screen.findByText("Ouverte")).toBeDefined();
  });

  it("trie par en-tête et porte le tri dans l'URL", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<IncoherencesPage />, "/incoherences");

    await screen.findByText("Transaction renommée");
    fireEvent.click(screen.getByRole("button", { name: /^Étude/ }));

    await waitFor(() => expect(router.state.location.search).toBe("?tri=etude_numero&sens=asc"));
    expect(simulation.appels.some((a) => a.url.includes("tri=etude_numero"))).toBe(true);
  });

  it("vérifie les transactions et relit la liste", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/incoherences/verifier",
        () =>
          reponseJson({ etudes_verifiees: 12, transactions_introuvables: 2, etudes_non_verifiees: 0 }),
      ],
      ["/api/v1/incoherences", () => reponseJson(INCOHERENCES)],
    ]);
    rendrePage(<IncoherencesPage />, "/incoherences");
    await screen.findByText("Transaction renommée");
    const lectures = () =>
      simulation.appels.filter((a) => a.methode === "GET" && a.url.includes("/incoherences"))
        .length;
    const avant = lectures();

    fireEvent.click(screen.getByRole("button", { name: "Vérifier les transactions" }));

    expect(await screen.findByText("12 études vérifiées")).toBeDefined();
    expect(screen.getByText("2 transactions introuvables.")).toBeDefined();
    expect(
      simulation.appels.some(
        (a) => a.methode === "POST" && a.url.endsWith("/incoherences/verifier"),
      ),
    ).toBe(true);
    await waitFor(() => expect(lectures()).toBeGreaterThan(avant));
  });
});
