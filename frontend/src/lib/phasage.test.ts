/**
 * Traduction de ce qu'une analyse de phasage rend brut.
 *
 * Deux choses seulement arrivent sans libellé du serveur, et ce sont exactement
 * celles qu'un utilisateur ne peut pas lire telles quelles : le chemin d'un
 * champ manquant, et les deux valeurs nues d'un écart. Ce test fixe ce qu'elles
 * deviennent — y compris pour un chemin que le schéma d'extraction ajouterait
 * demain, qui doit s'afficher imparfaitement plutôt que disparaître.
 */
import { describe, expect, it } from "vitest";
import {
  ecartSansContrepartie,
  formaterValeurEcart,
  grouperManques,
  libelleChamp,
  tonEtatAnalyse,
} from "./phasage";

describe("chemin d'un manque", () => {
  it("nomme les champs du résultat en langage métier", () => {
    expect(libelleChamp("synthese.objectifs")).toBe("Synthèse · objectifs de l'étude");
    expect(libelleChamp("phases")).toBe("Phases");
    expect(libelleChamp("livrables[2].format")).toBe("Livrable 3 · format de livraison");
  });

  it("compte les listes à partir de 1, là où le chemin compte à partir de 0", () => {
    expect(libelleChamp("phases[0].date_debut")).toBe("Phase 1 · date de début");
    expect(libelleChamp("phases[1].intervenants[2].nb_jeh")).toBe(
      "Phase 2 · intervenant 3 · nombre de JEH",
    );
  });

  it("montre un segment inconnu tel quel plutôt que de le taire", () => {
    expect(libelleChamp("phases[0].cadence_livraison")).toBe("Phase 1 · cadence_livraison");
    expect(libelleChamp("")).toBe("");
  });

  it("groupe les manques par ce qu'ils concernent", () => {
    const groupes = grouperManques([
      { champ: "phases[0].date_debut", raison: "Pas de date." },
      { champ: "phases[0].nb_jeh", raison: "Pas de JEH." },
      { champ: "synthese.limites", raison: "Pas de limites." },
    ]);

    expect(groupes.map((groupe) => groupe.titre)).toEqual(["Phase 1", "Synthèse"]);
    expect(groupes[0]?.manques.map((manque) => manque.libelle)).toEqual([
      "date de début",
      "nombre de JEH",
    ]);
  });

  it("garde son titre complet à un manque qui ne porte que sur une liste", () => {
    const [groupe] = grouperManques([{ champ: "phases", raison: "Aucune phase décrite." }]);
    expect(groupe?.titre).toBe("Phases");
    expect(groupe?.manques[0]?.libelle).toBe("Phases");
  });
});

describe("valeurs d'un écart", () => {
  it("compte en euros ce qui est un prix, et en unités le reste", () => {
    expect(formaterValeurEcart("prix_total", 1800)).toContain("€");
    expect(formaterValeurEcart("total_jeh", 12)).toBe("12");
  });

  it("énumère les noms que le document cite", () => {
    expect(formaterValeurEcart("intervenant_introuvable", ["Camille Martin", "Alex Dupont"])).toBe(
      "Camille Martin, Alex Dupont",
    );
  });

  it("distingue une absence de contrepartie d'une valeur nulle", () => {
    expect(
      ecartSansContrepartie({
        ecart: "intervenant_introuvable",
        ecart_libelle: "Intervenants sans contact correspondant",
        valeurs: { etic_docs: ["Camille Martin"], hubspot: null },
      }),
    ).toBe(true);
    expect(
      ecartSansContrepartie({
        ecart: "total_jeh",
        ecart_libelle: "Nombre total de JEH",
        valeurs: { etic_docs: 12, hubspot: 10 },
      }),
    ).toBe(false);
    // Un zéro CÔTÉ HUBSPOT est une valeur, pas une absence.
    expect(
      ecartSansContrepartie({
        ecart: "total_jeh",
        ecart_libelle: "Nombre total de JEH",
        valeurs: { etic_docs: 12, hubspot: 0 },
      }),
    ).toBe(false);
  });
});

describe("présentation d'un état", () => {
  it("donne un ton à chaque état connu, et reste neutre sur un état inconnu", () => {
    expect(tonEtatAnalyse("prete")).toBe("accent");
    expect(tonEtatAnalyse("appliquee")).toBe("ok");
    expect(tonEtatAnalyse("etat_futur")).toBe("neutre");
  });
});
