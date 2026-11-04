import { EVENEMENT_NON_AUTHENTIFIE, ErreurApi } from "@etic-insa/auth";
import { describe, expect, it, vi } from "vitest";
import { api } from "./client";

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
