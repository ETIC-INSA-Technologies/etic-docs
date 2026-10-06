/**
 * Ce que la génération dit, relu par l'écran — GEN-04, GEN-06, GEN-08.
 *
 * Les propriétés vérifiées ici sont celles dont dépend l'affichage d'un refus :
 *   • les données manquantes se lisent aussi bien dans l'aperçu que dans le refus qui suit
 *     un clic, parce qu'elles y sont sous la même forme ;
 *   • un refus de confirmation se reconnaît à son motif MACHINE, pas à son texte, et porte
 *     l'avenant suggéré ;
 *   • un taux inhabituel se juge sur les seuils SERVIS, jamais sur des bornes recopiées.
 */
import { describe, expect, it } from "vitest";
import { ApiError } from "../api/client";
import {
  donneesManquantesDuRefus,
  grouperDonneesManquantes,
  refusConfirmation,
  tauxInhabituel,
  tauxSaisi,
} from "./generation";
import type { DonneeManquante, FenetreRetribution } from "../types/api";

function manquante(modifications: Partial<DonneeManquante> & { cle: string }): DonneeManquante {
  return {
    source: null,
    libelle: "Donnée",
    origine: "hubspot",
    origine_libelle: "HubSpot",
    message: "Renseignez la propriété dans HubSpot.",
    ...modifications,
  };
}

const FENETRE: FenetreRetribution = {
  etude_id: 42,
  taux: [],
  pas_pourcent: 1,
  seuil_usuel_min_pourcent: 50,
  seuil_usuel_max_pourcent: 60,
  message_inhabituel: "Taux inhabituel : vérifiez-le avant de confirmer.",
};

describe("données manquantes groupées par provenance", () => {
  it("groupe par origine, dans l'ordre du serveur, avec le libellé qu'il rédige", () => {
    const groupes = grouperDonneesManquantes([
      manquante({ cle: "client_nom" }),
      manquante({
        cle: "phase_1",
        origine: "phasage",
        origine_libelle: "Phasage technique",
      }),
      manquante({ cle: "client_email" }),
    ]);

    expect(groupes.map((groupe) => groupe.libelle)).toEqual(["HubSpot", "Phasage technique"]);
    expect(groupes[0]?.elements.map((donnee) => donnee.cle)).toEqual([
      "client_nom",
      "client_email",
    ]);
  });
});

describe("refus d'une génération faute de données", () => {
  it("relit la liste que porte le refus, telle que le serveur la rédige", () => {
    const erreur = new ApiError(409, "conflict", "Refus.", {
      raison: "donnees_manquantes",
      donnees_manquantes: [
        {
          cle: "taux_retribution",
          source: "intervenant.taux_retribution",
          libelle: "Taux de rétribution",
          origine: "retribution",
          origine_libelle: "Rétribution des intervenants",
          message: "Générez d'abord la proposition commerciale.",
        },
      ],
    });

    expect(donneesManquantesDuRefus(erreur)).toEqual([
      {
        cle: "taux_retribution",
        source: "intervenant.taux_retribution",
        libelle: "Taux de rétribution",
        origine: "retribution",
        origine_libelle: "Rétribution des intervenants",
        message: "Générez d'abord la proposition commerciale.",
      },
    ]);
  });

  it("ignore un refus d'une autre nature, et une entrée inexploitable", () => {
    expect(donneesManquantesDuRefus(new ApiError(409, "conflict", "Autre chose."))).toEqual([]);
    expect(
      donneesManquantesDuRefus(
        new ApiError(409, "conflict", "Refus.", {
          raison: "donnees_manquantes",
          // Sans libellé ni phrase d'action, la ligne n'apprendrait rien : elle est écartée
          // plutôt que d'afficher un vide.
          donnees_manquantes: [{ cle: "x" }],
        }),
      ),
    ).toEqual([]);
    expect(donneesManquantesDuRefus(new Error("réseau"))).toEqual([]);
  });
});

describe("refus qui attend une confirmation", () => {
  it("se reconnaît à son motif machine et porte l'avenant suggéré", () => {
    const erreur = new ApiError(422, "validation_error", "Document déjà signé.", {
      errors: [
        {
          loc: ["body", "confirmation"],
          type: "confirmation_requise",
          msg: "Ce document est signé : passez plutôt par un avenant.",
        },
      ],
      avenant: { id: 2, code: "AV", libelle: "Avenant" },
    });

    expect(refusConfirmation(erreur)).toEqual({
      message: "Ce document est signé : passez plutôt par un avenant.",
      avenant: { id: 2, code: "AV", libelle: "Avenant" },
    });
  });

  it("ne confond pas un autre refus de validation avec lui", () => {
    const erreur = new ApiError(422, "validation_error", "Champ invalide.", {
      errors: [{ loc: ["body", "hubspot_contact_id"], type: "intervenant_hors_etude", msg: "Non." }],
    });

    expect(refusConfirmation(erreur)).toBeNull();
    expect(refusConfirmation(new ApiError(409, "conflict", "Refus."))).toBeNull();
  });
});

describe("saisie d'un taux de rétribution", () => {
  it("n'accepte qu'un entier de 0 à 100, le pas de la fenêtre étant de 1 %", () => {
    expect(tauxSaisi("55")).toBe(55);
    expect(tauxSaisi(" 0 ")).toBe(0);
    expect(tauxSaisi("100")).toBe(100);
    expect(tauxSaisi("")).toBeNull();
    expect(tauxSaisi("55,5")).toBeNull();
    expect(tauxSaisi("55.5")).toBeNull();
    expect(tauxSaisi("101")).toBeNull();
    expect(tauxSaisi("-5")).toBeNull();
  });

  it("juge « inhabituel » sur les seuils servis, jamais sur des bornes recopiées", () => {
    expect(tauxInhabituel(45, FENETRE)).toBe(true);
    expect(tauxInhabituel(65, FENETRE)).toBe(true);
    expect(tauxInhabituel(50, FENETRE)).toBe(false);
    expect(tauxInhabituel(60, FENETRE)).toBe(false);
    // Un contrôle vide n'a rien d'inhabituel : il est à remplir.
    expect(tauxInhabituel(null, FENETRE)).toBe(false);
    // Des seuils différents changent le verdict sans qu'une ligne de code bouge ici.
    expect(tauxInhabituel(45, { ...FENETRE, seuil_usuel_min_pourcent: 40 })).toBe(false);
  });
});
