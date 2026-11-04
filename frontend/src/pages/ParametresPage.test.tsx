/**
 * Paramètres applicatifs — ADM-04.
 *
 * Critère d'acceptation : « modifier au moins un paramètre persisté ». Le
 * backend était réel et testé ; l'écran, lui, ne l'était pas — et c'est lui que
 * le critère désigne.
 */
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ParametresPage } from "./ParametresPage";
import {
  MEMBRE_MANAGE,
  rendrePage,
  reponseErreur,
  reponseJson,
  simulerApi,
} from "../test/rendu";

const PARAMETRE = {
  cle: "seuil.fraicheur_heures",
  valeur: 24,
  updated_at: "2026-09-01T10:00:00Z",
};

/** Avant la route des paramètres, dont l'URL est un préfixe : sans clé, pas de catalogue. */
const SANS_CATALOGUE: [string, () => Response] = [
  "/api/v1/parametres/ia/modeles",
  () => reponseErreur("not_found", 404),
];

describe("écran des paramètres", () => {
  it("enregistre une valeur modifiée (ADM-04)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      ["/api/v1/parametres", (_url, init) => reponseJson(init?.method === "PUT" ? PARAMETRE : [PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: "48" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "PUT" && appel.url.includes(PARAMETRE.cle),
        ),
      ).toBe(true),
    );
  });

  it("refuse localement une valeur qui n'est pas du JSON", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: "pas du json" } });

    expect(await screen.findByText(/JSON invalide/)).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("n'affirme pas que les valeurs par défaut viennent du fichier .env", async () => {
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, ["/api/v1/parametres", () => reponseJson([])]]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Aucun autre paramètre enregistré")).toBeDefined();
    expect(screen.getByText(/sa valeur par défaut s'applique/)).toBeDefined();
    expect(screen.queryByText(/\.env/)).toBeNull();
    // La création reste accessible quand la table est vide : c'est là qu'elle sert.
    expect(screen.getByRole("button", { name: "Nouveau paramètre" })).toBeDefined();
  });

  it("crée une clé depuis l'écran, par la route de création stricte (ADM-04)", async () => {
    const corps: unknown[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method !== "POST") return reponseJson([PARAMETRE]);
          corps.push(JSON.parse(String(init.body)));
          return reponseJson({ ...PARAMETRE, cle: "seuil.relance_jours", valeur: 0.12 }, 201);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    const creer = modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement;
    expect(creer.disabled).toBe(true);

    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: " seuil.relance_jours " } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.12" } });
    expect(creer.disabled).toBe(false);
    fireEvent.click(creer);

    await waitFor(() =>
      expect(
        simulation.appels.some(
          (appel) => appel.methode === "POST" && appel.url.endsWith("/api/v1/parametres"),
        ),
      ).toBe(true),
    );
    // `POST` refuse une clé existante (409) là où `PUT` l'écraserait : la
    // création ne passe jamais par `PUT`.
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
    expect(corps).toEqual([{ cle: "seuil.relance_jours", valeur: 0.12 }]);
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("affiche le refus du serveur quand la clé a été créée entre-temps (409)", async () => {
    let listes = 0;
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method === "POST") {
            return reponseJson(
              {
                error: {
                  code: "conflict",
                  message: "Un paramètre porte déjà cette clé.",
                  details: { cle: "seuil.relance_jours" },
                },
              },
              409,
            );
          }
          listes += 1;
          return reponseJson([PARAMETRE]);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "seuil.relance_jours" } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.12" } });
    const listesAvant = listes;
    fireEvent.click(modale.getByRole("button", { name: "Créer" }));

    expect(await modale.findByText("Un paramètre porte déjà cette clé.")).toBeDefined();
    expect(modale.getByText("Saisie refusée")).toBeDefined();
    // Un conflit n'est pas une panne : ni « Réessayer », ni fermeture de la modale.
    expect(modale.queryByRole("button", { name: "Réessayer" })).toBeNull();
    expect(screen.getByRole("dialog")).toBeDefined();
    // La liste est relue : la clé créée ailleurs y apparaît.
    await waitFor(() => expect(listes).toBeGreaterThan(listesAvant));
  });

  it("refuse localement une clé que le serveur rejetterait", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: "Taux-Frais" } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "1" } });

    expect(modale.getByText(/Clé invalide/)).toBeDefined();
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("signale localement une clé déjà listée, sans attendre le refus du serveur", async () => {
    // Confort : le serveur refuserait de toute façon (409), mais la liste
    // affichée suffit à le dire avant l'envoi.
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, ["/api/v1/parametres", () => reponseJson([PARAMETRE])]]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), { target: { value: PARAMETRE.cle } });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "48" } });

    expect(modale.getByText(/Cette clé existe déjà/)).toBeDefined();
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(true);
  });

  it("ne garde pas « Enregistrer » actif sur une valeur équivalente autrement formatée", async () => {
    const objet = { ...PARAMETRE, cle: "exemple.objet", valeur: { a: 2, b: 1 } };
    simulerApi(MEMBRE_MANAGE, [SANS_CATALOGUE, ["/api/v1/parametres", () => reponseJson([PARAMETRE, objet])]]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    const [boutonScalaire, boutonObjet] = screen.getAllByRole("button", {
      name: "Enregistrer",
    }) as HTMLButtonElement[];

    fireEvent.change(champ, { target: { value: "  24 " } });
    expect(boutonScalaire.disabled).toBe(true);
    fireEvent.change(champ, { target: { value: "48" } });
    expect(boutonScalaire.disabled).toBe(false);

    // Espaces ET ordre des clés : PostgreSQL ne conserve ni l'un ni l'autre.
    fireEvent.change(screen.getByLabelText("Valeur de exemple.objet"), {
      target: { value: '{ "b" : 1, "a" : 2 }' },
    });
    expect(boutonObjet.disabled).toBe(true);
  });

  it("désactive « Enregistrer » une fois la valeur enregistrée, même saisie avec des espaces", async () => {
    let stockee: unknown = PARAMETRE.valeur;
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      [
        "/api/v1/parametres",
        (_url, init) => {
          if (init?.method === "PUT") {
            stockee = (JSON.parse(String(init.body)) as { valeur: unknown }).valeur;
            return reponseJson({ ...PARAMETRE, valeur: stockee });
          }
          return reponseJson([{ ...PARAMETRE, valeur: stockee }]);
        },
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    const bouton = screen.getByRole("button", { name: "Enregistrer" }) as HTMLButtonElement;
    fireEvent.change(champ, { target: { value: " 48 " } });
    fireEvent.click(bouton);

    await waitFor(() => expect(stockee).toBe(48));
    // Attendre la fin de l'enregistrement : un bouton « occupé » est désactivé
    // pour une autre raison.
    await waitFor(() => expect(bouton.getAttribute("aria-busy")).toBeNull());
    expect(bouton.disabled).toBe(true);
  });

  it("présente un refus de validation du serveur comme une saisie à corriger", async () => {
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseJson(
                {
                  error: {
                    code: "validation_error",
                    message: "Valeur non admise pour ce paramètre.",
                    details: { cle: PARAMETRE.cle, valeurs_admises: ["admin", "hubspot"] },
                  },
                },
                422,
              )
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: '"sgne"' } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Saisie refusée")).toBeDefined();
    expect(screen.getByText("Valeur non admise pour ce paramètre.")).toBeDefined();
    expect(screen.getByText(/Valeurs admises/).textContent).toBe(
      'Valeurs admises : "admin", "hubspot"',
    );
    // Un refus de saisie n'est pas une panne : pas de « Réessayer ».
    expect(screen.queryByRole("button", { name: "Réessayer" })).toBeNull();
  });

  it("liste les motifs d'un refus de schéma (details.errors)", async () => {
    simulerApi(MEMBRE_MANAGE, [
      SANS_CATALOGUE,
      [
        "/api/v1/parametres",
        (_url, init) =>
          init?.method === "PUT"
            ? reponseErreur("validation_error", 422, {
                errors: [{ loc: ["body", "valeur"], type: "value_error", msg: "Valeur non admise." }],
              })
            : reponseJson([PARAMETRE]),
      ],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: '"sgne"' } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer" }));

    expect(await screen.findByText("Valeur non admise.")).toBeDefined();
    expect(screen.getByText("Saisie refusée")).toBeDefined();
    // Les emplacements internes du contrat ne sont pas montrés.
    expect(screen.queryByText(/body/)).toBeNull();
  });
});

/* -- Réglages du Lot 2 : frais par défaut, clé API et modèle (ADM-04, §8.4) -- */

const FRAIS_GESTION = {
  cle: "pourcentage.frais_gestion_defaut",
  valeur: 15,
  updated_at: "2026-09-20T09:00:00Z",
};

/** Ce que l'API renvoie d'un secret : jamais le clair, seulement l'aperçu (NFR-02). */
const APERCU = "sk-ant-api03-1FL...ZwAA";

const CLE_API = {
  cle: "ia.cle_api",
  valeur: { secret: true, apercu: APERCU },
  updated_at: "2026-09-20T09:00:00Z",
};

const MODELE = {
  cle: "ia.modele",
  valeur: "claude-opus-5",
  updated_at: "2026-09-20T09:00:00Z",
};

interface Ecriture {
  cle: string;
  valeur: unknown;
}

/**
 * Serveur simulé : la liste part de `lignes`, et chaque `PUT` y écrit — comme le
 * vrai, qui masque la valeur d'un secret dans sa réponse. `catalogue` : les
 * modèles que le fournisseur proposerait, servis comme le vrai serveur tant
 * qu'une clé est enregistrée ; absent, la liste est indisponible.
 */
function simulerReglages(
  lignes: { cle: string; valeur: unknown; updated_at: string }[],
  catalogue?: { id: string; nom: string }[],
) {
  const ecritures: Ecriture[] = [];
  const simulation = simulerApi(MEMBRE_MANAGE, [
    catalogue === undefined
      ? SANS_CATALOGUE
      : [
          "/api/v1/parametres/ia/modeles",
          () =>
            lignes.some((ligne) => ligne.cle === CLE_API.cle)
              ? reponseJson(catalogue)
              : reponseErreur("not_found", 404),
        ],
    [
      "/api/v1/parametres",
      (url, init) => {
        if (init?.method !== "PUT") return reponseJson(lignes);
        const cle = decodeURIComponent(url.split("/parametres/")[1] ?? "");
        const valeur = (JSON.parse(String(init.body)) as { valeur: unknown }).valeur;
        ecritures.push({ cle, valeur });
        const servie = cle === CLE_API.cle ? { secret: true, apercu: APERCU } : valeur;
        const ligne = { cle, valeur: servie, updated_at: "2026-09-23T09:00:00Z" };
        const index = lignes.findIndex((existante) => existante.cle === cle);
        if (index === -1) lignes.push(ligne);
        else lignes[index] = ligne;
        return reponseJson(ligne);
      },
    ],
  ]);
  return { simulation, ecritures };
}

describe("frais par défaut en pourcentage (ADM-04, §5.4.4)", () => {
  it("enregistre le pourcentage saisi, tel quel", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText("Frais de gestion");
    fireEvent.change(champ, { target: { value: "12,5" } });
    fireEvent.click(
      screen.getByRole("button", { name: /Enregistrer le pourcentage « Frais de gestion »/ }),
    );

    // 12,5 saisi, 12.5 enregistré : le serveur en déduit le montant de chaque étude.
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "pourcentage.frais_gestion_defaut", valeur: 12.5 });
  });

  it.each(["-5", "100"])("refuse « %s » avant tout envoi, en langage métier", async (texte) => {
    const { simulation } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText("Éco-participation");
    fireEvent.change(champ, { target: { value: texte } });

    expect(screen.getByText(/de 0 à moins de 100/)).toBeDefined();
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    expect(
      (
        screen.getByRole("button", {
          name: /Enregistrer le pourcentage « Éco-participation »/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("règle l'acompte et les deux durées de recette, chacun avec son champ propre", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const acompte = (await screen.findByLabelText("Acompte")) as HTMLInputElement;
    const intermediaire = screen.getByLabelText(
      "Recette d'un livrable intermédiaire",
    ) as HTMLInputElement;
    const finale = screen.getByLabelText("Recette du livrable final") as HTMLInputElement;
    expect([acompte.placeholder, intermediaire.placeholder, finale.placeholder]).toEqual([
      "30",
      "1",
      "2",
    ]);

    fireEvent.change(finale, { target: { value: "1,5" } });
    expect(screen.getByText(/nombre entier de semaines/)).toBeDefined();
    fireEvent.change(finale, { target: { value: "3" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Enregistrer la durée « Recette du livrable final »" }),
    );

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "duree_recette_finale_semaines", valeur: 3 });
  });

  it.each(["0", "0,5", "99,5", "100"])("refuse un acompte par défaut à %s", async (saisie) => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const acompte = await screen.findByLabelText("Acompte");
    const enregistrer = screen.getByRole("button", {
      name: /Enregistrer le pourcentage « Acompte »/,
    }) as HTMLButtonElement;

    fireEvent.change(acompte, { target: { value: saisie } });
    expect(screen.getByText("De 1 % à 99 %, au centième.")).toBeDefined();
    expect(enregistrer.disabled).toBe(true);
  });

  it.each([
    ["1", 1],
    ["30,25", 30.25],
    ["99", 99],
  ])("enregistre un acompte par défaut à %s", async (saisie, valeur) => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByLabelText("Acompte"), { target: { value: saisie } });
    fireEvent.click(screen.getByRole("button", { name: /Enregistrer le pourcentage « Acompte »/ }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "pourcentage.acompte_defaut", valeur });
  });

  it("règle le délai de validité d'une proposition avec son champ propre", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const delai = (await screen.findByLabelText("Validité d'une proposition")) as HTMLInputElement;
    expect(delai.placeholder).toBe("30");

    fireEvent.change(delai, { target: { value: "400" } });
    expect(screen.getByText(/nombre entier de jours/)).toBeDefined();
    fireEvent.change(delai, { target: { value: "45" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le délai de validité" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "delai_validite_proposition_jours", valeur: 45 });
  });

  it("règle la validité et le rappel d'une demande de signature", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const validite = (await screen.findByLabelText(
      "Validité d'une demande de signature",
    )) as HTMLInputElement;
    const rappel = screen.getByLabelText("Rappel avant expiration") as HTMLInputElement;
    expect(validite.placeholder).toBe("30");
    expect(rappel.placeholder).toBe("5");

    fireEvent.change(validite, { target: { value: "366" } });
    expect(screen.getByText(/de 1 à 365/)).toBeDefined();
    fireEvent.change(validite, { target: { value: "60" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Enregistrer la validité d'une demande de signature" }),
    );
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "signature.validite_jours", valeur: 60 });

    fireEvent.change(rappel, { target: { value: "31" } });
    expect(screen.getByText(/de 1 à 30/)).toBeDefined();
    fireEvent.change(rappel, { target: { value: "7" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le rappel avant expiration" }));
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures[1]).toEqual({ cle: "signature.rappel_expiration_jours", valeur: 7 });
  });

  it("règle le canal Slack des alertes, vide pour les couper", async () => {
    const { ecritures } = simulerReglages([
      { cle: "slack.canal_alertes", valeur: "C0123ABCD", updated_at: "2026-09-01T10:00:00Z" },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const canal = (await screen.findByLabelText("Canal des alertes")) as HTMLInputElement;
    expect(canal.value).toBe("C0123ABCD");
    const enregistrer = screen.getByRole("button", {
      name: "Enregistrer le canal des alertes",
    }) as HTMLButtonElement;
    expect(enregistrer.disabled).toBe(true);

    fireEvent.change(canal, { target: { value: "#alertes" } });
    expect(screen.getByText(/identifiant, comme C0123ABCD/)).toBeDefined();
    expect(enregistrer.disabled).toBe(true);

    fireEvent.change(canal, { target: { value: "  G0456EFGH " } });
    fireEvent.click(enregistrer);
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "slack.canal_alertes", valeur: "G0456EFGH" });

    fireEvent.change(canal, { target: { value: "" } });
    expect(enregistrer.disabled).toBe(false);
    fireEvent.click(enregistrer);
    await waitFor(() => expect(ecritures).toHaveLength(2));
    expect(ecritures[1]).toEqual({ cle: "slack.canal_alertes", valeur: "" });
  });

  it("règle le prix du JEH par défaut, en euros au centime (PHA-04)", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const prix = (await screen.findByLabelText("Prix du JEH")) as HTMLInputElement;
    expect(prix.placeholder).toBe("450");

    fireEvent.change(prix, { target: { value: "0" } });
    expect(screen.getByText(/de plus de 0 à 5000 €/)).toBeDefined();
    fireEvent.change(prix, { target: { value: "412,5" } });
    fireEvent.click(
      screen.getByRole("button", { name: "Enregistrer le prix du JEH par défaut" }),
    );

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "montant.prix_jeh_defaut", valeur: 412.5 });
  });

  it("propose la valeur usuelle de chaque frais quand rien n'est réglé", async () => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const frais = (await screen.findByLabelText("Frais de gestion")) as HTMLInputElement;
    const eco = screen.getByLabelText("Éco-participation") as HTMLInputElement;
    expect(frais.placeholder).toBe("15");
    expect(eco.placeholder).toBe("3");
  });

  it("affiche le pourcentage enregistré tel quel, sans proposer de le réécrire", async () => {
    simulerReglages([FRAIS_GESTION]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByLabelText("Frais de gestion")) as HTMLInputElement;
    expect(champ.value).toBe("15");
    expect(
      (
        screen.getByRole("button", {
          name: /Enregistrer le pourcentage « Frais de gestion »/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    // Un réglage à champ propre ne se modifie pas aussi en JSON brut.
    expect(screen.queryByLabelText(`Valeur de ${FRAIS_GESTION.cle}`)).toBeNull();
  });

  it("n'affiche aucune date de modification", async () => {
    simulerReglages([FRAIS_GESTION, CLE_API, MODELE, PARAMETRE]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`)).toBeDefined();
    expect(screen.queryByText(/Modifiée? le/)).toBeNull();
  });

  it("dit qu'une valeur enregistrée inexploitable est ignorée, plutôt que de la taire", async () => {
    // Écrite hors de l'API — le serveur refuse ce type à l'écriture et l'ignore
    // à la lecture : un champ vide laisserait croire à un réglage absent.
    simulerReglages([{ ...FRAIS_GESTION, valeur: "15 %" }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByLabelText("Frais de gestion")) as HTMLInputElement;
    expect(champ.value).toBe("");
    expect(screen.getByText(/n'est pas un pourcentage : elle est ignorée/)).toBeDefined();
  });
});

describe("clé API du fournisseur d'IA : écriture seule (ADM-04, NFR-02)", () => {
  it("affiche l'aperçu, jamais la clé, et ne préremplit pas le champ", async () => {
    const { simulation } = simulerReglages([CLE_API, MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Clé enregistrée")).toBeDefined();
    expect(screen.getByText(APERCU)).toBeDefined();

    const champ = (await screen.findByLabelText("Remplacer la clé API")) as HTMLInputElement;
    // Le champ part vide : il ne porte ni la clé (que l'API ne rend pas) ni son
    // aperçu (que le serveur refuserait en 422).
    expect(champ.value).toBe("");
    expect(champ.type).toBe("password");
    // Ni ligne de tableau : un aperçu réécrit en JSON effacerait la clé.
    expect(screen.queryByLabelText(`Valeur de ${CLE_API.cle}`)).toBeNull();

    const bouton = screen.getByRole("button", { name: "Remplacer la clé" }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    fireEvent.click(bouton);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("montre une clé chiffrée avec une autre clé serveur comme à ressaisir", async () => {
    simulerReglages([
      { ...CLE_API, valeur: { secret: true, apercu: APERCU, lisible: false } },
      MODELE,
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Clé à ressaisir")).toBeDefined();
    expect(screen.queryByText("Clé enregistrée")).toBeNull();
    expect(screen.getByLabelText("Remplacer la clé API")).toBeDefined();
  });

  it("envoie la clé saisie comme une chaîne, puis vide le champ", async () => {
    const { ecritures } = simulerReglages([CLE_API, MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    const clef = `sk-ant-api03-${"x".repeat(30)}`;
    const champ = (await screen.findByLabelText("Remplacer la clé API")) as HTMLInputElement;
    fireEvent.change(champ, { target: { value: ` ${clef} ` } });
    fireEvent.click(screen.getByRole("button", { name: "Remplacer la clé" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.cle_api", valeur: clef });
    // Rien ne reste à l'écran de la clé qui vient d'être envoyée.
    await waitFor(() => expect(champ.value).toBe(""));
  });

  it("refuse une clé manifestement tronquée", async () => {
    const { simulation } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Aucune clé enregistrée")).toBeDefined();
    fireEvent.change(screen.getByLabelText("Clé API"), { target: { value: "sk-ant" } });

    expect(screen.getByText(/collez-la en entier/)).toBeDefined();
    expect(
      (screen.getByRole("button", { name: "Enregistrer la clé" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });
});

const CATALOGUE = [
  { id: "claude-opus-5-5", nom: "Claude Opus 5.5" },
  { id: "claude-opus-5", nom: "Claude Opus 5" },
];

describe("modèle du fournisseur d'IA, choisi dans la liste du fournisseur (ADM-04)", () => {
  it("propose les modèles de la clé et enregistre celui qui est choisi", async () => {
    const { ecritures } = simulerReglages([CLE_API, MODELE], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = (await screen.findByRole("combobox", { name: "Modèle" })) as HTMLSelectElement;
    await waitFor(() => expect(liste.disabled).toBe(false));
    expect(liste.value).toBe("claude-opus-5");
    expect(within(liste).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Claude Opus 5.5",
      "Claude Opus 5",
    ]);

    const bouton = screen.getByRole("button", { name: "Enregistrer le modèle" });
    expect((bouton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(liste, { target: { value: "claude-opus-5-5" } });
    fireEvent.click(bouton);

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.modele", valeur: "claude-opus-5-5" });
  });

  it("ne relit la liste chez le fournisseur qu'au changement de clé", async () => {
    const { simulation, ecritures } = simulerReglages([CLE_API, MODELE], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");
    const lectures = () =>
      simulation.appels.filter((appel) => appel.url.endsWith("/parametres/ia/modeles")).length;

    await screen.findByRole("option", { name: "Claude Opus 5.5" });
    fireEvent.change(screen.getByLabelText("Frais de gestion"), { target: { value: "12" } });
    fireEvent.click(
      screen.getByRole("button", { name: /Enregistrer le pourcentage « Frais de gestion »/ }),
    );
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(lectures()).toBe(1);

    fireEvent.change(screen.getByLabelText("Remplacer la clé API"), {
      target: { value: `sk-ant-api03-${"y".repeat(30)}` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Remplacer la clé" }));
    await waitFor(() => expect(lectures()).toBe(2));
  });

  it("garde dans la liste un identifiant saisi avant l'enregistrement de la clé", async () => {
    const { ecritures } = simulerReglages([], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Modèle" }), {
      target: { value: "claude-sonnet-5" },
    });
    fireEvent.change(screen.getByLabelText("Clé API"), {
      target: { value: `sk-ant-api03-${"z".repeat(30)}` },
    });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer la clé" }));

    const liste = (await screen.findByRole("combobox", { name: "Modèle" })) as HTMLSelectElement;
    await waitFor(() => expect(liste.disabled).toBe(false));
    // Ce qu'« Enregistrer » enverrait est ce que la liste montre.
    expect(liste.value).toBe("claude-sonnet-5");
    expect(liste.selectedOptions[0]?.textContent).toBe("claude-sonnet-5 (indisponible)");
    expect(ecritures.map((ecriture) => ecriture.cle)).toEqual(["ia.cle_api"]);
  });

  it("garde à l'écran un modèle enregistré que le fournisseur ne propose plus", async () => {
    simulerReglages([CLE_API, { ...MODELE, valeur: "claude-opus-4-1" }], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = (await screen.findByRole("combobox", { name: "Modèle" })) as HTMLSelectElement;
    await waitFor(() => expect(liste.disabled).toBe(false));
    expect(liste.value).toBe("claude-opus-4-1");
    expect(within(liste).getByRole("option", { name: "claude-opus-4-1 (indisponible)" })).toBeDefined();
  });

  it("ne présélectionne aucun modèle quand rien n'est réglé", async () => {
    simulerReglages([CLE_API], CATALOGUE);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = (await screen.findByRole("combobox", { name: "Modèle" })) as HTMLSelectElement;
    await waitFor(() => expect(liste.disabled).toBe(false));
    expect(liste.value).toBe("");
    expect(
      (screen.getByRole("button", { name: "Enregistrer le modèle" }) as HTMLButtonElement).disabled,
    ).toBe(true);
  });
});

describe("modèle du fournisseur d'IA, saisi quand la liste est indisponible (ADM-04)", () => {
  it("enregistre un identifiant de modèle", async () => {
    const { ecritures } = simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByRole("textbox", { name: "Modèle" })) as HTMLInputElement;
    expect(champ.value).toBe("claude-opus-5");
    fireEvent.change(champ, { target: { value: "claude-sonnet-5" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le modèle" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.modele", valeur: "claude-sonnet-5" });
  });

  it("dit qu'une valeur enregistrée inexploitable laisse le modèle par défaut", async () => {
    simulerReglages([{ ...MODELE, valeur: 42 }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByRole("textbox", { name: "Modèle" })) as HTMLInputElement;
    expect(champ.value).toBe("");
    expect(screen.getByText(/n'est pas un modèle/)).toBeDefined();
  });

  it("refuse un modèle qui n'est pas un identifiant, sans attendre le serveur", async () => {
    const { simulation } = simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByRole("textbox", { name: "Modèle" }), {
      target: { value: "le dernier Claude" },
    });

    expect(screen.getByText(/sans espace/)).toBeDefined();
    expect(
      (screen.getByRole("button", { name: "Enregistrer le modèle" }) as HTMLButtonElement).disabled,
    ).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });
});

describe("création d'une clé : les réglages à champ propre en sont exclus", () => {
  it("renvoie vers le champ dédié plutôt que de créer la clé en JSON brut", async () => {
    simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.click(await screen.findByRole("button", { name: "Nouveau paramètre" }));
    const modale = within(screen.getByRole("dialog"));
    fireEvent.change(modale.getByLabelText("Clé"), {
      target: { value: "pourcentage.frais_gestion_defaut" },
    });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.05" } });

    expect(modale.getByText(/son propre champ/)).toBeDefined();
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

const EFFORT = {
  cle: "ia.effort",
  valeur: "low",
  updated_at: "2026-10-27T09:00:00Z",
};

describe("effort du fournisseur d'IA, choisi dans une liste fermée (ADM-04)", () => {
  it("montre l'effort enregistré et enregistre celui qui est choisi", async () => {
    const { ecritures } = simulerReglages([EFFORT]);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = (await screen.findByRole("combobox", { name: "Effort" })) as HTMLSelectElement;
    expect(liste.value).toBe("low");
    expect(
      within(liste)
        .getAllByRole("option")
        .map((option) => option.getAttribute("value")),
    ).toEqual(["low", "medium", "high"]);

    const bouton = screen.getByRole("button", { name: "Enregistrer l'effort" });
    expect((bouton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(liste, { target: { value: "medium" } });
    fireEvent.click(bouton);

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.effort", valeur: "medium" });
  });

  it("sans réglage, présélectionne le défaut et permet de l'enregistrer", async () => {
    simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const liste = (await screen.findByRole("combobox", { name: "Effort" })) as HTMLSelectElement;
    expect(liste.value).toBe("low");
    expect(screen.getByText(/Aucun effort valable enregistré/)).toBeDefined();
    expect(
      (screen.getByRole("button", { name: "Enregistrer l'effort" }) as HTMLButtonElement).disabled,
    ).toBe(false);
  });
});

describe("adresse de signature du président (SIG-02)", () => {
  it("sans réglage, rien à enregistrer ni à saisir ; cochée, une adresse est exigée puis enregistrée", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const caseFixe = await screen.findByRole("checkbox", { name: /adresse de signature fixe/ });
    const bouton = screen.getByRole("button", {
      name: "Enregistrer l'adresse de signature",
    }) as HTMLButtonElement;
    expect(bouton.disabled).toBe(true);
    // Case décochée : le champ de l'adresse n'est pas proposé.
    expect(screen.queryByLabelText("Adresse de signature")).toBeNull();

    fireEvent.click(caseFixe);
    expect(screen.getByText(/Saisissez l'adresse à laquelle envoyer/)).toBeDefined();
    expect(bouton.disabled).toBe(true);

    fireEvent.change(screen.getByLabelText("Adresse de signature"), { target: { value: " signature@etic-insa.com " } });
    fireEvent.click(bouton);

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({
      cle: "signature.adresse_president",
      valeur: { active: true, email: "signature@etic-insa.com" },
    });
  });

  it("décochée, masque le champ et garde la dernière adresse valable", async () => {
    const { ecritures } = simulerReglages([
      {
        cle: "signature.adresse_president",
        valeur: { active: true, email: "signature@etic-insa.com" },
        updated_at: "2026-10-31T09:00:00Z",
      },
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const caseFixe = (await screen.findByRole("checkbox", {
      name: /adresse de signature fixe/,
    })) as HTMLInputElement;
    expect(caseFixe.checked).toBe(true);
    const champ = screen.getByLabelText("Adresse de signature") as HTMLInputElement;
    expect(champ.value).toBe("signature@etic-insa.com");
    // Une saisie fautive, puis masquée en décochant, ne bloque pas l'enregistrement.
    fireEvent.change(champ, { target: { value: "signature@" } });

    fireEvent.click(caseFixe);
    expect(screen.queryByLabelText("Adresse de signature")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer l'adresse de signature" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({
      cle: "signature.adresse_president",
      valeur: { active: false, email: "signature@etic-insa.com" },
    });
  });
});

describe("navigation retenue tant qu'un réglage n'est pas enregistré", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("retient la navigation d'un réglage modifié, puis la relâche une fois enregistré", async () => {
    const confirmer = vi.spyOn(globalThis, "confirm").mockReturnValue(false);
    const { ecritures } = simulerReglages([]);
    const { router } = rendrePage(<ParametresPage />, "/parametres");

    const prix = (await screen.findByLabelText("Prix du JEH")) as HTMLInputElement;
    expect(confirmer).not.toHaveBeenCalled();

    fireEvent.change(prix, { target: { value: "412,5" } });
    await act(() => router.navigate("/ailleurs"));
    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(router.state.location.pathname).toBe("/parametres");

    // Fermer l'onglet ou recharger : le navigateur demande aussi.
    const fermeture = new Event("beforeunload", { cancelable: true });
    globalThis.dispatchEvent(fermeture);
    expect(fermeture.defaultPrevented).toBe(true);

    fireEvent.click(
      screen.getByRole("button", { name: "Enregistrer le prix du JEH par défaut" }),
    );
    await waitFor(() => expect(ecritures).toHaveLength(1));
    // Enregistré : plus rien à perdre.
    await waitFor(() => {
      const apres = new Event("beforeunload", { cancelable: true });
      globalThis.dispatchEvent(apres);
      expect(apres.defaultPrevented).toBe(false);
    });
    await act(() => router.navigate("/ailleurs"));
    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(router.state.location.pathname).toBe("/ailleurs");
  });

  it("laisse partir quand l'administrateur confirme, et retient une clé API saisie", async () => {
    const confirmer = vi.spyOn(globalThis, "confirm").mockReturnValue(true);
    simulerReglages([]);
    const { router } = rendrePage(<ParametresPage />, "/parametres");

    const cle = await screen.findByLabelText("Clé API");
    fireEvent.change(cle, { target: { value: "sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123456789" } });
    await act(() => router.navigate("/ailleurs"));

    expect(confirmer).toHaveBeenCalledTimes(1);
    expect(router.state.location.pathname).toBe("/ailleurs");
  });
});
