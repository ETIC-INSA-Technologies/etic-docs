import { describe, expect, it } from "vitest";
import { STATUTS_DOCUMENT, TYPES_CONTRAT, libelleRole, libelleStatut } from "./libelles";

/*
 * Les textes eux-mêmes sont confrontés à ceux du backend par `backend/tests/test_libelles.py` :
 * ici, seulement ce qui relève des options (ordre, rôles métier).
 */
describe("options des listes déroulantes", () => {
  it("accentue les statuts stockés en ASCII (DATABASE.md §2)", () => {
    expect(libelleStatut("envoye")).toBe("Envoyé");
    expect(libelleStatut("signe")).toBe("Signé");
  });

  it("énumère les statuts dans l'ordre de leur cycle de vie", () => {
    expect(STATUTS_DOCUMENT).toEqual(["brouillon", "envoye", "signe"]);
  });

  it("énumère les types de contrat dans l'ordre du cahier", () => {
    expect(TYPES_CONTRAT).toEqual(["CE", "CC", "BC"]);
  });

  it("affiche les rôles MÉTIER et jamais les noms internes HubSpot (§5.2)", () => {
    // Piège documenté du cahier : le rôle métier « Client » a pour nom interne
    // `signataire`, et « Signataire » a pour nom interne `signataire_decideur`.
    // Le front ne manipule que les clés métier.
    expect(libelleRole("client")).toBe("Client.e");
    expect(libelleRole("signataire")).toBe("Signataire des documents légaux");
    expect(libelleRole("payeur")).toBe("Payeur");
  });
});
