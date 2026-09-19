/**
 * Incohérences — cahier §5.1.1. Écran en lecture seule : ETIC Docs ne corrige
 * rien, chaque ligne dit quoi corriger dans HubSpot.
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
});
