/**
 * Études — cahier §5.1.1 : création à l'unité, types de contrat, filtre d'exclusion.
 *
 * Deux propriétés dominent : le formulaire n'envoie QUE l'identifiant de la
 * transaction (nom, type et identifiant d'étude sont lus dans HubSpot par le
 * serveur), et le filtre de type se traduit en paramètre répétable.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EtudesPage } from "./EtudesPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

const ETUDES = {
  items: [
    {
      id: 1,
      numero: "4117",
      hubspot_deal_id: "DEAL-CC",
      type_contrat: "CC",
      type_contrat_libelle: "Convention cadre",
      titre: "EDF",
      convention_cadre_id: null,
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
      lien_hubspot: "https://app.hubspot.com/contacts/8632125/record/0-3/DEAL-CC",
      incoherences_ouvertes: 0,
    },
    {
      id: 2,
      numero: "41171",
      hubspot_deal_id: "DEAL-BC",
      type_contrat: "BC",
      type_contrat_libelle: "Bon de commande",
      titre: null,
      convention_cadre_id: 1,
      created_at: "2026-09-01T10:00:00Z",
      updated_at: "2026-09-01T10:00:00Z",
      lien_hubspot: null,
      incoherences_ouvertes: 2,
    },
  ],
  total: 2,
  limit: 25,
  offset: 0,
};

describe("page des études", () => {
  it("n'affiche que l'identifiant, le type, le titre et le lien vers la transaction", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    expect(await screen.findByText("41171")).toBeDefined();
    const entetes = screen
      .getAllByRole("columnheader")
      .map((th) => th.textContent?.replace(/[▲▼]/, "").trim());
    expect(entetes).toEqual(["Identifiant", "Type", "Titre", "Transaction"]);
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.getByText("EDF")).toBeDefined();
    expect(screen.getAllByText("Bon de commande").length).toBeGreaterThan(1);

    const lien = screen.getByRole("link", { name: "HubSpot" });
    expect(lien.getAttribute("href")).toBe(ETUDES.items[0].lien_hubspot);
    expect(lien.getAttribute("target")).toBe("_blank");
    expect(lien.closest("tr")?.textContent).toContain("4117");
  });

  it("signale discrètement les études aux incohérences non résolues", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    const signaux = screen.getAllByRole("img", { name: /incohérences? non résolues?/ });
    expect(signaux).toHaveLength(1);
    expect(signaux[0].getAttribute("aria-label")).toBe("2 incohérences non résolues");
    expect(signaux[0].closest("tr")?.textContent).toContain("41171");
  });

  it("traduit le menu de type en paramètre `type_contrat`", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    fireEvent.change(screen.getByLabelText("Type de contrat"), { target: { value: "BC" } });

    await waitFor(() =>
      expect(simulation.appels.some((appel) => appel.url.includes("type_contrat=BC"))).toBe(true),
    );
  });

  it("n'envoie que l'identifiant de la transaction à la création (§5.1.1)", async () => {
    const corps: unknown[] = [];
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/etudes",
        (_url, init) => {
          if (init?.method === "POST") {
            corps.push(JSON.parse(String(init.body)));
            return reponseJson(ETUDES.items[0], 201);
          }
          return reponseJson(ETUDES);
        },
      ],
    ]);
    rendrePage(<EtudesPage />, "/etudes");

    fireEvent.click(await screen.findByRole("button", { name: "Créer une étude" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Identifiant de la transaction HubSpot"), {
      target: { value: "123456" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer l'étude" }));

    await waitFor(() => expect(corps).toEqual([{ hubspot_deal_id: "123456" }]));
  });

  it("garde le focus dans le champ de la création pendant la frappe", async () => {
    // Régression : la boîte de dialogue se redonnait le focus à chaque rendu de son
    // contenu, et le champ le perdait dès le premier caractère tapé.
    simulerApi(MEMBRE_MANAGE, [["/api/v1/etudes", () => reponseJson(ETUDES)]]);
    rendrePage(<EtudesPage />, "/etudes");

    fireEvent.click(await screen.findByRole("button", { name: "Créer une étude" }));
    const champ = within(screen.getByRole("dialog")).getByLabelText(
      "Identifiant de la transaction HubSpot",
    );
    champ.focus();
    fireEvent.change(champ, { target: { value: "1" } });
    fireEvent.change(champ, { target: { value: "12" } });

    expect(document.activeElement).toBe(champ);
    expect((champ as HTMLInputElement).value).toBe("12");
  });

  it("dit quoi corriger dans HubSpot quand la création est refusée", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/etudes",
        (_url, init) =>
          init?.method === "POST"
            ? reponseErreur("study_identifier_taken", 409)
            : reponseJson(ETUDES),
      ],
    ]);
    rendrePage(<EtudesPage />, "/etudes");

    fireEvent.click(await screen.findByRole("button", { name: "Créer une étude" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Identifiant de la transaction HubSpot"), {
      target: { value: "123456" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer l'étude" }));

    expect(await modale.findByText("Identifiant d'étude déjà attribué")).toBeDefined();
  });
});

const INTERVENANTS = {
  items: [
    { hubspot_contact_id: "102", nom: "Adam Durand", nb_etudes: 2 },
    { hubspot_contact_id: "101", nom: "Zoé Martin", nb_etudes: 1 },
  ],
  sources_indisponibles: [],
};

/** Appels de la LISTE des études (pas ceux des options du filtre). */
function appelsListe(simulation: { appels: { url: string }[] }) {
  return simulation.appels
    .map((appel) => appel.url)
    .filter((url) => url.includes("/api/v1/etudes") && !url.includes("/intervenants"));
}

describe("filtres de dates et d'intervenant de la liste des études", () => {
  it("relit les filtres de l'URL et les envoie tels que le contrat les nomme", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/intervenants", () => reponseJson(INTERVENANTS)],
      ["/api/v1/etudes", () => reponseJson(ETUDES)],
    ]);
    rendrePage(
      <EtudesPage />,
      "/etudes?signature_du=2026-01-01&signature_au=2026-06-30" +
        "&fin_etude_au=2026-12-31&intervenant=101",
    );

    await screen.findByText("41171");
    const url = new URL(appelsListe(simulation).at(-1) ?? "", "http://test");
    expect(url.searchParams.get("signature_du")).toBe("2026-01-01");
    expect(url.searchParams.get("signature_au")).toBe("2026-06-30");
    expect(url.searchParams.get("fin_etude_au")).toBe("2026-12-31");
    expect(url.searchParams.get("fin_etude_du")).toBeNull();
    expect(url.searchParams.get("intervenant")).toBe("101");

    expect((screen.getByLabelText("Signée du") as HTMLInputElement).value).toBe("2026-01-01");
    expect((screen.getByLabelText("Fin d'étude au") as HTMLInputElement).value).toBe("2026-12-31");
    // L'intervenant est montré par son nom, une fois la liste chargée.
    await waitFor(() => {
      const menu = screen.getByLabelText("Intervenant") as HTMLSelectElement;
      expect(menu.value).toBe("101");
      expect(menu.selectedOptions[0]?.textContent).toContain("Zoé Martin");
    });
    expect(screen.getByRole("button", { name: "Réinitialiser" })).toBeDefined();
  });

  it("choisit un intervenant par son nom et envoie son identifiant de contact", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/intervenants", () => reponseJson(INTERVENANTS)],
      ["/api/v1/etudes", () => reponseJson(ETUDES)],
    ]);
    const { router } = rendrePage(<EtudesPage />, "/etudes?offset=25");

    await screen.findByRole("option", { name: /Adam Durand/ });
    fireEvent.change(screen.getByLabelText("Intervenant"), { target: { value: "102" } });

    await waitFor(() =>
      expect(
        appelsListe(simulation).some(
          (url) => url.includes("intervenant=102") && !url.includes("offset=25"),
        ),
      ).toBe(true),
    );
    // Persisté dans l'URL, comme les autres filtres.
    expect(router.state.location.search).toContain("intervenant=102");
  });

  it("pose une période de fin d'étude depuis les champs de date", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/intervenants", () => reponseJson(INTERVENANTS)],
      ["/api/v1/etudes", () => reponseJson(ETUDES)],
    ]);
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    fireEvent.change(screen.getByLabelText("Fin d'étude du"), { target: { value: "2026-09-01" } });

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("fin_etude_du=2026-09-01"))).toBe(
        true,
      ),
    );
    expect(router.state.location.search).toContain("fin_etude_du=2026-09-01");
  });

  it("n'envoie pas une date mal formée retouchée dans l'URL", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/intervenants", () => reponseJson(INTERVENANTS)],
      ["/api/v1/etudes", () => reponseJson(ETUDES)],
    ]);
    rendrePage(<EtudesPage />, "/etudes?signature_du=01/09/2026");

    await screen.findByText("41171");
    expect(appelsListe(simulation).some((url) => url.includes("signature_du"))).toBe(false);
    expect(screen.queryByRole("button", { name: "Réinitialiser" })).toBeNull();
  });

  it("liste les intervenants sans nom quand HubSpot n'a pas répondu", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/etudes/intervenants",
        () =>
          reponseJson({
            items: [{ hubspot_contact_id: "101", nom: null, nb_etudes: 1 }],
            sources_indisponibles: ["hubspot"],
          }),
      ],
      ["/api/v1/etudes", () => reponseJson(ETUDES)],
    ]);
    rendrePage(<EtudesPage />, "/etudes");

    expect(await screen.findByRole("option", { name: /Contact HubSpot 101/ })).toBeDefined();
    expect(screen.getByLabelText("Intervenant").getAttribute("title")).toMatch(/sans leur nom/);
  });

  it("montre l'intervenant filtré même absent de la liste des options", async () => {
    simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/intervenants", () => reponseJson({ items: [], sources_indisponibles: [] })],
      ["/api/v1/etudes", () => reponseJson(ETUDES)],
    ]);
    rendrePage(<EtudesPage />, "/etudes?intervenant=999");

    await screen.findByText("41171");
    await waitFor(() =>
      expect((screen.getByLabelText("Intervenant") as HTMLSelectElement).value).toBe("999"),
    );
  });

  it("revient à la dernière page quand l'offset dépasse le total", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      ["/api/v1/etudes/intervenants", () => reponseJson(INTERVENANTS)],
      [
        "/api/v1/etudes",
        (url) => {
          const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
          return reponseJson({
            items: offset >= 30 ? [] : ETUDES.items,
            total: 30,
            limit: 25,
            offset,
          });
        },
      ],
    ]);
    rendrePage(<EtudesPage />, "/etudes?offset=100");

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("offset=25"))).toBe(true),
    );
    expect(await screen.findByText("41171")).toBeDefined();
  });
});
