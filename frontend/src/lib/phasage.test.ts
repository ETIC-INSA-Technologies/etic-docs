/**
 * Présentation de ce qu'une analyse de phasage rend.
 *
 * Le serveur rédige le champ d'un manque et les valeurs d'un écart ; l'admin
 * n'en garde que le regroupement des manques, qui coupe sur le séparateur du
 * libellé servi, et la couleur d'un état.
 */
import { describe, expect, it } from "vitest";
import { grouperManques, tonEtatAnalyse } from "./phasage";

describe("manques", () => {
  it("groupe les manques par ce qu'ils concernent", () => {
    const groupes = grouperManques([
      { champ: "phases[0].date_debut", champ_libelle: "Phase 1 · date de début", raison: "Pas de date." },
      { champ: "phases[0].nb_jeh", champ_libelle: "Phase 1 · nombre de JEH", raison: "Pas de JEH." },
      {
        champ: "synthese.limites",
        champ_libelle: "Synthèse · limites de l'étude",
        raison: "Pas de limites.",
      },
    ]);

    expect(groupes.map((groupe) => groupe.titre)).toEqual(["Phase 1", "Synthèse"]);
    expect(groupes[0]?.manques.map((manque) => manque.libelle)).toEqual([
      "date de début",
      "nombre de JEH",
    ]);
  });

  it("garde son titre complet à un manque qui ne porte que sur une liste", () => {
    const [groupe] = grouperManques([
      { champ: "phases", champ_libelle: "Phases", raison: "Aucune phase décrite." },
    ]);
    expect(groupe?.titre).toBe("Phases");
    expect(groupe?.manques[0]?.libelle).toBe("Phases");
  });
});

describe("présentation d'un état", () => {
  it("donne un ton à chaque état", () => {
    expect(tonEtatAnalyse("prete")).toBe("accent");
    expect(tonEtatAnalyse("appliquee")).toBe("ok");
    expect(tonEtatAnalyse("abandonnee")).toBe("neutre");
  });
});
