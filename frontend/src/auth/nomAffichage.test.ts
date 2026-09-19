import { describe, expect, it } from "vitest";
import type { Me } from "../types/api";
import { LIBELLE_SESSION_INCONNUE, emailDistinct, nomAffichage } from "./nomAffichage";

function session(partiel: Partial<Me>): Me {
  return {
    membre_id: "11111111-2222-3333-4444-555555555555",
    permissions: [],
    is_superadmin: false,
    origine: "admin",
    ...partiel,
  };
}

describe("nomAffichage", () => {
  it("préfère le nom d'affichage servi par le backend", () => {
    // Personne : ETIC Members a composé « Prénom Nom ».
    expect(nomAffichage(session({ nom_affichage: "Camille Gestion", email: "c@etic.com" }))).toBe(
      "Camille Gestion",
    );
  });

  it("nomme un compte fonctionnel par son rôle", () => {
    // Un compte fonctionnel n'a pas de nom : `nom_affichage` porte son rôle, et
    // c'est lui qu'on montre — pas l'adresse technique du compte.
    expect(
      nomAffichage(
        session({ nom_affichage: "Responsable DSI", email: "responsable.dsi@etic-insa.com" }),
      ),
    ).toBe("Responsable DSI");
  });

  it("retombe sur l'e-mail quand aucun nom n'est connu", () => {
    expect(nomAffichage(session({ nom_affichage: null, email: "a@etic-insa.com" }))).toBe(
      "a@etic-insa.com",
    );
  });

  it("traite un libellé vide ou blanc comme absent", () => {
    // Un `""` servi par l'API ne doit pas produire une ligne vide à l'écran.
    expect(nomAffichage(session({ nom_affichage: "   ", email: "a@etic-insa.com" }))).toBe(
      "a@etic-insa.com",
    );
  });

  it("retombe sur l'identifiant de membre quand il n'y a pas d'e-mail", () => {
    expect(nomAffichage(session({ nom_affichage: null, email: null }))).toBe(
      "11111111-2222-3333-4444-555555555555",
    );
  });

  it("nomme l'absence de session sans planter", () => {
    expect(nomAffichage(null)).toBe(LIBELLE_SESSION_INCONNUE);
    expect(nomAffichage(undefined)).toBe(LIBELLE_SESSION_INCONNUE);
  });
});

describe("emailDistinct", () => {
  it("rappelle l'e-mail sous un nom d'affichage", () => {
    expect(emailDistinct(session({ nom_affichage: "Camille Gestion", email: "c@etic.com" }))).toBe(
      "c@etic.com",
    );
  });

  it("ne répète pas l'e-mail quand il sert déjà de libellé", () => {
    expect(emailDistinct(session({ nom_affichage: null, email: "a@etic-insa.com" }))).toBeNull();
    expect(emailDistinct(session({ nom_affichage: "Camille", email: null }))).toBeNull();
    expect(emailDistinct(null)).toBeNull();
  });
});
