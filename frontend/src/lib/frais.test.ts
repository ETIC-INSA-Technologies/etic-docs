/**
 * Parité de `apercuFrais` avec le serveur : le jeu de cas partagé avec pytest et la carte
 * (`backend/tests/parite_frais.json`), dont les attendus sont ceux du serveur, qui fait foi.
 */
import { describe, expect, it } from "vitest";
import { apercuFrais, type CleFrais, type SaisiesFrais } from "./frais";

interface CasParite {
  nom: string;
  prix_sans_frais: number | null;
  saisies: SaisiesFrais;
  montants: Record<CleFrais, number | null>;
  montant_total: number | null;
  /** Copies qui s'écartent du serveur sur ce cas, en attendant qu'il soit tranché. */
  ecarts_connus?: string[];
}

// Hors de `frontend/` : lu à l'exécution, pas à la compilation — l'image de l'admin se
// construit sans le dossier `backend/`.
const chemin = new URL("../../../backend/tests/parite_frais.json", import.meta.url).href;
const { default: jeu } = (await import(/* @vite-ignore */ chemin)) as {
  default: { cas: CasParite[] };
};

describe("apercuFrais : même résultat que le serveur", () => {
  for (const cas of jeu.cas) {
    const tester = cas.ecarts_connus?.includes("admin") ? it.fails : it;
    tester(cas.nom, () => {
      const apercu = apercuFrais(cas.prix_sans_frais, cas.saisies);

      expect(apercu.montants).toEqual(cas.montants);
      expect(apercu.montantTotal).toBe(cas.montant_total);
    });
  }
});
