/**
 * Études — cahier §5.1.1 : création à l'unité, types de contrat, filtre d'exclusion.
 *
 * Deux propriétés dominent : le formulaire n'envoie QUE l'identifiant de la
 * transaction (nom, type et identifiant d'étude sont lus dans HubSpot par le
 * serveur), et le filtre de type se traduit en paramètre répétable.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EtudesPage } from "./EtudesPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

const ETUDES = {
  items: [
    {
      id: 1,
      numero: "4117",
      hubspot_deal_id: "DEAL-CC",
      type_contrat: "CC",
      titre: "EDF",
      convention_cadre_id: null,
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
    },
    {
      id: 2,
      numero: "41171",
      hubspot_deal_id: "DEAL-BC",
      type_contrat: "BC",
      titre: null,
      convention_cadre_id: 1,
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
    },
  ],
  total: 2,
  limit: 25,
  offset: 0,
};

describe("page des études", () => {
  it("affiche par défaut le titre et le type de contrat, sans la convention cadre", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    expect(await screen.findByText("41171")).toBeDefined();
    expect(screen.getByRole("columnheader", { name: "Titre" })).toBeDefined();
    expect(screen.getByText("EDF")).toBeDefined();
    expect(screen.getAllByText("Bon de commande").length).toBeGreaterThan(1);
    expect(screen.queryByRole("columnheader", { name: "Convention cadre" })).toBeNull();
  });

  it("relie un BC à sa convention cadre une fois la colonne activée", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    fireEvent.click(screen.getByRole("checkbox", { name: "Convention cadre" }));

    const lien = screen.getByRole("link", { name: "4117" });
    expect(lien.getAttribute("href")).toBe("/etudes/1");
  });

  it("traduit le menu de type en paramètre `type_contrat`", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    fireEvent.change(screen.getByLabelText("Type de contrat"), { target: { value: "BC" } });

    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.url.includes("type_contrat=BC"))).toBe(true),
    );
  });

  it("n'envoie que l'identifiant de la transaction à la création (§5.1.1)", async () => {
    const corps: unknown[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/etudes",
        (_url, init) => {
          if (init?.method === "POST") {
            corps.push(JSON.parse(String(init.body)));
            return reponseJson(ETUDES.items[0], 201);
          }
          return reponseJson(ETUDES);
        },
      ],
    ]);
    rendrePage(<EtudesPage />, "/etudes");

    fireEvent.click(await screen.findByRole("button", { name: "Créer une étude" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Identifiant de la transaction HubSpot"), {
      target: { value: "123456" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer l'étude" }));

    await waitFor(() => expect(corps).toEqual([{ hubspot_deal_id: "123456" }]));
  });

  it("dit quoi corriger dans HubSpot quand la création est refusée", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/etudes",
        (_url, init) =>
          init?.method === "POST"
            ? reponseErreur("study_identifier_taken", 409)
            : reponseJson(ETUDES),
      ],
    ]);
    rendrePage(<EtudesPage />, "/etudes");

    fireEvent.click(await screen.findByRole("button", { name: "Créer une étude" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Identifiant de la transaction HubSpot"), {
      target: { value: "123456" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer l'étude" }));

    expect(await modale.findByText("Identifiant déjà attribué")).toBeDefined();
  });

});
