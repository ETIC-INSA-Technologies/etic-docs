import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { simulerApi } from "../../test/rendu";
import type { PrixJehCorrigeable } from "../../lib/corrections";
import type { CorrectionsEcriture } from "../../types/api";
import { EditeurCorrections } from "./EditeurCorrections";

const PHASE = {
  numero: 1,
  titre: "Réalisation",
  nb_jeh: 10,
  prix_jeh: 500,
  semaine_debut: 1,
  semaine_fin: 4,
};

function rendre({
  prixJeh = null,
  livrablePhase = 1,
}: {
  prixJeh?: PrixJehCorrigeable | null;
  livrablePhase?: number | null;
} = {}) {
  simulerApi(null);
  const onEnregistrer = vi.fn<(corps: CorrectionsEcriture) => void>();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <EditeurCorrections
        phases={[PHASE]}
        livrables={[{ id: "a1", nom: "Site", phase: livrablePhase }]}
        optionsPhases={[]}
        intervenants={["101"]}
        repartitionStricte
        prixJeh={prixJeh}
        avertissement="Rien n'est encore écrit."
        libelleEnregistrer="Enregistrer"
        occupe={false}
        erreur={null}
        onEnregistrer={onEnregistrer}
        onAnnuler={vi.fn()}
      />
    </QueryClientProvider>,
  );
  return onEnregistrer;
}

/** Le prix du JEH de la première phase de chaque envoi ; `"omis"` quand il n'est pas envoyé. */
function prixEnvoyes(onEnregistrer: ReturnType<typeof rendre>) {
  return onEnregistrer.mock.calls.map(([corps]) => {
    const phase = corps.phases?.[0];
    return phase && "prix_jeh" in phase ? phase.prix_jeh : "omis";
  });
}

function enregistrer() {
  fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));
}

const SIGNALEMENT = "Rattachez-le à la phase qui le produit.";

describe("éditeur de corrections de l'admin", () => {
  it("signale un livrable rattaché à aucune phase, comme la carte (GEN-16)", () => {
    rendre({ livrablePhase: null });
    expect(screen.getByText(SIGNALEMENT)).toBeDefined();
  });

  it("ne dit rien d'un livrable rattaché", () => {
    rendre();
    expect(screen.queryByText(SIGNALEMENT)).toBeNull();
  });

  it("n'envoie pas le prix du JEH inchangé : la phase garde le sien", () => {
    const onEnregistrer = rendre({ prixJeh: { defaut: 450, phases: [] } });
    enregistrer();
    expect(prixEnvoyes(onEnregistrer)).toEqual(["omis"]);
  });

  it("envoie le prix saisi au centime, et `null` pour un champ vidé", () => {
    const onEnregistrer = rendre({ prixJeh: { defaut: 450, phases: [] } });
    const champ = screen.getByLabelText("Prix du JEH");

    fireEvent.change(champ, { target: { value: "480,555" } });
    enregistrer();
    fireEvent.change(champ, { target: { value: "" } });
    enregistrer();

    expect(prixEnvoyes(onEnregistrer)).toEqual([480.56, null]);
  });

  it("édite les limites d'un livrable, une par ligne, et les envoie", () => {
    const onEnregistrer = rendre();
    const champ = screen.getByLabelText("Limites");
    expect((champ as HTMLTextAreaElement).value).toBe("");

    fireEvent.change(champ, { target: { value: "Hébergement\nMaintenance" } });
    enregistrer();

    expect(onEnregistrer.mock.calls[0]?.[0].livrables?.[0]?.limites).toBe(
      "Hébergement\nMaintenance",
    );
  });

  it("n'a ni champ ni prix envoyé quand le prix ne se corrige pas", () => {
    const onEnregistrer = rendre();
    expect(screen.queryByLabelText("Prix du JEH")).toBeNull();
    enregistrer();
    expect(prixEnvoyes(onEnregistrer)).toEqual(["omis"]);
  });
});
