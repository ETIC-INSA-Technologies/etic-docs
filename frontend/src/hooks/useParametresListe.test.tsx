/**
 * État d'une liste porté par l'URL : les changements partent de l'URL courante (deux dans le
 * même geste s'additionnent) et les fonctions sont stables d'un rendu à l'autre.
 */
import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useParametresListe } from "./useParametresListe";
import { MEMBRE_MANAGE, rendrePage, simulerApi } from "../test/rendu";

const CLES_TRI = ["nom", "date"] as const;

type Liste = ReturnType<typeof useParametresListe<"nom" | "date">>;

function Sonde({ rendus }: { rendus: Liste[] }) {
  const liste = useParametresListe(CLES_TRI, { tri: "nom", sens: "asc", vue: ["document"] });
  rendus.push(liste);
  return (
    <>
      <button
        onClick={() => {
          liste.definirFiltre("statut", "signe");
          liste.definirFiltre("type", "CE");
          liste.definirVue("document", "3");
        }}
      >
        Trois changements
      </button>
      <button onClick={() => liste.definirOffset(50)}>Page suivante</button>
    </>
  );
}

describe("useParametresListe", () => {
  it("additionne plusieurs changements faits dans le même geste", async () => {
    simulerApi(MEMBRE_MANAGE);
    const { router } = rendrePage(<Sonde rendus={[]} />, "/liste?recherche=x&offset=25");

    fireEvent.click(await screen.findByRole("button", { name: "Trois changements" }));

    await waitFor(() => {
      const params = new URLSearchParams(router.state.location.search);
      expect(params.get("recherche")).toBe("x");
      expect(params.get("statut")).toBe("signe");
      expect(params.get("type")).toBe("CE");
      expect(params.get("document")).toBe("3");
      // Un filtre ramène en première page ; la vue posée ensuite ne la rétablit pas.
      expect(params.has("offset")).toBe(false);
    });
  });

  it("garde les mêmes fonctions d'un rendu à l'autre, URL changée comprise", async () => {
    simulerApi(MEMBRE_MANAGE);
    const rendus: Liste[] = [];
    const { router } = rendrePage(<Sonde rendus={rendus} />, "/liste");

    fireEvent.click(await screen.findByRole("button", { name: "Page suivante" }));
    await waitFor(() => expect(router.state.location.search).toBe("?offset=50"));

    const premier = rendus[0]!;
    const dernier = rendus.at(-1)!;
    expect(dernier.offset).toBe(50);
    for (const cle of [
      "definirOffset",
      "definirLimit",
      "definirTri",
      "definirVue",
      "definirFiltre",
      "reinitialiserFiltres",
    ] as const) {
      expect(dernier[cle], cle).toBe(premier[cle]);
    }
  });
});
