import { EVENEMENT_NON_AUTHENTIFIE, ErreurApi } from "@etic-insa/auth";
import { describe, expect, it, vi } from "vitest";
import type { GenerationEcriture, LancementDocumentEcriture } from "../types/api";
import { api } from "./client";
import { agirSignature } from "./documents";
import { exporterPdf, genererDocument } from "./generation";
import { lancerDepuisDocument } from "./phasage";

/**
 * Le client commun (`creerClientHttp`) a ses propres tests dans `@etic-insa/auth` :
 * ici, seulement la façon dont l'admin le règle — session par cookie, 401 signalé à
 * l'`AuthProvider`.
 */

function reponse(status: number, corps: unknown): Response {
  return new Response(JSON.stringify(corps), {
    status,
    headers: { "content-type": "application/json" },
  });
}

describe("api", () => {
  it("envoie les cookies de session et lève une ErreurApi typée", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      reponse(403, { error: { code: "forbidden", message: "Permission insuffisante." } }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(api.get("/api/v1/documents")).rejects.toMatchObject({
      name: "ErreurApi",
      status: 403,
      code: "forbidden",
    });

    // `credentials: "include"` est indispensable : la session est un cookie
    // httpOnly posé par le backend.
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({ credentials: "include" });
  });

  it("signale un 401 à l'AuthProvider, et lui seul", async () => {
    const ecouteur = vi.fn();
    globalThis.addEventListener(EVENEMENT_NON_AUTHENTIFIE, ecouteur);
    try {
      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(reponse(500, { error: { code: "internal_error" } })),
      );
      await expect(api.get("/api/v1/etudes")).rejects.toBeInstanceOf(ErreurApi);
      expect(ecouteur).not.toHaveBeenCalled();

      vi.stubGlobal(
        "fetch",
        vi.fn().mockResolvedValue(reponse(401, { error: { code: "unauthenticated" } })),
      );
      await expect(api.get("/api/v1/etudes")).rejects.toBeInstanceOf(ErreurApi);
      expect(ecouteur).toHaveBeenCalledTimes(1);
    } finally {
      globalThis.removeEventListener(EVENEMENT_NON_AUTHENTIFIE, ecouteur);
    }
  });
});

describe("délai des routes longues", () => {
  it("donne 90 s à la génération, à l'export, à l'envoi en signature et à l'analyse d'un document", async () => {
    const post = vi.spyOn(api, "post").mockResolvedValue({});
    try {
      await genererDocument({} as GenerationEcriture);
      await exporterPdf(7);
      await agirSignature(7, "envoyer");
      await lancerDepuisDocument("42", {} as LancementDocumentEcriture);
      expect(post).toHaveBeenCalledTimes(4);
      for (const appel of post.mock.calls) {
        expect(appel[2]).toEqual({ delaiMax: 90_000 });
      }

      // Annuler un envoi ne parle qu'à LiveConsent : le délai commun.
      post.mockClear();
      await agirSignature(7, "annuler");
      expect(post.mock.calls[0]?.[2]).toBeUndefined();
    } finally {
      post.mockRestore();
    }
  });
});
