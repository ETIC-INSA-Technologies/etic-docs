/**
 * État d'une liste porté par l'URL : ce qu'ETIC Docs ajoute à `creerEtatListeRouteur`
 * (tailles de page du contrat, requête aux noms de l'API, tiroir déclaré) ; le reste est
 * éprouvé par @etic-insa/ui.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useParametresListe } from "./useParametresListe";
import { MEMBRE_MANAGE, rendrePage, simulerApi } from "../test/rendu";

const CLES_TRI = ["nom", "date"] as const;

type Liste = ReturnType<typeof useParametresListe<"nom" | "date", "document">>;

function Sonde({ rendus }: { rendus: Liste[] }) {
  const liste = useParametresListe(CLES_TRI, { tri: "nom", sens: "asc", tiroir: "document" });
  rendus.push(liste);
  return (
    <>
      <button onClick={() => liste.tiroir.onIdChange("3")}>Ouvrir</button>
      <button
        onClick={() => {
          liste.definirFiltre("statut", "signe");
          liste.definirFiltre("type", "CE");
          liste.tiroir.onIdChange("3");
        }}
      >
        Trois changements
      </button>
      <button onClick={liste.reinitialiserFiltres}>Réinitialiser</button>
    </>
  );
}

describe("useParametresListe", () => {
  it("additionne plusieurs changements faits dans le même geste", async () => {
    simulerApi(MEMBRE_MANAGE);
    const { router } = rendrePage(<Sonde rendus={[]} />, "/liste?recherche=x&offset=25");

    fireEvent.click(await screen.findByRole("button", { name: "Trois changements" }));

    await waitFor(() =>
      // Un filtre ramène en première page ; le tiroir ouvert ensuite ne la rétablit pas.
      expect(router.state.location.search).toBe("?recherche=x&statut=signe&type=CE&document=3"),
    );
  });

  it("ouvre le tiroir sans quitter la page", async () => {
    simulerApi(MEMBRE_MANAGE);
    const { router } = rendrePage(<Sonde rendus={[]} />, "/liste?offset=25");

    fireEvent.click(await screen.findByRole("button", { name: "Ouvrir" }));

    await waitFor(() => expect(router.state.location.search).toBe("?offset=25&document=3"));
  });

  it("garde le tiroir déclaré et la disposition quand les filtres sont retirés", async () => {
    simulerApi(MEMBRE_MANAGE);
    const { router } = rendrePage(
      <Sonde rendus={[]} />,
      "/liste?statut=signe&recherche=x&tri=date&sens=desc&limit=50&document=3",
    );

    fireEvent.click(await screen.findByRole("button", { name: "Réinitialiser" }));

    await waitFor(() =>
      expect(router.state.location.search).toBe("?tri=date&sens=desc&limit=50&document=3"),
    );
  });

  it("lit les tailles de page du contrat, et un décalage entier seulement", async () => {
    simulerApi(MEMBRE_MANAGE);
    const rendus: Liste[] = [];
    rendrePage(<Sonde rendus={rendus} />, "/liste?limit=200&offset=Infinity&tri=date&sens=desc");

    await screen.findByRole("button", { name: "Ouvrir" });
    // Un lien partagé à 200 lignes les garde ; un décalage illisible n'est pas envoyé.
    expect(rendus.at(-1)!.requete).toEqual({ tri: "date", sens: "desc", limit: 200, offset: 0 });
  });
});
