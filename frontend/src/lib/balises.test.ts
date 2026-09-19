/** Saisie textuelle des balises d'un type (ADM-03, §8.3). */
import { describe, expect, it } from "vitest";
import { analyserBalises, memesBalises } from "./balises";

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

describe("comparaison d'une saisie aux balises enregistrées", () => {
  const enregistree = (cle: string, description: string | null, ordre: number) => ({
    id: ordre + 1,
    type_document_id: 1,
    cle,
    description,
    ordre,
    created_at: "2026-08-15T00:00:00Z",
  });

  it("ignore les espaces autour du « = », comme le serveur", () => {
    expect(
      memesBalises(analyserBalises("client_nom=Nom du client\nnumero_etude"), [
        enregistree("client_nom", "Nom du client", 0),
        enregistree("numero_etude", null, 1),
      ]),
    ).toBe(true);
  });

  it("voit une description, une clé ou un ordre différents", () => {
    const serveur = [enregistree("a", "x", 0), enregistree("b", null, 1)];
    expect(memesBalises(analyserBalises("a = y\nb"), serveur)).toBe(false);
    expect(memesBalises(analyserBalises("a = x\nc"), serveur)).toBe(false);
    expect(memesBalises(analyserBalises("b\na = x"), serveur)).toBe(false);
    expect(memesBalises(analyserBalises("a = x"), serveur)).toBe(false);
  });

  it("ne compte que l'ordre relatif, pas les valeurs d'`ordre`", () => {
    // Une liste écrite par un autre client peut présenter des trous.
    expect(
      memesBalises(analyserBalises("a\nb"), [enregistree("b", null, 7), enregistree("a", null, 3)]),
    ).toBe(true);
  });
});
