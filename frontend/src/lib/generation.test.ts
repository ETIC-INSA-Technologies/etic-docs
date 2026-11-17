/**
 * Ce que la génération dit, relu par l'écran — GEN-04, GEN-06.
 *
 * Les propriétés vérifiées ici sont celles dont dépend l'affichage d'un refus :
 *   • les données manquantes se lisent aussi bien dans l'aperçu que dans le refus qui suit
 *     un clic, parce qu'elles y sont sous la même forme ;
 *   • un refus de confirmation se reconnaît à son motif MACHINE, pas à son texte, et porte
 *     l'avenant suggéré.
 */
import { describe, expect, it } from "vitest";
import { ErreurApi } from "@etic-insa/auth";
import {
  donneesManquantesDuRefus,
  grouperDonneesManquantes,
  refusConfirmation,
  refusRendApercuPerime,
  refusSansPhoto,
  refusRepartitionASaisir,
} from "./generation";
import type { DonneeManquante } from "../types/api";

function manquante(modifications: Partial<DonneeManquante> & { cle: string }): DonneeManquante {
  return {
    source: null,
    libelle: "Donnée",
    origine: "hubspot",
    origine_libelle: "HubSpot",
    message: "Renseignez la propriété dans HubSpot.",
    destination: null,
    ...modifications,
  };
}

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
    const erreur = new ErreurApi(409, "conflict", "Refus.", {
      raison: "donnees_manquantes",
      donnees_manquantes: [
        {
          cle: "taux_retribution",
          source: "intervenant.taux_retribution",
          libelle: "Taux de rétribution",
          origine: "retribution",
          origine_libelle: "Rétribution des intervenants",
          message: "Générez d'abord la proposition commerciale.",
          destination: { libelle: "Régler les taux", onglet: "intervenants" },
        },
        {
          cle: "phase",
          source: null,
          libelle: "Phase",
          origine: "phasage",
          origine_libelle: "Phasage technique",
          message: "Appliquez une analyse.",
          // Un onglet inconnu : la donnée reste, sans bouton.
          destination: { libelle: "Ailleurs", onglet: "inconnu" },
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
        destination: { libelle: "Régler les taux", onglet: "intervenants" },
      },
      {
        cle: "phase",
        source: null,
        libelle: "Phase",
        origine: "phasage",
        origine_libelle: "Phasage technique",
        message: "Appliquez une analyse.",
        destination: null,
      },
    ]);
  });

  it("ignore un refus d'une autre nature, et une entrée inexploitable", () => {
    expect(donneesManquantesDuRefus(new ErreurApi(409, "conflict", "Autre chose."))).toEqual([]);
    expect(
      donneesManquantesDuRefus(
        new ErreurApi(409, "conflict", "Refus.", {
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
    const erreur = new ErreurApi(422, "validation_error", "Document déjà signé.", {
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
      avenant: { id: 2, code: "AV", code_affiche: "AV", libelle: "Avenant" },
    });
  });

  it("ne confond pas un autre refus de validation avec lui", () => {
    const erreur = new ErreurApi(422, "validation_error", "Champ invalide.", {
      errors: [{ loc: ["body", "hubspot_contact_id"], type: "intervenant_hors_etude", msg: "Non." }],
    });

    expect(refusConfirmation(erreur)).toBeNull();
    expect(refusConfirmation(new ErreurApi(409, "conflict", "Refus."))).toBeNull();
  });
});

describe("refusRendApercuPerime", () => {
  it.each([
    "brouillon_modifie",
    "brouillon_concurrent",
    "avenant_concurrent",
    "numero_intervenant_concurrent",
  ])("reconnaît le conflit %s", (raison) => {
    expect(refusRendApercuPerime(new ErreurApi(409, "conflict", "Refus.", { raison }))).toBe(true);
  });

  it("reconnaît la confirmation requise", () => {
    const erreur = new ErreurApi(422, "validation_error", "Signé.", {
      errors: [{ loc: ["body", "confirmation"], type: "confirmation_requise", msg: "Signé." }],
    });
    expect(refusRendApercuPerime(erreur)).toBe(true);
  });

  it("reconnaît l'accord de générer sans photo, qui n'est pas une confirmation (GEN-19)", () => {
    const erreur = new ErreurApi(422, "validation_error", "Photo absente.", {
      errors: [{ loc: ["body", "sans_photo"], type: "confirmation_requise", msg: "Photo." }],
      photos: [],
    });
    expect(refusSansPhoto(erreur)).toBe(true);
    expect(refusConfirmation(erreur)).toBeNull();
    expect(refusRendApercuPerime(erreur)).toBe(true);
  });

  it("laisse l'aperçu pour un autre refus", () => {
    expect(
      refusRendApercuPerime(new ErreurApi(409, "conflict", "Refus.", { raison: "donnees_manquantes" })),
    ).toBe(false);
    expect(refusRendApercuPerime(new ErreurApi(409, "conflict", "Refus."))).toBe(false);
    expect(refusRendApercuPerime(new Error("réseau"))).toBe(false);
    expect(refusSansPhoto(new ErreurApi(409, "conflict", "Refus."))).toBe(false);
    // Une correction refusée relance l'aperçu elle-même (`refusRepartitionASaisir`).
    expect(
      refusRendApercuPerime(
        new ErreurApi(409, "conflict", "Refus.", { raison: "correction_incoherente" }),
      ),
    ).toBe(false);
  });
});

describe("refusRepartitionASaisir", () => {
  const omission = { raison: "correction_incoherente", ecarts: ["repartition_a_saisir"] };

  it("reconnaît une correction qui omet un intervenant ajouté dans HubSpot", () => {
    expect(refusRepartitionASaisir(new ErreurApi(409, "conflict", "Refus.", omission))).toBe(true);
  });

  it.each([
    ["une étude incohérente", { raison: "etude_incoherente" }],
    ["un autre écart", { raison: "correction_incoherente", ecarts: ["autre"] }],
    ["un refus sans écart", { raison: "correction_incoherente" }],
  ])("ignore %s", (_cas, details) => {
    expect(refusRepartitionASaisir(new ErreurApi(409, "conflict", "Refus.", details))).toBe(false);
  });

  it("ignore une erreur qui n'est pas un refus de l'API", () => {
    expect(refusRepartitionASaisir(new Error("réseau"))).toBe(false);
  });
});
