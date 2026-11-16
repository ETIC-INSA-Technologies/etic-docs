/**
 * Page de dépôt du phasage — AUTH-09, PHA-01.
 *
 * Propriétés que cet écran doit tenir :
 *   • il ne connaît AUCUNE session : pas d'appel à `/auth/me`, pas de
 *     redirection vers le SSO quand le serveur répond 401, aucun lien vers
 *     l'admin — le jeton du lien fait toute l'authentification ;
 *   • il n'affiche de l'étude que son contexte commun, lu sans consommer le lien
 *     pour pré-remplir le champ — et pas de formulaire tant qu'il n'est pas lu :
 *     un champ vide, envoyé, l'effacerait ;
 *   • le jeton est consommé DÈS QU'IL EST PRÉSENTÉ : un refus du serveur le perd,
 *     et l'écran doit le dire, là où un refus prononcé avant l'envoi le préserve ;
 *   • un fichier manifestement non conforme n'est pas envoyé du tout : le lien
 *     vaut mieux que d'être dépensé pour un refus prévisible ;
 *   • un succès referme le parcours et renvoie vers la carte, sans interroger
 *     l'état de l'analyse en boucle.
 */
import { cleanup, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { DepotPhasagePage } from "./DepotPhasagePage";
import { NATURES_DEPOT } from "../lib/phasage";
import { choisir, inactif, optionsDe, valeurAffichee } from "../test/controles";
import { ANALYSE, rendrePageNue, reponseErreur, reponseJson, simulerApi } from "../test/rendu";

// Forme d'un jeton émis : 43 caractères URL-safe (`_MOTIF_JETON` du backend). Une valeur d'une
// autre forme n'est pas lue, et la page ne tente aucun dépôt.
const JETON = "AbCdEfGhIjKlMnOpQrStUvWxYz0123456789-_AbCdE";
const CHEMIN = `/phasage/depot#jeton=${JETON}`;

function pdf(nom = "phasage.pdf") {
  return new File(["%PDF-1.7 contenu"], nom, { type: "application/pdf" });
}

const CHEMIN_CONTEXTE = "/api/v1/phasage/depot/contexte";

/** Titre de l'écran d'un dépôt fait. */
const DEPOSE = "Document déposé, analyse lancée";

/** Lecture du contexte de l'étude, sans consommer le lien. Avant la route du dépôt : la
 *  simulation retient la première route dont le fragment figure dans l'URL. */
function routeContexte(
  contexte: string | null,
  natures: readonly string[] = TOUTES_NATURES,
): [string, () => Response] {
  return [CHEMIN_CONTEXTE, () => reponseJson({ contexte, natures })];
}

const TOUTES_NATURES = ["phasage", "PC", "CE", "BC"];

/** Serveur simulé du dépôt. `me` à `null` : aucune session, comme en vrai. */
function simulerDepot(
  reponse: (init?: RequestInit) => Response,
  contexte: string | null = null,
  natures: readonly string[] = TOUTES_NATURES,
) {
  const corps: FormData[] = [];
  const { appels } = simulerApi(null, [
    routeContexte(contexte, natures),
    [
      "/api/v1/phasage/depot",
      (_url, init) => {
        corps.push(init?.body as FormData);
        return reponse(init);
      },
    ],
  ]);
  return { appels, corps };
}

/** Le champ caché de la zone de dépôt (`FileDropZone`) : son choix se lit après coup. */
function champFichier() {
  return document.querySelector<HTMLInputElement>('input[type="file"]')!;
}

/** Le libellé d'une nature dans la liste « Nature du document ». */
function libelleNature(nature: string) {
  return NATURES_DEPOT.find((element) => element.valeur === nature)!.libelle;
}

/** Le formulaire n'apparaît qu'une fois le contexte de l'étude lu. */
async function choisirFichier(fichier: File, nature: string | null = "phasage") {
  await screen.findByLabelText("Nature du document");
  fireEvent.change(champFichier(), { target: { files: [fichier] } });
  await screen.findByText(fichier.name);
  if (nature !== null) {
    await choisir(screen.getByLabelText("Nature du document"), libelleNature(nature));
  }
}

function deposer() {
  fireEvent.click(screen.getByRole("button", { name: "Déposer le document" }));
}

describe("page de dépôt du phasage", () => {
  it("ne consulte aucune session et n'ouvre aucune navigation vers l'admin", async () => {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await screen.findByRole("button", { name: "Déposer le document" });
    // L'usage unique du lien se dit AVANT le dépôt.
    expect(screen.getByText(/Ce lien ne sert qu'une fois/)).toBeTruthy();

    expect(appels.some((appel) => appel.url.includes("/auth/me"))).toBe(false);
    expect(document.querySelectorAll("a")).toHaveLength(0);
  });

  it("dépose le fichier avec le jeton et referme le parcours sur la carte", async () => {
    // Faux minuteurs dès le rendu : une interrogation programmée après le dépôt le serait
    // sur eux, et l'avance d'une minute ci-dessous la déclencherait.
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      await deposerEtVerifier();
    } finally {
      vi.useRealTimers();
    }
  });

  it("rouverte avec le même lien après le dépôt, réaffiche le dépôt sans relire le contexte", async () => {
    // HubSpot recrée sa fenêtre, jeton compris, quand on la ferme : relire le contexte d'un
    // lien consommé ne ferait qu'essuyer un refus.
    const appels = await deposerPuisFermer();
    const avant = appels.length;

    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    expect(screen.getByText(DEPOSE)).toBeTruthy();
    expect(screen.getByText("phasage-technique.pdf")).toBeTruthy();
    expect(appels.length).toBe(avant);
  });

  it("relit le contexte d'un autre lien, même après un dépôt", async () => {
    const appels = await deposerPuisFermer();

    const autre = `/phasage/depot#jeton=${"Z".repeat(43)}`;
    rendrePageNue(<DepotPhasagePage />, autre, "/phasage/depot");

    await screen.findByLabelText("Nature du document");
    expect(appels.filter((appel) => appel.url.includes(CHEMIN_CONTEXTE))).toHaveLength(2);
  });

  /** Dépose avec `JETON`, puis ferme la page ; rend les appels faits au serveur simulé. */
  async function deposerPuisFermer() {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");
    await choisirFichier(pdf());
    deposer();
    await screen.findByText(DEPOSE);
    cleanup();
    return appels;
  }

  async function deposerEtVerifier() {
    const { appels, corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    deposer();

    await screen.findByText("Document déposé, analyse lancée");

    // Le multipart porte exactement ce que le contrat attend : le jeton et le fichier.
    expect(corps).toHaveLength(1);
    const envoye = corps[0] as FormData;
    expect(envoye.get("jeton")).toBe(JETON);
    expect((envoye.get("fichier") as File).name).toBe("phasage.pdf");
    // Sans contexte (ni dans l'étude, ni saisi), le champ ne part pas.
    expect(envoye.has("contexte")).toBe(false);

    // Le nom du document déposé est rendu ; l'identifiant de l'étude, jamais.
    expect(screen.getByText("phasage-technique.pdf")).toBeTruthy();
    expect(screen.queryByText(/0421/)).toBeNull();
    expect(screen.getByText(/carte ETIC Docs de la transaction/)).toBeTruthy();

    // Aucune interrogation en boucle : cette page ne suit pas l'analyse.
    const apresDepot = appels.length;
    await vi.advanceTimersByTimeAsync(60_000);
    expect(appels.length).toBe(apresDepot);
  }

  it("pré-remplit le contexte de l'étude, lu sans consommer le lien, et l'envoie", async () => {
    const { appels, corps } = simulerDepot(
      () => reponseJson(ANALYSE),
      "La phase 2 est offerte.",
    );
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    const champ = screen.getByLabelText<HTMLTextAreaElement>("Contexte de l'étude (facultatif)");
    expect(champ.value).toBe("La phase 2 est offerte.");
    const lecture = appels.find((appel) => appel.url.includes(CHEMIN_CONTEXTE));
    expect(lecture?.methode).toBe("POST");
    deposer();

    await screen.findByText("Document déposé, analyse lancée");
    expect((corps[0] as FormData).get("contexte")).toBe("La phase 2 est offerte.");
  });

  it("n'envoie pas de contexte quand le champ pré-rempli est vidé : il s'efface", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE), "Ancien contexte.");
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    fireEvent.change(screen.getByLabelText("Contexte de l'étude (facultatif)"), {
      target: { value: "   " },
    });
    deposer();

    await screen.findByText("Document déposé, analyse lancée");
    expect((corps[0] as FormData).has("contexte")).toBe(false);
  });

  it("n'offre pas le dépôt quand le lien est refusé à la lecture du contexte", async () => {
    simulerApi(null, [
      [
        CHEMIN_CONTEXTE,
        () =>
          reponseErreur("unauthenticated", 401, {
            raison: "jeton_depot_expire",
          }),
      ],
    ]);
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await screen.findByText("Lien expiré");
    expect(screen.getByText(/rouvrez le dépôt depuis la carte/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: /Réessayer/ })).toBeNull();
    expect(screen.queryByLabelText("Document")).toBeNull();
    expect(screen.queryByRole("button", { name: /Déposer/ })).toBeNull();
  });

  it("envoie le contexte saisi dans la même requête que le fichier", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    fireEvent.change(screen.getByLabelText("Contexte de l'étude (facultatif)"), {
      target: { value: "  La phase 3 est offerte.  " },
    });
    // Le compteur suit la longueur que le champ borne, blancs compris.
    expect(screen.getByText("27 / 4000 caractères")).toBeTruthy();
    deposer();

    await screen.findByText("Document déposé, analyse lancée");
    expect(corps).toHaveLength(1);
    expect((corps[0] as FormData).get("contexte")).toBe("La phase 3 est offerte.");
  });

  it("dit qu'un contexte refusé laisse le lien valable", async () => {
    simulerDepot(() =>
      reponseErreur("validation_error", 422, {
        errors: [{ loc: ["body", "contexte"], type: "too_long", msg: "Trop long." }],
      }),
    );
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    fireEvent.change(screen.getByLabelText("Contexte de l'étude (facultatif)"), {
      target: { value: "Contexte." },
    });
    deposer();

    await screen.findByText("Contexte trop long");
    expect(screen.queryByText(/consommé par cette tentative/)).toBeNull();
    expect(screen.getByText(/ce lien est toujours valable/)).toBeTruthy();
  });

  it("refuse dès le choix un fichier qui n'est pas un PDF : rien n'est envoyé, le lien reste intact", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await screen.findByLabelText("Nature du document");
    fireEvent.change(champFichier(), {
      target: { files: [new File(["texte"], "phasage.docx", { type: "application/msword" })] },
    });
    await choisir(screen.getByLabelText("Nature du document"), "Phasage technique");

    expect(await screen.findByText(/phasage\.docx\s*: type de fichier non accepté/)).toBeTruthy();
    // Aucun fichier retenu : le dépôt reste verrouillé, et le lien n'est jamais présenté.
    const bouton = screen.getByRole("button", { name: "Déposer le document" });
    expect(inactif(bouton)).toBe(true);
    deposer();
    expect(corps).toHaveLength(0);
    expect(screen.queryByText(/consommé par cette tentative/)).toBeNull();
  });

  it("n'envoie rien pour un fichier dont le contenu n'est pas un PDF, et garde le lien valable", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(new File(["PK\u0003\u0004 archive"], "phasage.pdf", { type: "application/pdf" }));
    deposer();

    await screen.findByText("Fichier non conforme");
    expect(screen.getByText(/ce lien est toujours valable/)).toBeTruthy();
    expect(corps).toHaveLength(0);

    // Un autre fichier efface le refus.
    fireEvent.click(screen.getByRole("button", { name: "Changer de fichier" }));
    expect(screen.queryByText("Fichier non conforme")).toBeNull();
  });

  it("dit qu'un lien expiré est perdu et où en redemander un", async () => {
    simulerDepot(() => reponseErreur("unauthenticated", 401, { raison: "jeton_depot_expire" }));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    deposer();

    await screen.findByText("Lien expiré");
    expect(screen.getByText(/consommé par cette tentative/)).toBeTruthy();
    expect(screen.getByText(/rouvrez le dépôt depuis la carte/i)).toBeTruthy();
    // Un nouvel essai serait refusé à coup sûr : le dépôt se verrouille.
    expect(inactif(screen.getByRole("button", { name: "Déposer le document" }))).toBe(true);
    // Un 401 ne renvoie PAS vers le SSO : il n'y a pas de session à rouvrir ici.
    expect(screen.queryByText(/connexion/i)).toBeNull();
  });

  it("nomme chaque refus du serveur par sa raison", async () => {
    const cas: [string, number, string][] = [
      ["jeton_depot_deja_utilise", 401, "Lien déjà utilisé"],
      ["jeton_depot_invalide", 401, "Lien non valide"],
      ["jeton_depot_illisible", 401, "Lien illisible"],
      ["format_non_accepte", 400, "Fichier refusé"],
      ["fichier_trop_volumineux", 400, "Fichier trop volumineux"],
      ["contenu_incoherent", 400, "Fichier refusé"],
      ["analyse_deja_ouverte", 409, "Une analyse est déjà en cours"],
      ["etude_incoherente", 409, "Étude incohérente avec sa transaction"],
    ];

    for (const [raison, statut, titre] of cas) {
      const code = statut === 401 ? "unauthenticated" : statut === 409 ? "conflict" : "invalid_request";
      simulerDepot(() => reponseErreur(code, statut, { raison }));
      const { unmount } = rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

      await choisirFichier(pdf());
      deposer();

      await screen.findByText(titre);
      unmount();
    }
  });

  it("distingue un service externe indisponible d'un refus du fichier", async () => {
    simulerDepot(() => reponseErreur("external_service_unavailable", 502, { service: "hubspot" }));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    deposer();

    await screen.findByText("Service externe indisponible");
    expect(screen.getByText(/consommé par cette tentative/)).toBeTruthy();
  });

  it("n'affirme pas que le lien est perdu quand le serveur n'a pas répondu", async () => {
    simulerApi(null, [
      routeContexte(null),
      [
        "/api/v1/phasage/depot",
        () => {
          throw new Error("réseau coupé");
        },
      ],
    ]);
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf());
    deposer();

    await screen.findByText("Serveur injoignable");
    expect(screen.queryByText(/consommé par cette tentative/)).toBeNull();
    expect(inactif(screen.getByRole("button", { name: "Déposer le document" }))).toBe(false);
  });

  it("retire le jeton de l'adresse dès qu'il est lu, et s'en sert encore au dépôt", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    const { router } = rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await screen.findByRole("button", { name: "Déposer le document" });
    await waitFor(() => {
      expect(router.state.location.hash).toBe("");
    });
    // Remplacement, pas navigation : aucune entrée d'historique ne garde le jeton.
    expect(router.state.historyAction).toBe("REPLACE");

    await choisirFichier(pdf());
    deposer();
    await screen.findByText("Document déposé, analyse lancée");
    expect((corps[0] as FormData).get("jeton")).toBe(JETON);
  });

  it.each([
    ["sa query string", `${CHEMIN}?userId=123&portalId=1000001&userEmail=a%40b.fr`],
    ["un `?` encodé", `${CHEMIN}%3FuserId%3D123%26portalId%3D1000001`],
    ["un fragment encodé en entier", `/phasage/depot#jeton%3D${JETON}%3FuserId%3D123`],
    ["un `&`", `${CHEMIN}&userId=123&portalId=1000001`],
    ["un chemin", `${CHEMIN}/userId/123`],
    ["un fragment mal encodé", `${CHEMIN}%E0%A4%A`],
  ])("lit le jeton en tête du fragment, quoi que HubSpot y accole : %s", async (_cas, chemin) => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, chemin, "/phasage/depot");

    await choisirFichier(pdf());
    deposer();
    await screen.findByText("Document déposé, analyse lancée");
    expect((corps[0] as FormData).get("jeton")).toBe(JETON);
  });

  it.each([
    ["un jeton plus long que la forme émise", `${CHEMIN}x`],
    ["un jeton de la query string accolée au fragment", `/phasage/depot#jeton=?userId=1&jeton=${JETON}`],
    ["un jeton passé en query string : il ne voyage que dans le fragment", `/phasage/depot?jeton=${JETON}`],
  ])("ne lit pas %s, et ne consomme rien", async (_cas, chemin) => {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, chemin, "/phasage/depot");

    await screen.findByText("Lien de dépôt incomplet");
    expect(appels).toHaveLength(0);
  });

  it("ne tente rien quand l'adresse ne porte pas de jeton", async () => {
    const { appels } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, "/phasage/depot", "/phasage/depot");

    await screen.findByText("Lien de dépôt incomplet");
    expect(screen.queryByRole("button", { name: /Déposer/ })).toBeNull();
    await waitFor(() => {
      expect(appels).toHaveLength(0);
    });
  });
});

describe("nature du document déposé (PHA-08)", () => {
  it("n'envoie rien tant qu'aucune nature n'est choisie, et n'en présélectionne aucune", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf(), null);
    const nature = screen.getByLabelText("Nature du document");
    expect(valeurAffichee(nature)).toBe("Choisir…");
    const bouton = screen.getByRole("button", { name: "Déposer le document" });
    expect(inactif(bouton)).toBe(true);
    deposer();
    expect(corps).toHaveLength(0);

    await choisir(nature, "Bon de commande");
    expect(valeurAffichee(nature)).toBe("Bon de commande");
    expect(inactif(bouton)).toBe(false);
  });

  it("ne propose que les natures que l'étude admet, lues avec le contexte", async () => {
    simulerDepot(() => reponseJson(ANALYSE), null, ["phasage", "PC", "CE"]);
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf(), null);
    const options = await optionsDe(screen.getByLabelText("Nature du document"));

    expect(options).toEqual([
      "Phasage technique",
      "Proposition commerciale",
      "Convention d'étude",
    ]);
  });

  it("ne propose que la convention cadre sur une étude CC, et la joint au dépôt", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE), null, ["CC"]);
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf("cc.pdf"), null);
    const nature = screen.getByLabelText("Nature du document");
    expect(await optionsDe(nature)).toEqual(["Convention cadre"]);
    // L'exemple du contexte est celui d'une CC, sans phase.
    expect(screen.queryByPlaceholderText(/phase/)).toBeNull();

    await choisir(nature, "Convention cadre");
    deposer();
    await screen.findByText("Document déposé, analyse lancée");
    expect((corps[0] as FormData).get("nature")).toBe("CC");
  });

  it("joint la nature choisie au dépôt", async () => {
    const { corps } = simulerDepot(() => reponseJson(ANALYSE));
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf(), "PC");
    deposer();

    await screen.findByText("Document déposé, analyse lancée");
    expect((corps[0] as FormData).get("nature")).toBe("PC");
  });

  it("dit qu'une nature refusée par le serveur a consommé le lien", async () => {
    simulerDepot(() =>
      reponseErreur("validation_error", 422, {
        errors: [
          {
            loc: ["body", "nature"],
            msg: "Un BC ne s'analyse pas sous une CE.",
            type: "nature_non_admise",
          },
        ],
      }),
    );
    rendrePageNue(<DepotPhasagePage />, CHEMIN, "/phasage/depot");

    await choisirFichier(pdf(), "BC");
    deposer();

    await screen.findByText("Nature non admise");
    expect(screen.getByText(/consommé par cette tentative/)).toBeTruthy();
  });
});
