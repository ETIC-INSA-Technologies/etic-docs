/**
 * Paramètres applicatifs — ADM-04.
 *
 * Critère d'acceptation : « modifier au moins un paramètre persisté ». Le
 * backend était réel et testé ; l'écran, lui, ne l'était pas — et c'est lui que
 * le critère désigne.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ParametresPage } from "./ParametresPage";
import { MEMBRE_MANAGE, MEMBRE_READ, rendrePage, reponseJson, simulerApi } from "../test/rendu";

const PARAMETRE = {
  cle: "documents.statut_import_defaut",
  valeur: "brouillon",
  updated_at: "2026-09-01T10:00:00Z",
};

describe("écran des paramètres", () => {
  it("enregistre une valeur modifiée (ADM-04)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/parametres", (_url, init) => reponseJson(init?.method === "PUT" ? PARAMETRE : [PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: '"signe"' } });
    fireEvent.click(screen.getByRole("button", { name: /enregistrer/i }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "PUT" && appel.url.includes(PARAMETRE.cle),
        ),
      ).toBe(true),
    );
  });

  it("refuse localement une valeur qui n'est pas du JSON", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: "pas du json" } });

    expect(await screen.findByText(/JSON invalide/)).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("n'offre aucune écriture à un compte en lecture seule (AUTH-02)", async () => {
    simulerApi(MEMBRE_READ, [["/api/v1/parametres", () => reponseJson([PARAMETRE])]]);
    rendrePage(<ParametresPage />, "/parametres");

    await screen.findByText(PARAMETRE.cle);
    expect(screen.queryByLabelText(`Valeur de ${PARAMETRE.cle}`)).toBeNull();
    expect(screen.queryByRole("button", { name: /enregistrer/i })).toBeNull();
  });
});
