import { describe, expect, it, vi } from "vitest";
import {
  ApiError,
  CODE_REPONSE_NON_JSON,
  CODE_RESEAU,
  EVENEMENT_NON_AUTHENTIFIE,
  analyserEnveloppeErreur,
  apiFetch,
  queryString,
} from "./client";

/** Fabrique une réponse `fetch` minimale — plus lisible qu'un mock complet. */
function reponse(status: number, corps: unknown, contentType = "application/json"): Response {
  const texte = typeof corps === "string" ? corps : JSON.stringify(corps);
  return new Response(status === 204 ? null : texte, {
    status,
    headers: { "content-type": contentType },
  });
}

describe("analyserEnveloppeErreur — enveloppe { error: { code, message, details } }", () => {
  it("extrait code, message et details de l'enveloppe standard", () => {
    const erreur = analyserEnveloppeErreur(403, {
      error: {
        code: "forbidden",
        message: "Permission insuffisante.",
        details: { required_permission: "eticdocs.manage" },
      },
    });

    expect(erreur).toBeInstanceOf(ApiError);
    expect(erreur.status).toBe(403);
    expect(erreur.code).toBe("forbidden");
    expect(erreur.message).toBe("Permission insuffisante.");
    expect(erreur.details).toEqual({ required_permission: "eticdocs.manage" });
  });

  it("accepte une enveloppe sans details", () => {
    const erreur = analyserEnveloppeErreur(409, {
      error: { code: "study_number_mismatch", message: "Numéro divergent." },
    });
    expect(erreur.code).toBe("study_number_mismatch");
    expect(erreur.details).toBeNull();
  });

  it("retombe sur un code dérivé du statut quand le corps n'est pas une enveloppe", () => {
    // Cas réel : page d'erreur HTML d'un reverse proxy, backend à terre…
    const erreur = analyserEnveloppeErreur(502, "<html>502 Bad Gateway</html>");
    expect(erreur.code).toBe("external_service_unavailable");
    expect(erreur.message).not.toBe("");
    expect(erreur.estServiceExterneIndisponible).toBe(true);
  });

  it("retombe sur un code dérivé du statut quand le corps est vide", () => {
    expect(analyserEnveloppeErreur(401, null).code).toBe("unauthenticated");
    expect(analyserEnveloppeErreur(404, undefined).code).toBe("not_found");
    expect(analyserEnveloppeErreur(500, {}).code).toBe("internal_error");
  });

  it("ignore une enveloppe dont le code n'est pas une chaîne", () => {
    const erreur = analyserEnveloppeErreur(422, { error: { code: 42, message: "…" } });
    expect(erreur.code).toBe("validation_error");
  });

  it("remplace un message vide par un libellé par défaut lisible (NFR-06)", () => {
    const erreur = analyserEnveloppeErreur(404, { error: { code: "not_found", message: "  " } });
    expect(erreur.code).toBe("not_found");
    expect(erreur.message.trim().length).toBeGreaterThan(0);
  });

  it("reconnaît un stub backend (501 not_implemented)", () => {
    const erreur = analyserEnveloppeErreur(501, {
      error: { code: "not_implemented", message: "Non implémenté." },
    });
    expect(erreur.estAVenir).toBe(true);
    expect(erreur.estServiceExterneIndisponible).toBe(false);
  });
});

describe("apiFetch", () => {
  it("envoie les cookies de session et lève une ApiError typée", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      reponse(403, { error: { code: "forbidden", message: "Permission insuffisante." } }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiFetch("/api/v1/documents")).rejects.toMatchObject({
      name: "ApiError",
      status: 403,
      code: "forbidden",
    });

    // `credentials: "include"` est indispensable : la session est un cookie
    // httpOnly posé par le backend.
    expect(fetchMock.mock.calls[0]?.[1]).toMatchObject({ credentials: "include" });
  });

  it("émet l'événement global sur 401", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(reponse(401, { error: { code: "unauthenticated", message: "…" } })),
    );

    const ecouteur = vi.fn();
    globalThis.addEventListener(EVENEMENT_NON_AUTHENTIFIE, ecouteur);
    await expect(apiFetch("/api/v1/auth/me")).rejects.toBeInstanceOf(ApiError);
    globalThis.removeEventListener(EVENEMENT_NON_AUTHENTIFIE, ecouteur);

    expect(ecouteur).toHaveBeenCalledTimes(1);
  });

  it("n'émet pas l'événement pour un autre statut d'erreur", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(reponse(500, { error: { code: "internal_error", message: "…" } })),
    );

    const ecouteur = vi.fn();
    globalThis.addEventListener(EVENEMENT_NON_AUTHENTIFIE, ecouteur);
    await expect(apiFetch("/api/v1/etudes")).rejects.toBeInstanceOf(ApiError);
    globalThis.removeEventListener(EVENEMENT_NON_AUTHENTIFIE, ecouteur);

    expect(ecouteur).not.toHaveBeenCalled();
  });

  it("traduit une panne réseau en ApiError explicite plutôt qu'en rejet brut", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));

    const erreur = await apiFetch("/api/v1/etudes").catch((e: unknown) => e);
    expect(erreur).toBeInstanceOf(ApiError);
    expect((erreur as ApiError).code).toBe(CODE_RESEAU);
    expect((erreur as ApiError).status).toBe(0);
  });

  it("refuse un 200 HTML — /api non routé, index.html servi à la place de l'API", async () => {
    // Régression : sans ce contrôle, `GET /api/v1/auth/me` renvoyait la CHAÎNE
    // de l'index.html de la SPA, prise pour un `Me`. Résultat en production :
    // session fantôme sans droits, écran « Accès non autorisé » et bouton
    // « Se déconnecter » sans effet — au lieu d'un simple retour vers /login.
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(reponse(200, "<!doctype html><html></html>", "text/html")),
    );

    const erreur = await apiFetch("/api/v1/auth/me").catch((e: unknown) => e);
    expect(erreur).toBeInstanceOf(ApiError);
    expect((erreur as ApiError).code).toBe(CODE_REPONSE_NON_JSON);
  });

  it("renvoie le corps JSON d'une réponse réussie", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(reponse(200, { items: [], total: 0 })));
    await expect(apiFetch<{ total: number }>("/api/v1/etudes")).resolves.toEqual({
      items: [],
      total: 0,
    });
  });
});

describe("queryString", () => {
  it("omet les valeurs vides pour ne pas polluer l'URL des filtres", () => {
    expect(queryString({ etude: "0421", type: "", statut: undefined, limit: 25 })).toBe(
      "?etude=0421&limit=25",
    );
  });

  it("renvoie une chaîne vide quand aucun filtre n'est actif", () => {
    expect(queryString({ etude: "", statut: null })).toBe("");
  });
});
