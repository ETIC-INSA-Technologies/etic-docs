/**
 * Paramètres applicatifs — ADM-04.
 *
 * Critère d'acceptation : « modifier au moins un paramètre persisté ». Le
 * backend était réel et testé ; l'écran, lui, ne l'était pas — et c'est lui que
 * le critère désigne.
 */
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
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

describe("écran des paramètres", () => {
  it("enregistre une valeur modifiée (ADM-04)", async () => {
    const simulation = simulerApi(MEMBRE_MANAGE, [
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
      ["/api/v1/parametres", () => reponseJson([PARAMETRE])],
    ]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText(`Valeur de ${PARAMETRE.cle}`);
    fireEvent.change(champ, { target: { value: "pas du json" } });

    expect(await screen.findByText(/JSON invalide/)).toBeDefined();
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("n'affirme pas que les valeurs par défaut viennent du fichier .env", async () => {
    simulerApi(MEMBRE_MANAGE, [["/api/v1/parametres", () => reponseJson([])]]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Aucun autre paramètre enregistré")).toBeDefined();
    expect(screen.getByText(/valeur de repli prévue dans son code/)).toBeDefined();
    expect(screen.queryByText(/\.env/)).toBeNull();
    // La création reste accessible quand la table est vide : c'est là qu'elle sert.
    expect(screen.getByRole("button", { name: "Nouveau paramètre" })).toBeDefined();
  });

  it("crée une clé depuis l'écran, par la route de création stricte (ADM-04)", async () => {
    const corps: unknown[] = [];
    const simulation = simulerApi(MEMBRE_MANAGE, [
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
    simulerApi(MEMBRE_MANAGE, [["/api/v1/parametres", () => reponseJson([PARAMETRE])]]);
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
    simulerApi(MEMBRE_MANAGE, [["/api/v1/parametres", () => reponseJson([PARAMETRE, objet])]]);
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

/* -- Réglages du Lot 2 : montants par défaut, clé API et modèle (ADM-04, §8.4) -- */

const FRAIS_GESTION = {
  cle: "montant.frais_gestion_defaut",
  valeur: 200,
  updated_at: "2026-09-20T09:00:00Z",
};

/** Ce que l'API renvoie d'un secret : jamais le clair, seulement l'aperçu (NFR-02). */
const CLE_API = {
  cle: "ia.cle_api",
  valeur: { secret: true, apercu: "sk-ant…" },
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
 * vrai, qui masque la valeur d'un secret dans sa réponse.
 */
function simulerReglages(lignes: { cle: string; valeur: unknown; updated_at: string }[]) {
  const ecritures: Ecriture[] = [];
  const simulation = simulerApi(MEMBRE_MANAGE, [
    [
      "/api/v1/parametres",
      (url, init) => {
        if (init?.method !== "PUT") return reponseJson(lignes);
        const cle = decodeURIComponent(url.split("/parametres/")[1] ?? "");
        const valeur = (JSON.parse(String(init.body)) as { valeur: unknown }).valeur;
        ecritures.push({ cle, valeur });
        const servie = cle === CLE_API.cle ? { secret: true, apercu: "sk-ant…" } : valeur;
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

describe("montants par défaut (ADM-04, §5.4.4)", () => {
  it("enregistre en euros le montant saisi, sans aucune conversion", async () => {
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText("Frais de gestion");
    fireEvent.change(champ, { target: { value: "200" } });
    fireEvent.click(
      screen.getByRole("button", { name: /Enregistrer le montant « Frais de gestion »/ }),
    );

    // 200 saisi, 200 enregistré : les frais sont un MONTANT négocié au cas par
    // cas, jamais un taux (décision du 2026-09-23).
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "montant.frais_gestion_defaut", valeur: 200 });
  });

  it("refuse un montant négatif avant tout envoi, en langage métier", async () => {
    const { simulation } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText("Éco-participation");
    fireEvent.change(champ, { target: { value: "-5" } });

    expect(screen.getByText(/positif ou nul/)).toBeDefined();
    expect(champ.getAttribute("aria-invalid")).toBe("true");
    expect(
      (
        screen.getByRole("button", {
          name: /Enregistrer le montant « Éco-participation »/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    expect(simulation.appels.some((appel) => appel.methode === "PUT")).toBe(false);
  });

  it("n'oppose aucune borne haute à un montant négocié", async () => {
    // Un taux se bornait à 100 % ; un montant de frais, lui, n'a pas de plafond.
    const { ecritures } = simulerReglages([]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = await screen.findByLabelText("Frais de gestion");
    fireEvent.change(champ, { target: { value: "5000" } });

    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(
      screen.getByRole("button", { name: /Enregistrer le montant « Frais de gestion »/ }),
    );
    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]?.valeur).toBe(5000);
  });

  it("affiche le montant enregistré tel quel, sans proposer de le réécrire", async () => {
    simulerReglages([FRAIS_GESTION]);
    rendrePage(<ParametresPage />, "/parametres");

    // 200 enregistré, « 200 » affiché — et aucune décimale parasite qui ferait
    // croire à une modification en attente.
    const champ = (await screen.findByLabelText("Frais de gestion")) as HTMLInputElement;
    expect(champ.value).toBe("200");
    expect(
      (
        screen.getByRole("button", {
          name: /Enregistrer le montant « Frais de gestion »/,
        }) as HTMLButtonElement
      ).disabled,
    ).toBe(true);
    // Un réglage à champ propre ne se modifie pas aussi en JSON brut.
    expect(screen.queryByLabelText(`Valeur de ${FRAIS_GESTION.cle}`)).toBeNull();
  });

  it("dit qu'une valeur enregistrée inexploitable est ignorée, plutôt que de la taire", async () => {
    // Écrite hors de l'API — le serveur refuse ce type à l'écriture et l'ignore
    // à la lecture : un champ vide laisserait croire à un réglage absent.
    simulerReglages([{ ...FRAIS_GESTION, valeur: "200 €" }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByLabelText("Frais de gestion")) as HTMLInputElement;
    expect(champ.value).toBe("");
    expect(screen.getByText(/n'est pas un montant : elle est ignorée/)).toBeDefined();
  });
});

describe("clé API du fournisseur d'IA : écriture seule (ADM-04, NFR-02)", () => {
  it("affiche l'aperçu, jamais la clé, et ne préremplit pas le champ", async () => {
    const { simulation } = simulerReglages([CLE_API, MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    expect(await screen.findByText("Clé enregistrée")).toBeDefined();
    expect(screen.getByText("sk-ant…")).toBeDefined();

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
      { ...CLE_API, valeur: { secret: true, apercu: "sk-ant…", lisible: false } },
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

describe("modèle du fournisseur d'IA (ADM-04)", () => {
  it("enregistre un identifiant de modèle", async () => {
    const { ecritures } = simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByLabelText("Modèle")) as HTMLInputElement;
    expect(champ.value).toBe("claude-opus-5");
    fireEvent.change(champ, { target: { value: "claude-sonnet-5" } });
    fireEvent.click(screen.getByRole("button", { name: "Enregistrer le modèle" }));

    await waitFor(() => expect(ecritures).toHaveLength(1));
    expect(ecritures[0]).toEqual({ cle: "ia.modele", valeur: "claude-sonnet-5" });
  });

  it("dit qu'une valeur enregistrée inexploitable laisse le modèle par défaut", async () => {
    simulerReglages([{ ...MODELE, valeur: 42 }]);
    rendrePage(<ParametresPage />, "/parametres");

    const champ = (await screen.findByLabelText("Modèle")) as HTMLInputElement;
    expect(champ.value).toBe("");
    expect(screen.getByText(/n'est pas un modèle/)).toBeDefined();
  });

  it("refuse un modèle qui n'est pas un identifiant, sans attendre le serveur", async () => {
    const { simulation } = simulerReglages([MODELE]);
    rendrePage(<ParametresPage />, "/parametres");

    fireEvent.change(await screen.findByLabelText("Modèle"), {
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
      target: { value: "montant.frais_gestion_defaut" },
    });
    fireEvent.change(modale.getByLabelText("Valeur (JSON)"), { target: { value: "0.05" } });

    expect(modale.getByText(/son propre champ/)).toBeDefined();
    expect((modale.getByRole("button", { name: "Créer" }) as HTMLButtonElement).disabled).toBe(true);
  });
});
