import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CODE_DELAI_DEPASSE, CODE_RESEAU, ErreurApi } from "@etic-insa/auth";
import { ACCEPT_PHASAGE, TAILLE_MAX_PHASAGE_LIBELLE } from "../api/phasage";
import { Button } from "../components/Button";
import { ChampFichier } from "../components/ChampFichier";
import { EtatRequete } from "../components/EtatRequete";
import { ChampContexte } from "../components/phasage/ChampContexte";
import { ChampNature } from "../components/phasage/ChampNature";
import { useFichierPhasage } from "../hooks/useFichierPhasage";
import { useContexteDepot, useDeposerAvecJeton } from "../hooks/usePhasage";
import { refusChamp } from "../lib/erreurs";
import { EXEMPLE_CONTEXTE_DEPOT } from "../lib/phasage";
import type { NatureSource } from "../types/api";

/**
 * AUTH-09 — page de dépôt du phasage technique.
 *
 * ⚠️ SEULE PAGE DU FRONT SANS SESSION. Le lien signé, à usage unique et de
 * courte durée, porte à lui seul l'authentification : elle est montée HORS de
 * l'arbre protégé (voir `router.tsx`), sans `AuthProvider`, et n'appelle donc
 * jamais `GET /auth/me` — un 401 y ramènerait l'utilisateur vers le SSO, qu'il
 * n'a aucune raison de voir ici.
 *
 * Elle n'affiche de l'étude que son CONTEXTE COMMUN (PHA-01), lu à l'ouverture
 * sans consommer le lien, pour pré-remplir le champ — ni son identifiant, ni son
 * titre, ni son numéro — et n'ouvre aucune navigation vers le reste de l'admin.
 * Ce n'est pas une omission d'interface : le backend ne lui sert rien d'autre
 * que ce contexte et l'analyse qu'elle vient d'ouvrir, et le titulaire du lien
 * n'est pas forcément un administrateur.
 *
 * La carte l'ouvre dans une FENÊTRE HubSpot (`openIframeModal`), et la page
 * doit s'y fondre : ni bandeau, ni carte encadrée, ni titre (la fenêtre porte
 * le sien), fond blanc et échelle agrandie (`RacineDepot`). C'est la seule
 * page que nginx laisse afficher en iframe, et sous `app.hubspot.com` seulement
 * (`frontend/nginx.conf`). Fermer la fenêtre rend la main à la carte, qui relit
 * l'état de l'analyse.
 *
 * Le jeton voyage dans le FRAGMENT de l'URL (`/phasage/depot#jeton=…`) : un
 * fragment n'est jamais envoyé au serveur, il n'entre donc dans aucun journal
 * d'accès. La page le lit une fois, puis le retire de l'adresse (remplacement
 * de l'entrée d'historique) : ni l'historique ni une copie de la barre
 * d'adresse ne le gardent.
 *
 * Le jeton est **consommé dès qu'il est présenté**. Un dépôt refusé ensuite ne
 * le rend pas : d'où la distinction, tenue partout dans cet écran, entre un
 * refus PRONONCÉ ICI (le lien reste utilisable) et un refus venu du serveur (le
 * lien est perdu, il faut en redemander un depuis la carte). C'est la principale
 * source de confusion possible de ce parcours.
 */
export function DepotPhasagePage() {
  const { hash, pathname, search } = useLocation();
  const navigate = useNavigate();
  // Lu au premier rendu seulement : une fois retiré de l'adresse, il vit ici.
  const [jeton] = useState(() => jetonDuFragment(hash));

  useEffect(() => {
    if (hash !== "") navigate({ pathname, search, hash: "" }, { replace: true });
  }, [hash, pathname, search, navigate]);

  return (
    <main className="p-1">
      {jeton === "" ? <LienIncomplet /> : <Formulaire jeton={jeton} />}
    </main>
  );
}

/** Jeton en tête du fragment : 43 caractères URL-safe, et rien de cet alphabet juste après.
 *  Contrat avec `_MOTIF_JETON` de `backend/app/auth/jeton_usage_unique.py`. */
const MOTIF_JETON_FRAGMENT = /^jeton=([A-Za-z0-9_-]{43})(?![A-Za-z0-9_-])/;

/** Jeton porté par le fragment `#jeton=…`, ou chaîne vide.
 *
 *  HubSpot accole sa query string (`?userId=…&portalId=…`) au fragment de sa fenêtre, sous
 *  une forme qui a varié (`?`, `%3F`, `&`…) : la page ne la devine pas, elle décode le
 *  fragment (lu brut s'il est mal encodé) et n'en retient que le jeton **en tête**, reconnu à
 *  sa forme. Un `jeton=` venu de cette query n'est jamais lu ; sans jeton lisible, rien n'est
 *  envoyé et le lien n'est pas consommé. */
function jetonDuFragment(hash: string): string {
  const brut = hash.replace(/^#/, "");
  let fragment = brut;
  try {
    fragment = decodeURIComponent(brut);
  } catch {
    // Séquence `%` invalide : le fragment brut se lit tel quel.
  }
  return MOTIF_JETON_FRAGMENT.exec(fragment)?.[1] ?? "";
}

/** Page atteinte sans jeton : aucune requête n'est tentée — il n'y a rien à
 *  présenter au serveur, et un appel à vide n'apprendrait rien à personne. */
function LienIncomplet() {
  return (
    <section>
      <Titre>Lien de dépôt incomplet</Titre>
      <p className="max-w-prose text-sm text-ink">
        Cette page s'ouvre depuis la carte ETIC Docs d'une transaction HubSpot, par un lien
        qui lui est propre. L'adresse utilisée ne porte pas ce lien : elle a sans doute été
        recopiée partiellement, ou enregistrée en favori.
      </p>
      <p className="mt-2 max-w-prose text-sm text-muted">
        Retournez sur la transaction dans HubSpot et rouvrez le dépôt depuis la carte.
      </p>
    </section>
  );
}

/** Le contexte de l'étude est lu d'abord, sans consommer le lien : le champ en part. Pas de
 *  formulaire avant — un champ vide, envoyé, effacerait le contexte de l'étude. */
function Formulaire({ jeton }: { jeton: string }) {
  const lecture = useContexteDepot(jeton);
  // Lien refusé (401) ou droits retirés (403) : réessayer n'y changerait rien, il faut un
  // autre lien. Le reste — réseau, service indisponible — se réessaie.
  if (lecture.error && [401, 403].includes(lecture.error.status)) {
    return <LienRefuse erreur={lecture.error} />;
  }
  return (
    <EtatRequete
      chargement={lecture.isPending}
      erreur={lecture.error}
      onReessayer={() => void lecture.refetch()}
      lignesSquelette={3}
    >
      {lecture.data && (
        <FormulaireDepot
          jeton={jeton}
          contexte={lecture.data.contexte}
          natures={lecture.data.natures}
        />
      )}
    </EtatRequete>
  );
}

function FormulaireDepot({
  jeton,
  contexte,
  natures,
}: {
  jeton: string;
  contexte: string | null;
  natures: readonly NatureSource[];
}) {
  const depot = useDeposerAvecJeton();
  // Son refus est prononcé AVANT l'envoi : le lien n'a pas été présenté, il sert encore.
  const pdf = useFichierPhasage(contexte ?? "");

  if (depot.isSuccess) return <Depose nomFichier={depot.data.fichier} etat={depot.data.etat_libelle} />;

  async function envoyer() {
    const fichier = await pdf.controler();
    if (!fichier) return;
    const formulaire = new FormData();
    formulaire.append("jeton", jeton);
    formulaire.append("fichier", fichier);
    pdf.joindreNature(formulaire);
    // Dans la même requête que le fichier : le lien est consommé dès qu'il est présenté.
    pdf.joindreContexte(formulaire);
    depot.mutate(formulaire);
  }

  return (
    // Sans titre : celui de la fenêtre HubSpot, « Déposer un document à analyser », suffit.
    <section className="space-y-4">
      <p className="max-w-prose text-sm text-ink">
        Le document est rangé dans le dossier de l'étude et analysé pour en extraire ce qu'il dit
        de l'étude : phases, livrables, montants, selon sa nature.
      </p>
      {/* Seules les natures que l'étude admet : une nature refusée consommerait le lien. */}
      <ChampNature
        valeur={pdf.nature}
        onChange={pdf.setNature}
        desactive={depot.isPending}
        admises={natures}
      />
      <ChampFichier
        libelle="Document"
        indice={`Un fichier PDF, de ${TAILLE_MAX_PHASAGE_LIBELLE} au plus.`}
        accept={ACCEPT_PHASAGE}
        desactive={depot.isPending}
        onChoisir={pdf.choisir}
      />
      <ChampContexte
        libelle="Contexte de l'étude (facultatif)"
        valeur={pdf.contexte}
        onChange={pdf.setContexte}
        exemple={EXEMPLE_CONTEXTE_DEPOT}
        desactive={depot.isPending}
      />

      {/* Le lien à usage unique est la seule chose que l'utilisateur risque de
          perdre : le dire AVANT le dépôt vaut mieux que de l'expliquer après. */}
      <p className="max-w-prose text-xs text-muted">
        Ce lien ne sert qu'une fois et n'est valable que peu de temps. Une fois le dépôt
        envoyé, il ne pourra plus servir — même si le fichier est refusé.
      </p>

      {pdf.refus && <RefusLocal message={pdf.refus} />}
      {depot.error && <RefusServeur erreur={depot.error} />}

      <div>
        <Button
          variante="primaire"
          disabled={!pdf.pret}
          occupe={depot.isPending}
          onClick={() => void envoyer()}
        >
          Déposer le document
        </Button>
      </div>
    </section>
  );
}

/** Refus prononcé avant l'envoi : ce qu'il faut corriger, et le rappel que rien
 *  n'est perdu — le lien n'a pas été présenté au serveur. */
function RefusLocal({ message }: { message: string }) {
  return (
    <div role="alert" className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">Fichier non conforme</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
      <p className="mt-2 max-w-prose text-xs text-muted">
        Rien n'a été envoyé : ce lien est toujours valable, choisissez un autre fichier.
      </p>
    </div>
  );
}

/** Conduite à tenir pour chaque refus du serveur, branchée sur `details.raison`.
 *  Le message, lui, est celui que le serveur a rédigé : il n'est pas réécrit ici. */
const CONDUITES: Record<string, { titre: string; conduite: string }> = {
  jeton_depot_expire: {
    titre: "Lien expiré",
    conduite:
      "Un lien de dépôt n'est valable que peu de temps. Fermez cette fenêtre et rouvrez le dépôt depuis la carte pour en obtenir un nouveau.",
  },
  jeton_depot_invalide: {
    titre: "Lien non valide",
    conduite:
      "Ce lien n'est pas reconnu : il a expiré depuis longtemps, ou il a été modifié en le recopiant. Rouvrez le dépôt depuis la carte de la transaction.",
  },
  jeton_depot_illisible: {
    titre: "Lien illisible",
    conduite:
      "L'adresse ne porte pas un lien de dépôt exploitable. Rouvrez le dépôt depuis la carte de la transaction.",
  },
  jeton_depot_deja_utilise: {
    titre: "Lien déjà utilisé",
    conduite:
      "Chaque lien ne sert qu'une fois, y compris lorsque le dépôt qui l'a consommé n'a pas abouti. Demandez-en un nouveau depuis la carte de la transaction.",
  },
  format_non_accepte: {
    titre: "Fichier refusé",
    conduite:
      "Choisissez le PDF du document, puis demandez un nouveau lien depuis la carte de la transaction.",
  },
  contenu_incoherent: {
    titre: "Fichier refusé",
    conduite:
      "Réexportez le document en PDF, puis demandez un nouveau lien depuis la carte de la transaction.",
  },
  fichier_trop_volumineux: {
    titre: "Fichier trop volumineux",
    conduite:
      "Allégez le document, puis demandez un nouveau lien depuis la carte de la transaction.",
  },
  analyse_deja_ouverte: {
    titre: "Une analyse est déjà en cours",
    conduite:
      "Suivez-la depuis la carte ETIC Docs de la transaction : c'est là que s'abandonne une analyse ouverte ou que se reprend une analyse de zéro avec un autre document.",
  },
  type_contrat_sans_phasage: {
    titre: "Étude sans phasage",
    conduite:
      "Cette étude n'attend pas de phasage technique. Vérifiez la transaction sur laquelle le lien a été ouvert.",
  },
  etude_incoherente: {
    titre: "Étude incohérente avec sa transaction",
    conduite:
      "Corrigez la transaction dans HubSpot — la carte ETIC Docs nomme l'écart —, puis demandez un nouveau lien pour redéposer le document.",
  },
};

const CONDUITE_SERVICE_EXTERNE = {
  titre: "Service externe indisponible",
  conduite:
    "Rien n'a été enregistré. Demandez un nouveau lien depuis la carte de la transaction et réessayez dans quelques instants.",
};

const CONDUITE_GENERIQUE = {
  titre: "Dépôt refusé",
  conduite: "Demandez un nouveau lien depuis la carte de la transaction pour réessayer.",
};

function conduite(erreur: unknown): { titre: string; conduite: string; consomme: boolean } {
  if (!(erreur instanceof ErreurApi)) {
    return { ...CONDUITE_GENERIQUE, consomme: true };
  }
  // Le serveur n'a peut-être jamais reçu la requête : affirmer que le lien est
  // perdu serait aussi trompeur que de le dire intact.
  if (erreur.code === CODE_RESEAU || erreur.code === CODE_DELAI_DEPASSE) {
    return {
      titre: "Serveur injoignable",
      conduite:
        "La connexion a échoué. Vérifiez votre réseau : si le dépôt a atteint le serveur, le lien a été consommé et il faut en demander un nouveau depuis la carte.",
      consomme: false,
    };
  }
  // Le contexte est contrôlé AVANT le jeton : son refus laisse le lien intact.
  if (refusChamp(erreur, "contexte") !== null) {
    return {
      titre: "Contexte trop long",
      conduite: "Raccourcissez le contexte, puis redéposez : ce lien est toujours valable.",
      consomme: false,
    };
  }
  // La nature est contrôlée APRÈS le jeton, qui seul dit l'étude : le lien est consommé.
  if (refusChamp(erreur, "nature") !== null) {
    return {
      titre: "Nature non admise",
      conduite:
        "Cette étude n'admet pas ce type de document. Demandez un nouveau lien depuis la carte de la transaction et choisissez une autre nature.",
      consomme: true,
    };
  }
  if (erreur.serviceIndisponible) {
    return { ...CONDUITE_SERVICE_EXTERNE, consomme: true };
  }
  const raison = erreur.details?.["raison"];
  const connue = typeof raison === "string" ? CONDUITES[raison] : undefined;
  return { ...(connue ?? CONDUITE_GENERIQUE), consomme: true };
}

/** Lien refusé dès la lecture du contexte : rien n'a été présenté pour un dépôt, mais le lien
 *  ne servira plus — il est échu, déjà utilisé ou invalide, ou les droits ont été retirés. */
function LienRefuse({ erreur }: { erreur: ErreurApi }) {
  const raison = erreur.details?.["raison"];
  const { titre, conduite: suite } =
    (typeof raison === "string" ? CONDUITES[raison] : undefined) ?? CONDUITE_GENERIQUE;
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">{titre}</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{erreur.message}</p>
      <p className="mt-2 max-w-prose text-sm text-muted">{suite}</p>
    </div>
  );
}

/**
 * Refus venu du serveur. Trois choses, dans cet ordre : ce qui s'est passé (le
 * message du serveur, déjà rédigé), que le lien est perdu, et comment en
 * obtenir un autre.
 */
function RefusServeur({ erreur }: { erreur: unknown }) {
  const { titre, conduite: suite, consomme } = conduite(erreur);
  const message =
    erreur instanceof ErreurApi ? erreur.message : "Le dépôt n'a pas abouti.";

  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">{titre}</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
      {consomme && (
        <p className="mt-2 max-w-prose text-sm text-ink">
          Ce lien de dépôt a été consommé par cette tentative et ne peut plus servir.
        </p>
      )}
      <p className="mt-2 max-w-prose text-sm text-muted">{suite}</p>
    </div>
  );
}

/**
 * Dépôt accepté : le parcours se referme ici.
 *
 * L'analyse tourne en arrière-plan et son état vit sur la carte — cette page
 * n'interroge rien en boucle : elle ne sait plus rien de l'étude une fois le
 * jeton consommé, et son titulaire n'a aucune autre action à y faire.
 */
function Depose({ nomFichier, etat }: { nomFichier: string; etat: string }) {
  return (
    <section>
      <Titre>Document déposé, analyse lancée</Titre>
      <div role="status">
        <p className="max-w-prose text-sm text-ink">
          <span className="font-medium">{nomFichier}</span> a été déposé dans le dossier de
          l'étude. L'analyse a commencé : {etat.toLocaleLowerCase("fr-FR")}.
        </p>
        <p className="mt-2 max-w-prose text-sm text-ink">
          Elle aboutit en général en moins de deux minutes. Fermez cette fenêtre : la carte
          ETIC Docs de la transaction en affiche le suivi, puis l'aperçu à confirmer.
        </p>
      </div>
    </section>
  );
}

/** Titre d'un état qui remplace le formulaire, sous le titre fixe de la fenêtre HubSpot. */
function Titre({ children }: { children: string }) {
  return <h2 className="mb-2 text-base font-semibold text-ink">{children}</h2>;
}
