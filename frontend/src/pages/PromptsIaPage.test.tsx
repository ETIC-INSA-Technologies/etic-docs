/**
 * Prompts IA — textes envoyés à l'IA, réglables et rétablis un par un (ADM-04).
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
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
    // « Rétablir le défaut » seulement pour un texte modifié : jamais inactif à l'écran.
    expect(carte("Prompt système").queryByRole("button", { name: "Rétablir le défaut" })).toBeNull();
    expect(
      carte("Consigne d'analyse").getByRole("button", { name: "Rétablir le défaut" }),
    ).toHaveProperty("disabled", false);
    // Un seul libellé par champ : le nom du prompt.
    expect(screen.getByLabelText("Prompt système").tagName).toBe("TEXTAREA");
    expect(screen.queryByLabelText("Texte")).toBeNull();
  });

  it("enregistre d'un seul geste chaque prompt modifié, et dit un refus sous son champ", async () => {
    const corps: { url: string; corps: unknown }[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/prompts-ia",
        (url, init) => {
          if (init?.method !== "PUT") return reponseJson([SYSTEME, ANALYSE]);
          corps.push({ url, corps: JSON.parse(String(init.body)) });
          return url.endsWith(SYSTEME.cle)
            ? reponseErreur("validation_error", 422, {
                errors: [{ loc: ["body", "texte"], msg: "Texte trop long.", type: "x" }],
              })
            : reponseJson({ ...ANALYSE, valeur: "Analyse revue." });
        },
      ],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse du phasage" });
    fireEvent.change(screen.getByLabelText("Prompt système"), { target: { value: "Long." } });
    fireEvent.change(screen.getByLabelText("Consigne d'analyse"), {
      target: { value: "Analyse revue." },
    });
    expect(screen.getAllByRole("button", { name: "Enregistrer" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(2));
    expect(await screen.findByText("Texte trop long.")).toBeDefined();
    expect(screen.getByLabelText("Prompt système").getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByLabelText("Consigne d'analyse").getAttribute("aria-invalid")).toBeNull();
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
    // Rien de modifié : pas de barre d'enregistrement.
    expect(screen.queryByRole("button", { name: "Enregistrer" })).toBeNull();
    fireEvent.change(screen.getByLabelText("Prompt système"), { target: { value: "Nouveau." } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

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
    fireEvent.change(screen.getByLabelText("Prompt système"), { target: { value: "   " } });

    expect(screen.getByText("Le texte ne peut pas être vide.")).toBeDefined();
    expect(screen.getByLabelText("Prompt système").getAttribute("aria-invalid")).toBe("true");
    expect(
      screen.getByRole("button", { name: "Enregistrer" }).getAttribute("aria-disabled"),
    ).toBe("true");
  });

  it("retient la navigation qui perdrait un prompt modifié", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([SYSTEME])]]);
    const { router } = rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse du phasage" });
    fireEvent.change(screen.getByLabelText("Prompt système"), { target: { value: "Autre." } });
    await act(() => router.navigate("/parametres"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialogue.getByRole("button", { name: "Rester sur la page" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/parametres/prompts-ia");
    expect(screen.getByLabelText<HTMLTextAreaElement>("Prompt système").value).toBe("Autre.");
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
      (carte("Consigne d'analyse").getByLabelText("Consigne d'analyse") as HTMLTextAreaElement).value,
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
    fireEvent.change(screen.getByLabelText("Prompt système"), { target: { value: "Long." } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Texte trop long.")).toBeDefined();
    expect(screen.getByLabelText("Prompt système").getAttribute("aria-invalid")).toBe("true");
    // Sous le champ seulement, sans bandeau ni code.
    expect(screen.queryByText(/validation_error/)).toBeNull();
  });
});
