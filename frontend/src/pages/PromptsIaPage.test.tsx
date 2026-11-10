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
  groupe: "Analyse d'un document",
  libelle: "Prompt système",
  description: "Règles permanentes de l'extraction.",
  defaut: "Défaut système.",
  valeur: "Défaut système.",
  modifie: false,
};

const ANALYSE: PromptIA = {
  cle: "ia.prompt.phasage.analyse",
  groupe: "Analyse d'un document",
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

    expect(await screen.findByRole("heading", { name: "Analyse d'un document" })).toBeDefined();
    expect(carte("Prompt système").queryByText("Modifié")).toBeNull();
    expect(carte("Consigne d'analyse").getByText("Modifié")).toBeDefined();
    // Le ↶ seulement pour un texte qui s'écarte du défaut ; masqué, il garde sa place.
    expect(screen.queryByRole("button", { name: /du champ Prompt système/ })).toBeNull();
    expect(
      screen.getByRole("button", {
        name: "Rétablir la valeur par défaut (Défaut analyse.) du champ Consigne d'analyse",
      }),
    ).toBeDefined();
    // Ni « Rétablir le défaut » ni « Défaut : … » écrits : l'infobulle seule le dit.
    expect(screen.queryByText(/Rétablir/)).toBeNull();
    // Un seul libellé par champ : le nom du prompt.
    expect(screen.getByRole("textbox", { name: "Prompt système" }).tagName).toBe("TEXTAREA");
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

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), { target: { value: "Long." } });
    fireEvent.change(screen.getByRole("textbox", { name: "Consigne d'analyse" }), {
      target: { value: "Analyse revue." },
    });
    expect(screen.getAllByRole("button", { name: "Enregistrer" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() => expect(corps).toHaveLength(2));
    expect(await screen.findByText("Texte trop long.")).toBeDefined();
    expect(screen.getByRole("textbox", { name: "Prompt système" }).getAttribute("aria-invalid")).toBe("true");
    expect(screen.getByRole("textbox", { name: "Consigne d'analyse" }).getAttribute("aria-invalid")).toBeNull();
  });

  it("range chaque prompt sous le groupe que l'API lui donne, dans l'ordre servi", async () => {
    const SYSTEME_CC: PromptIA = {
      ...SYSTEME,
      cle: "ia.prompt.convention_cadre.systeme",
      groupe: "Analyse d'une convention cadre",
      defaut: "Défaut CC.",
      valeur: "Défaut CC.",
    };
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/prompts-ia", () => reponseJson([SYSTEME, ANALYSE, SYSTEME_CC])],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    const cc = await screen.findByRole("heading", { level: 2, name: "Analyse d'une convention cadre" });
    const titres = screen
      .getAllByRole("heading", { level: 2 })
      .map((titre) => titre.textContent)
      .filter((titre) => titre?.startsWith("Analyse"));
    expect(titres).toEqual([
      "Analyse d'un document",
      "Analyse d'une convention cadre",
    ]);
    const groupeCc = within(cc.closest<HTMLElement>("[data-slot='card']")!);
    expect(groupeCc.getByDisplayValue("Défaut CC.")).toBeDefined();
    expect(groupeCc.queryByDisplayValue("Texte réglé.")).toBeNull();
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

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    // Rien de modifié : rien à enregistrer (la barre ne reste que pour le ↶ général).
    expect(
      screen.getByRole("button", { name: "Enregistrer" }).getAttribute("aria-disabled"),
    ).toBe("true");
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), { target: { value: "Nouveau." } });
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

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), { target: { value: "   " } });

    expect(screen.getByText("Le texte ne peut pas être vide.")).toBeDefined();
    expect(screen.getByRole("textbox", { name: "Prompt système" }).getAttribute("aria-invalid")).toBe("true");
    expect(
      screen.getByRole("button", { name: "Enregistrer" }).getAttribute("aria-disabled"),
    ).toBe("true");
  });

  it("retient la navigation qui perdrait un prompt modifié", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([SYSTEME])]]);
    const { router } = rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), { target: { value: "Autre." } });
    await act(() => router.navigate("/parametres"));

    const dialogue = within(await screen.findByRole("alertdialog"));
    fireEvent.click(dialogue.getByRole("button", { name: "Rester sur la page" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(router.state.location.pathname).toBe("/parametres/prompts-ia");
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Prompt système" }).value).toBe("Autre.");
  });

  it("le ↶ remplit le champ du défaut et lui rend le focus ; « Enregistrer » l'écrit", async () => {
    const ecritures: { url: string; methode: string; corps: unknown }[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/prompts-ia",
        (url, init) => {
          const methode = init?.method ?? "GET";
          if (methode === "GET") return reponseJson([SYSTEME, ANALYSE]);
          ecritures.push({ url, methode, corps: JSON.parse(String(init?.body)) });
          return reponseJson({ ...ANALYSE, valeur: ANALYSE.defaut, modifie: false });
        },
      ],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    const champ = await screen.findByRole<HTMLTextAreaElement>("textbox", {
      name: "Consigne d'analyse",
    });
    fireEvent.click(screen.getByRole("button", { name: /du champ Consigne d'analyse/ }));

    // Pas de confirmation, rien d'écrit : le champ seul est rempli.
    expect(screen.queryByRole("alertdialog")).toBeNull();
    expect(champ.value).toBe("Défaut analyse.");
    await waitFor(() => expect(document.activeElement).toBe(champ));
    expect(screen.queryByRole("button", { name: /du champ Consigne d'analyse/ })).toBeNull();
    expect(ecritures).toHaveLength(0);

    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
    await waitFor(() =>
      expect(ecritures).toEqual([
        {
          url: "/api/v1/prompts-ia/ia.prompt.phasage.analyse",
          methode: "PUT",
          corps: { texte: "Défaut analyse." },
        },
      ]),
    );
    await waitFor(() => expect(carte("Consigne d'analyse").queryByText("Modifié")).toBeNull());
  });

  it("cite le début d'un long texte par défaut, pas le texte entier", async () => {
    const long = { ...ANALYSE, defaut: `Tu analyses ${"le document de l'étude ".repeat(20)}` };
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([long])]]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    const retour = await screen.findByRole("button", { name: /du champ Consigne d'analyse/ });
    const nom = retour.getAttribute("aria-label") ?? "";
    expect(nom).toMatch(/\(Tu analyses le document .*…\) du champ$/);
    expect(nom.length).toBeLessThan(120);
  });

  it("« Annuler » revient au texte enregistré, pas au défaut", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([SYSTEME, ANALYSE])]]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    const champ = await screen.findByRole<HTMLTextAreaElement>("textbox", {
      name: "Consigne d'analyse",
    });
    fireEvent.change(champ, { target: { value: "Autre chose." } });
    fireEvent.click(screen.getByRole("button", { name: "Annuler" }));

    expect(champ.value).toBe("Texte réglé.");
  });

  it("le ↶ général rétablit tous les textes sans rien écrire", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/prompts-ia", () => reponseJson([SYSTEME, ANALYSE])],
    ]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), {
      target: { value: "Système revu." },
    });
    fireEvent.click(screen.getByRole("button", { name: "Rétablir toutes les valeurs par défaut" }));

    expect(
      screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Prompt système" }).value,
    ).toBe("Défaut système.");
    expect(
      screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Consigne d'analyse" }).value,
    ).toBe("Défaut analyse.");
    expect(simulation.appels.some((appel) => appel.methode !== "GET")).toBe(false);
  });

  it("n'offre pas le ↶ général quand seule la saisie s'écarte du défaut", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/prompts-ia", () => reponseJson([SYSTEME])]]);
    rendrePage(<PromptsIaPage />, "/parametres/prompts-ia");

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), {
      target: { value: "Autre." },
    });
    expect(screen.getByRole("button", { name: "Annuler" })).toBeDefined();
    expect(
      screen.queryByRole("button", { name: "Rétablir toutes les valeurs par défaut" }),
    ).toBeNull();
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

    await screen.findByRole("heading", { name: "Analyse d'un document" });
    fireEvent.change(screen.getByRole("textbox", { name: "Prompt système" }), { target: { value: "Long." } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Texte trop long.")).toBeDefined();
    expect(screen.getByRole("textbox", { name: "Prompt système" }).getAttribute("aria-invalid")).toBe("true");
    // Sous le champ seulement, sans bandeau ni code.
    expect(screen.queryByText(/validation_error/)).toBeNull();
  });
});
