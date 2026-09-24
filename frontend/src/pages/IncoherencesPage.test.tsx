/**
 * Incohérences — cahier §5.1.1. ETIC Docs ne corrige rien, chaque ligne dit
 * quoi corriger dans HubSpot ; la seule action vérifie que la transaction de
 * chaque étude existe encore.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { IncoherencesPage } from "./IncoherencesPage";
import { MEMBRE_MANAGE, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const INCOHERENCES = {
  items: [
    {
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
    },
  ],
  total: 1,
  limit: 25,
  offset: 0,
};

describe("écran des incohérences", () => {
  it("dit la nature, l'étude et quoi corriger dans HubSpot", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/incoherences", () => reponseJson(INCOHERENCES)]]);
    rendrePage(<IncoherencesPage />, "/incoherences");

    expect(await screen.findByText("Transaction renommée")).toBeDefined();
    expect(screen.getByText("Corrigez le nom de la transaction dans HubSpot.")).toBeDefined();
    expect(screen.getByRole("link", { name: "0421" }).getAttribute("href")).toBe("/etudes/3");
  });

  it("n'offre aucune action de correction, même à un manage", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/incoherences", () => reponseJson(INCOHERENCES)]]);
    rendrePage(<IncoherencesPage />, "/incoherences");

    await screen.findByText("Transaction renommée");
    expect(screen.queryAllByRole("button").filter((b) => /corriger|renum/i.test(b.textContent ?? ""))).toEqual([]);
  });

  it("n'affiche que les incohérences ouvertes par défaut", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/incoherences", () => reponseJson(INCOHERENCES)],
    ]);
    rendrePage(<IncoherencesPage />, "/incoherences");

    await screen.findByText("Transaction renommée");
    expect(simulation.appels.some((a) => a.url.includes("ouvertes_seulement=true"))).toBe(true);

    fireEvent.click(screen.getByLabelText("Afficher aussi les incohérences levées"));
    await waitFor(() =>
      expect(simulation.appels.some((a) => a.url.includes("ouvertes_seulement=false"))).toBe(true),
    );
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
    const lectures = () => simulation.appels.filter((a) => a.methode === "GET" && a.url.includes("/incoherences")).length;
    const avant = lectures();

    fireEvent.click(screen.getByRole("button", { name: "Vérifier les transactions" }));

    expect(await screen.findByText("12 études vérifiées : 2 transactions introuvables.")).toBeDefined();
    expect(simulation.appels.some((a) => a.methode === "POST" && a.url.endsWith("/incoherences/verifier"))).toBe(true);
    await waitFor(() => expect(lectures()).toBeGreaterThan(avant));
  });
});
