/**
 * Prompts IA — textes envoyés à l'IA, réglables et rétablis un par un (ADM-04).
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { PromptsIaPage } from "./PromptsIaPage";
import {
  MEMBRE_MANAGE,
  reponseErreur,
  rendrePage,
  reponseJson,
  simulerApi,
} from "../test/rendu";
import type { PromptIA } from "../types/api";

const SYSTEME: PromptIA = {
  cle: "ia.prompt.phasage.systeme",
  groupe: "Analyse du phasage",
  libelle: "Prompt système",
  description: "Règles permanentes de l'extraction.",
  defaut: "Défaut système.",
  valeur: "Défaut système.",
  modifie: false,
};

const ANALYSE: PromptIA = {
  cle: "ia.prompt.phasage.analyse",
  groupe: "Analyse du phasage",
  libelle: "Consigne d'analyse",
  description: "Message qui accompagne le PDF.",
  defaut: "Défaut analyse.",
  valeur: "Texte réglé.",
  modifie: true,
};

function carte(libelle: string) {
  return within(screen.getByRole("heading", { name: new RegExp(libelle) }).closest("section")!);
}

describe("prompts IA", () => {
  it("groupe les prompts par analyse et marque ceux qui sont modifiés", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([SYSTEME, ANALYSE])]]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    expect(await screen.findByRole("heading", { name: "Analyse du phasage" })).toBeDefined();
    expect(carte("Prompt système").queryByText("Modifié")).toBeNull();
    expect(carte("Consigne d'analyse").getByText("Modifié")).toBeDefined();
    expect(
      carte("Prompt système").getByRole("button", { name: "Rétablir le défaut" }),
    ).toHaveProperty("disabled", true);
  });

  it("enregistre le texte saisi d'un seul prompt", async () => {
    const corps: { url: string; corps: unknown }[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/prompts-ia",
        (url, init) => {
          if (init?.method !== "PUT") return reponseJson([SYSTEME, ANALYSE]);
          corps.push({ url, corps: JSON.parse(String(init.body)) });
          return reponseJson({ ...SYSTEME, valeur: "Nouveau.", modifie: true });
        },
      ],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse du phasage" });
    const systeme = carte("Prompt système");
    const enregistrer = systeme.getByRole("button", { name: "Enregistrer" });
    expect(enregistrer).toHaveProperty("disabled", true);
    fireEvent.change(systeme.getByLabelText("Texte"), { target: { value: "Nouveau." } });
    fireEvent.click(enregistrer);

    await waitFor(() =>
      expect(corps).toEqual([
        { url: "/api/v1/prompts-ia/ia.prompt.phasage.systeme", corps: { texte: "Nouveau." } },
      ]),
    );
    expect(await carte("Prompt système").findByText("Modifié")).toBeDefined();
  });

  it("refuse localement un texte vide", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([SYSTEME])]]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse du phasage" });
    fireEvent.change(screen.getByLabelText("Texte"), { target: { value: "   " } });

    expect(screen.getByRole("alert").textContent).toBe("Le texte ne peut pas être vide.");
    expect(screen.getByRole("button", { name: "Enregistrer" })).toHaveProperty("disabled", true);
  });

  it("rétablit le défaut après confirmation", async () => {
    const suppressions: string[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/prompts-ia",
        (url, init) => {
          if (init?.method !== "DELETE") return reponseJson([SYSTEME, ANALYSE]);
          suppressions.push(url);
          return reponseJson({ ...ANALYSE, valeur: ANALYSE.defaut, modifie: false });
        },
      ],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse du phasage" });
    fireEvent.click(carte("Consigne d'analyse").getByRole("button", { name: "Rétablir le défaut" }));
    fireEvent.click(await screen.findByRole("button", { name: "Rétablir" }));

    await waitFor(() =>
      expect(suppressions).toEqual(["/api/v1/prompts-ia/ia.prompt.phasage.analyse"]),
    );
    await waitFor(() => expect(carte("Consigne d'analyse").queryByText("Modifié")).toBeNull());
    expect(
      (carte("Consigne d'analyse").getByLabelText("Texte") as HTMLTextAreaElement).value,
    ).toBe("Défaut analyse.");
  });

  it("affiche sous le champ le refus du serveur", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/prompts-ia",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseErreur("validation_error", 422, {
                errors: [{ loc: ["body", "texte"], msg: "Texte trop long.", type: "x" }],
              })
            : reponseJson([SYSTEME]),
      ],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse du phasage" });
    fireEvent.change(screen.getByLabelText("Texte"), { target: { value: "Long." } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect((await screen.findByRole("alert")).textContent).toBe("Texte trop long.");
  });
});
