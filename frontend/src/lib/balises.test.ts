/** Saisie textuelle des balises d'un type (ADM-03, §8.3). */
import { describe, expect, it } from "vitest";
import { analyserBalises } from "./balises";

describe("analyse de la saisie des balises", () => {
  it("lit « cle = description » et conserve l'ordre des lignes", () => {
    expect(analyserBalises("client_nom = Nom du client\nnumero_etude")).toEqual([
      { cle: "client_nom", description: "Nom du client", ordre: 0 },
      { cle: "numero_etude", description: null, ordre: 1 },
    ]);
  });

  it("ignore les lignes vides plutôt que de les refuser", () => {
    expect(analyserBalises("\n  \nclient_nom\n\n")).toEqual([
      { cle: "client_nom", description: null, ordre: 0 },
    ]);
  });

  it("ne dédoublonne pas : c'est le serveur qui nomme la clé fautive", () => {
    // Dédoublonner ici ferait disparaître une balise sans que personne le voie.
    expect(analyserBalises("a\na").map((balise) => balise.cle)).toEqual(["a", "a"]);
  });

  it("garde le premier « = » comme séparateur, les suivants font partie du texte", () => {
    expect(analyserBalises("formule = a = b")[0]).toEqual({
      cle: "formule",
      description: "a = b",
      ordre: 0,
    });
  });
});
