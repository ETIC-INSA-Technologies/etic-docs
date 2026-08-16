import { describe, expect, it } from "vitest";
import { libelleAction, libelleRole, libelleStatut, tonStatut } from "./libelles";

describe("libellés des listes contrôlées", () => {
  it("accentue les statuts stockés en ASCII (DATABASE.md §2)", () => {
    expect(libelleStatut("envoye")).toBe("Envoyé");
    expect(libelleStatut("signe")).toBe("Signé");
    expect(libelleStatut("brouillon")).toBe("Brouillon");
  });

  it("laisse passer une valeur inconnue sans planter (extension du CHECK)", () => {
    expect(libelleStatut("importe")).toBe("importe");
    expect(tonStatut("importe")).toBe("neutre");
  });

  it("affiche les rôles MÉTIER et jamais les noms internes HubSpot (§5.2)", () => {
    // Piège documenté du cahier : le rôle métier « Client » a pour nom interne
    // `signataire`, et « Signataire » a pour nom interne `signataire_decideur`.
    // Le front ne manipule que les clés métier.
    expect(libelleRole("client")).toBe("Client.e");
    expect(libelleRole("signataire")).toBe("Signataire des documents légaux");
    expect(libelleRole("payeur")).toBe("Payeur");
  });

  it("traduit le vocabulaire d'action de l'audit", () => {
    expect(libelleAction("json.edition")).toBe("Édition du JSON d'étude");
    expect(libelleAction("action.inconnue")).toBe("action.inconnue");
  });
});
