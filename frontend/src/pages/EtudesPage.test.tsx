/**
 * Études — cahier §5.1, §5.1.1 : liste d'accueil, création à l'unité, filtres portés par l'URL.
 *
 * Deux propriétés dominent : la création n'envoie QUE l'identifiant de la transaction (nom,
 * type et numéro d'étude sont lus dans HubSpot par le serveur), et chaque filtre part sous le
 * nom que le contrat lui donne.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { EtudesPage } from "./EtudesPage";
import { chercher, choisir } from "../test/controles";
import { setMobileViewport } from "@etic-insa/ui/test";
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
      lien_hubspot: "https://app.hubspot.com/contacts/1000001/record/0-3/DEAL-CC",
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

const INTERVENANTS = {
  items: [
    { hubspot_contact_id: "102", nom: "Adam Durand", nb_etudes: 2 },
    { hubspot_contact_id: "101", nom: "Zoé Martin", nb_etudes: 1 },
  ],
  sources_indisponibles: [],
};

/** Ouvre le popover « Plus de filtres » (intervenant et périodes). */
async function ouvrirFiltres() {
  fireEvent.click(screen.getByRole("button", { name: /^Plus de filtres/ }));
  await screen.findByRole("combobox", { name: "Intervenant" });
}

/** Appels de la LISTE des études (pas ceux des options du filtre). */
function appelsListe(simulation: { appels: { url: string }[] }) {
  return simulation.appels
    .map((appel) => appel.url)
    .filter((url) => url.includes("/api/v1/etudes") && !url.includes("/intervenants"));
}

function simuler(etudes: (url: string) => Response = () => reponseJson(ETUDES), intervenants = INTERVENANTS) {
  return simulerApi(MEMBRE_MANAGE, [
    ["/api/v1/etudes/intervenants", () => reponseJson(intervenants)],
    ["/api/v1/etudes", etudes],
  ]);
}

describe("page des études", () => {
  it("montre d'emblée le numéro, le titre, le type et les incohérences ouvertes", async () => {
    simuler();
    rendrePage(<EtudesPage />, "/etudes");

    expect(await screen.findByText("41171")).toBeDefined();
    const entetes = screen.getAllByRole("columnheader").map((th) => th.textContent?.trim());
    expect(entetes).toEqual(["Numéro", "Titre", "Type", "Incohérences", "Actions"]);
    expect(screen.getByText("EDF")).toBeDefined();
    // Le numéro est le lien de la ligne vers la fiche (R3, R11).
    expect(screen.getByRole("link", { name: "4117" }).getAttribute("href")).toBe("/etudes/1");
  });

  it("sur téléphone, ne garde que le numéro et le titre ; le type reste un filtre", async () => {
    setMobileViewport(true);
    simuler();
    rendrePage(<EtudesPage />, "/etudes");

    expect(await screen.findByText("41171")).toBeDefined();
    const entetes = screen.getAllByRole("columnheader").map((th) => th.textContent?.trim());
    expect(entetes).toEqual(["Numéro", "Titre", "Actions"]);
    expect(screen.queryByRole("button", { name: /Colonnes/ })).toBeNull();
    // Le filtre de type passe dans « Filtres », avec les autres.
    fireEvent.click(screen.getByRole("button", { name: /^Filtres/ }));
    expect(await screen.findByRole("combobox", { name: "Type de contrat" })).toBeDefined();
  });

  it("signale les études aux incohérences ouvertes, rien pour une étude cohérente", async () => {
    simuler();
    rendrePage(<EtudesPage />, "/etudes");

    const ligne = (await screen.findByRole("link", { name: "41171" })).closest("tr")!;
    expect(within(ligne).getByText("2 ouvertes")).toBeDefined();
    const coherente = screen.getByRole("link", { name: "4117" }).closest("tr")!;
    expect(within(coherente).queryByText(/ouverte/)).toBeNull();
  });

  it("ouvre la transaction HubSpot depuis le menu « … », seulement quand elle a un lien", async () => {
    simuler();
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    // Sans lien, pas de menu : il n'aurait rien à proposer.
    expect(screen.queryByRole("button", { name: "Actions pour l'étude 41171" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Actions pour l'étude 4117" }));
    const lien = await screen.findByRole("menuitem", { name: /Ouvrir dans HubSpot/ });
    expect(lien.getAttribute("href")).toBe(ETUDES.items[0].lien_hubspot);
    expect(lien.getAttribute("target")).toBe("_blank");
  });

  it("ouvre l'étude d'un clic sur la ligne", async () => {
    simuler();
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    fireEvent.click((await screen.findByText("EDF")).closest("tr")!);
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/1"));
  });

  it("traduit le menu de type en paramètre `type_contrat`", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    await choisir(screen.getByRole("combobox", { name: "Type de contrat" }), "Bon de commande");

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("type_contrat=BC"))).toBe(true),
    );
    expect(router.state.location.search).toBe("?type_contrat=BC");
  });

  it("trie par en-tête et porte le tri dans l'URL", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    fireEvent.click(screen.getByRole("button", { name: /^Type/ }));

    await waitFor(() => expect(router.state.location.search).toBe("?tri=type_contrat&sens=asc"));
    expect(appelsListe(simulation).at(-1)).toContain("tri=type_contrat");
  });

  it("recherche après une pause de frappe, en une seule requête", async () => {
    const simulation = simuler();
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    const champ = screen.getByRole("searchbox", { name: "Rechercher une étude" });
    fireEvent.change(champ, { target: { value: "4" } });
    fireEvent.change(champ, { target: { value: "41" } });
    fireEvent.change(champ, { target: { value: "411" } });

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("recherche=411"))).toBe(true),
    );
    expect(appelsListe(simulation).filter((url) => url.includes("recherche=")).length).toBe(1);
  });

  it("garde l'offset quand on change de page", async () => {
    const simulation = simuler((url) => {
      const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
      return reponseJson({ ...ETUDES, total: 60, offset });
    });
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    fireEvent.click(screen.getByRole("button", { name: "Page suivante" }));

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("offset=25"))).toBe(true),
    );
  });

  it("distingue le vide filtré du vide réel", async () => {
    simuler(() => reponseJson({ items: [], total: 0, limit: 25, offset: 0 }));
    const { router } = rendrePage(<EtudesPage />, "/etudes?type_contrat=CE");

    expect(await screen.findByText("Aucune étude pour ces filtres")).toBeDefined();
    fireEvent.click(screen.getByRole("button", { name: "Réinitialiser les filtres" }));

    expect(await screen.findByText("Aucune étude enregistrée")).toBeDefined();
    expect(router.state.location.search).toBe("");
  });

  it("dit l'échec de la liste sans code machine ni détail technique", async () => {
    simulerApi(MEMBRE_MANAGE, [
      [
        "/api/v1/etudes",
        () =>
          reponseJson(
            {
              error: {
                code: "external_service_unavailable",
                message: "HubSpot ne répond pas.",
                details: { service: "hubspot", statut_amont: 503 },
              },
            },
            503,
          ),
      ],
    ]);
    rendrePage(<EtudesPage />, "/etudes");

    expect(await screen.findByRole("button", { name: "Réessayer" })).toBeDefined();
    expect(screen.queryByText(/external_service_unavailable/)).toBeNull();
    expect(screen.queryByText(/statut_amont/)).toBeNull();
    expect(screen.queryByText("Détails")).toBeNull();
    expect(screen.queryByRole("button", { name: /Détails/ })).toBeNull();
  });
});

describe("création d'une étude", () => {
  async function ouvrirCreation() {
    fireEvent.click(await screen.findByRole("button", { name: "Créer une étude" }));
    return within(await screen.findByRole("dialog"));
  }

  it("n'envoie que l'identifiant de la transaction, puis ouvre l'étude (§5.1.1)", async () => {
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
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    const modale = await ouvrirCreation();
    fireEvent.change(modale.getByLabelText(/Identifiant de la transaction HubSpot/), {
      target: { value: " 123456 " },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer l'étude" }));

    await waitFor(() => expect(corps).toEqual([{ hubspot_deal_id: "123456" }]));
    await waitFor(() => expect(router.state.location.pathname).toBe("/etudes/1"));
  });

  it("garde le focus dans le champ de la création pendant la frappe", async () => {
    // Régression : la boîte de dialogue se redonnait le focus à chaque rendu de son
    // contenu, et le champ le perdait dès le premier caractère tapé.
    simuler();
    rendrePage(<EtudesPage />, "/etudes");

    const champ = (await ouvrirCreation()).getByLabelText(/Identifiant de la transaction HubSpot/);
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

    const modale = await ouvrirCreation();
    fireEvent.change(modale.getByLabelText(/Identifiant de la transaction HubSpot/), {
      target: { value: "123456" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Créer l'étude" }));

    expect(await modale.findByText("Identifiant d'étude déjà attribué")).toBeDefined();
    // Le code technique du refus n'est pas montré.
    expect(modale.queryByText(/study_identifier_taken/)).toBeNull();
  });

  it("ne perd pas une saisie fermée par mégarde (R9)", async () => {
    simuler();
    rendrePage(<EtudesPage />, "/etudes");

    const modale = await ouvrirCreation();
    fireEvent.change(modale.getByLabelText(/Identifiant de la transaction HubSpot/), {
      target: { value: "123456" },
    });
    fireEvent.click(modale.getByRole("button", { name: "Annuler" }));

    expect(await modale.findByText("Abandonner la saisie ?")).toBeDefined();
    expect(screen.getByRole("dialog")).toBeDefined();
  });
});

describe("filtres repliés : intervenant et périodes", () => {
  it("relit les filtres de l'URL, les envoie tels que le contrat les nomme et les compte", async () => {
    const simulation = simuler();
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

    // Trois filtres repliés posés : l'intervenant et deux périodes.
    expect(screen.getByRole("button", { name: "Plus de filtres (3)" })).toBeDefined();
    await ouvrirFiltres();
    expect((screen.getByLabelText("Signée du") as HTMLInputElement).value).toBe("01/01/2026");
    expect((screen.getByLabelText("Fin d'étude au") as HTMLInputElement).value).toBe(
      "31/12/2026",
    );
    // L'intervenant est montré par son nom, une fois la liste chargée.
    await waitFor(() =>
      expect(
        (screen.getByRole("combobox", { name: "Intervenant" }) as HTMLInputElement).value,
      ).toBe("Zoé Martin"),
    );
    expect(screen.getByRole("button", { name: "Réinitialiser" })).toBeDefined();
  });

  it("choisit un intervenant par son nom et envoie son identifiant de contact", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<EtudesPage />, "/etudes?offset=25");

    await screen.findByText("41171");
    await ouvrirFiltres();
    await chercher(screen.getByRole("combobox", { name: "Intervenant" }), "adam", /Adam Durand/);

    await waitFor(() =>
      expect(
        appelsListe(simulation).some(
          (url) => url.includes("intervenant=102") && !url.includes("offset=25"),
        ),
      ).toBe(true),
    );
    expect(router.state.location.search).toContain("intervenant=102");
  });

  it("pose une période de fin d'étude depuis les champs de date", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    await ouvrirFiltres();
    const champ = screen.getByLabelText("Fin d'étude du");
    fireEvent.change(champ, { target: { value: "01/09/2026" } });
    fireEvent.keyDown(champ, { key: "Enter" });

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("fin_etude_du=2026-09-01"))).toBe(
        true,
      ),
    );
    expect(router.state.location.search).toContain("fin_etude_du=2026-09-01");
  });

  it("refuse une période inversée sans l'envoyer", async () => {
    const simulation = simuler();
    const { router } = rendrePage(<EtudesPage />, "/etudes?signature_du=2026-06-01");

    await screen.findByText("41171");
    await ouvrirFiltres();
    const champ = screen.getByLabelText("Signée au");
    fireEvent.change(champ, { target: { value: "01/01/2026" } });
    fireEvent.keyDown(champ, { key: "Enter" });

    await waitFor(() => expect(champ.getAttribute("aria-invalid")).toBe("true"));
    expect(router.state.location.search).not.toContain("signature_au");
    expect(appelsListe(simulation).some((url) => url.includes("signature_au"))).toBe(false);
  });

  it("dit qu'une période inversée venue de l'adresse ne peut rien trouver", async () => {
    simuler(() => reponseJson({ items: [], total: 0, limit: 25, offset: 0 }));
    rendrePage(<EtudesPage />, "/etudes?signature_du=2026-06-01&signature_au=2026-01-01");

    expect(await screen.findByText(/finit avant de commencer/)).toBeDefined();
  });

  it("n'envoie pas une date mal formée retouchée dans l'URL", async () => {
    const simulation = simuler();
    rendrePage(<EtudesPage />, "/etudes?signature_du=01/09/2026");

    await screen.findByText("41171");
    expect(appelsListe(simulation).some((url) => url.includes("signature_du"))).toBe(false);
    expect(screen.queryByRole("button", { name: "Réinitialiser" })).toBeNull();
    expect(screen.getByRole("button", { name: "Plus de filtres" })).toBeDefined();
  });

  it("liste les intervenants sans nom quand HubSpot n'a pas répondu", async () => {
    simuler(undefined, {
      items: [{ hubspot_contact_id: "101", nom: null, nb_etudes: 1 }],
      sources_indisponibles: ["hubspot"],
    } as unknown as typeof INTERVENANTS);
    rendrePage(<EtudesPage />, "/etudes");

    await screen.findByText("41171");
    await ouvrirFiltres();
    const champ = screen.getByRole("combobox", { name: "Intervenant" });
    await waitFor(() => expect(champ.getAttribute("title")).toMatch(/sans leur nom/));
    await chercher(champ, "101", /Contact HubSpot 101/);
  });

  it("montre l'intervenant filtré même absent de la liste des options", async () => {
    simuler(undefined, { items: [], sources_indisponibles: [] });
    rendrePage(<EtudesPage />, "/etudes?intervenant=999");

    await screen.findByText("41171");
    await ouvrirFiltres();
    expect((screen.getByRole("combobox", { name: "Intervenant" }) as HTMLInputElement).value).toBe(
      "Contact HubSpot 999",
    );
  });

  it("revient à la dernière page quand l'offset dépasse le total", async () => {
    const simulation = simuler((url) => {
      const offset = Number(new URL(url, "http://test").searchParams.get("offset") ?? 0);
      return reponseJson({ items: offset >= 30 ? [] : ETUDES.items, total: 30, limit: 25, offset });
    });
    rendrePage(<EtudesPage />, "/etudes?offset=100");

    await waitFor(() =>
      expect(appelsListe(simulation).some((url) => url.includes("offset=25"))).toBe(true),
    );
    expect(await screen.findByText("41171")).toBeDefined();
  });
});
