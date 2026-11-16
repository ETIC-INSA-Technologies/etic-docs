import { useEffect, useState } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { CODE_DELAI_DEPASSE, CODE_RESEAU, ErreurApi } from "@etic-insa/auth";
import {
  Alert,
  AlertDescription,
  AlertTitle,
  EmptyState,
  FileDropZone,
  FormField,
  MessageScreen,
  QueryBoundary,
  SkeletonCard,
  SelectedFile,
  TooltipButton,
} from "@etic-insa/ui";
import { CircleAlertIcon, CircleCheckIcon, Link2OffIcon, TriangleAlertIcon } from "lucide-react";
import { ACCEPTER_PHASAGE, TAILLE_MAX_PHASAGE_OCTETS } from "../api/phasage";
import { ChampContexte } from "../components/phasage/ChampContexte";
import { ChampNature } from "../components/phasage/ChampNature";
import { useFichierPhasage } from "../hooks/useFichierPhasage";
import { useContexteDepot, useDeposerAvecJeton } from "../hooks/usePhasage";
import { refusChamp } from "../lib/erreurs";
import { parcoursAnalyse } from "../lib/phasage";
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
 * le sien), toujours en clair et à l'échelle agrandie (`RacineDepot`). C'est la seule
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

  // Le dépôt fait : celui de cette page, ou celui retenu dans l'onglet pour ce lien.
  const [depose, setDepose] = useState(() => (jeton === "" ? null : depotRetenu(jeton)));

  // L'écran du lien incomplet porte son propre `<main>` (`CenteredScreen`).
  if (jeton === "") return <LienIncomplet />;
  return (
    <main className="p-1">
      {depose ? (
        <Depose nomFichier={depose.fichier} etat={depose.etat} />
      ) : (
        <Formulaire
          jeton={jeton}
          onDepose={(fait) => {
            retenirDepot(jeton, fait);
            setDepose(fait);
          }}
        />
      )}
    </main>
  );
}

/** Dépôt réussi, retenu pour son lien le temps de l'onglet.
 *
 *  HubSpot recrée sa fenêtre, à l'adresse d'origine et donc avec le jeton, quand on la ferme :
 *  la page rouverte relirait le contexte d'un lien déjà consommé, et le serveur le refuserait.
 *  Elle réaffiche plutôt le dépôt fait. Le jeton sert de clé : consommé, il ne vaut plus rien.
 *  Un stockage indisponible (navigation privée, cookies tiers bloqués) n'empêche rien : la page
 *  relit alors le contexte comme avant. */
const PREFIXE_DEPOT_RETENU = "etic-docs:depot-phasage:";

interface DepotRetenu {
  fichier: string;
  etat: string;
}

function depotRetenu(jeton: string): DepotRetenu | null {
  try {
    // Écrite par cette page seule (`retenirDepot`) : sa forme est connue.
    const brut = sessionStorage.getItem(PREFIXE_DEPOT_RETENU + jeton);
    return brut === null ? null : (JSON.parse(brut) as DepotRetenu);
  } catch {
    // Stockage indisponible ou valeur illisible : rien de retenu.
    return null;
  }
}

function retenirDepot(jeton: string, depot: DepotRetenu) {
  try {
    sessionStorage.setItem(PREFIXE_DEPOT_RETENU + jeton, JSON.stringify(depot));
  } catch {
    // Stockage indisponible : la page rouverte relira le contexte, et le refus le dira.
  }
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
 *  présenter au serveur, et un appel à vide n'apprendrait rien à personne. Hors de la fenêtre
 *  HubSpot (adresse recopiée, favori) : un écran comme celui d'une page introuvable. */
function LienIncomplet() {
  return (
    <MessageScreen
      icone={Link2OffIcon}
      titre="Lien de dépôt incomplet"
      description="Cette adresse ne porte pas de lien de dépôt&nbsp;: elle a sans doute été recopiée en partie, ou enregistrée en favori. Rouvrez le dépôt depuis la carte ETIC Docs de la transaction HubSpot."
    />
  );
}

/** Le contexte de l'étude est lu d'abord, sans consommer le lien : le champ en part. Pas de
 *  formulaire avant — un champ vide, envoyé, effacerait le contexte de l'étude. */
function Formulaire({
  jeton,
  onDepose,
}: {
  jeton: string;
  onDepose: (depot: DepotRetenu) => void;
}) {
  const lecture = useContexteDepot(jeton);
  // Lien refusé (401) ou droits retirés (403) : réessayer n'y changerait rien, il faut un
  // autre lien. Le reste — réseau, service indisponible — se réessaie.
  if (lecture.error && [401, 403].includes(lecture.error.status)) {
    return <LienRefuse erreur={lecture.error} />;
  }
  return (
    <QueryBoundary requete={lecture} squelette={<SkeletonCard lignes={4} />}>
      {(donnees) => (
        <FormulaireDepot
          jeton={jeton}
          contexte={donnees.contexte}
          natures={donnees.natures}
          onDepose={onDepose}
        />
      )}
    </QueryBoundary>
  );
}

function FormulaireDepot({
  jeton,
  contexte,
  natures,
  onDepose,
}: {
  jeton: string;
  contexte: string | null;
  natures: readonly NatureSource[];
  onDepose: (depot: DepotRetenu) => void;
}) {
  const depot = useDeposerAvecJeton();
  // Son refus est prononcé AVANT l'envoi : le lien n'a pas été présenté, il sert encore.
  const pdf = useFichierPhasage(contexte ?? "");
  // Une étude qui n'admet pas de phasage est une CC : son analyse ne lit qu'elle (§5.6).
  const parcours = parcoursAnalyse(natures.includes("phasage"));

  async function envoyer() {
    const fichier = await pdf.controler();
    if (!fichier) return;
    const formulaire = new FormData();
    formulaire.append("jeton", jeton);
    formulaire.append("fichier", fichier);
    pdf.joindreNature(formulaire);
    // Dans la même requête que le fichier : le lien est consommé dès qu'il est présenté.
    pdf.joindreContexte(formulaire);
    depot.mutate(formulaire, {
      onSuccess: (analyse) => onDepose({ fichier: analyse.fichier, etat: analyse.etat_libelle }),
    });
  }

  // Un lien consommé par un refus ne sert plus : un nouvel essai serait refusé à coup sûr.
  const verrou =
    depot.error && conduite(depot.error).consomme
      ? "Ce lien a déjà servi\xa0: demandez-en un nouveau depuis la carte de la transaction."
      : pdf.pret
        ? undefined
        : "Choisissez la nature et le PDF du document.";

  return (
    // Sans titre : celui de la fenêtre HubSpot, « Déposer un document à analyser », suffit.
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-4">
        {/* Seules les natures que l'étude admet : une nature refusée consommerait le lien. */}
        <ChampNature
          valeur={pdf.nature}
          onChange={pdf.setNature}
          desactive={depot.isPending}
          admises={natures}
        />
        {/* Le type et la taille sont refusés par la zone, dès le choix : rien ne part. */}
        <FormField libelle="Document">
          {pdf.fichier ? (
            <SelectedFile
              fichier={pdf.fichier}
              desactive={depot.isPending}
              onChanger={() => pdf.choisir(null)}
            />
          ) : (
            <FileDropZone
              accepter={ACCEPTER_PHASAGE}
              tailleMax={TAILLE_MAX_PHASAGE_OCTETS}
              disabled={depot.isPending}
              onChoisir={(fichiers) => pdf.choisir(fichiers[0] ?? null)}
            />
          )}
        </FormField>
        <ChampContexte
          libelle="Contexte de l'étude (facultatif)"
          valeur={pdf.contexte}
          onChange={pdf.setContexte}
          exemple={parcours.exempleContexte}
          desactive={depot.isPending}
        />
      </div>

      {pdf.refus && <RefusLocal message={pdf.refus} />}
      {depot.error && <RefusServeur erreur={depot.error} />}

      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        {/* Le lien à usage unique est la seule chose que l'utilisateur risque de
            perdre : le dire AVANT le dépôt vaut mieux que de l'expliquer après. */}
        <p className="max-w-prose text-xs text-muted-foreground">
          Ce lien ne sert qu'une fois et n'est valable que peu de temps. Une fois le dépôt
          envoyé, il ne pourra plus servir, même si le fichier est refusé.
        </p>
        <TooltipButton
          className="shrink-0 self-end sm:self-auto"
          disabled={verrou !== undefined}
          verrou={verrou}
          enCours={depot.isPending || pdf.enControle}
          onClick={() => void envoyer()}
        >
          Déposer le document
        </TooltipButton>
      </div>
    </div>
  );
}

/** Refus prononcé avant l'envoi (contenu qui n'est pas un PDF) : ce qu'il faut corriger, et
 *  le rappel que rien n'est perdu — le lien n'a pas été présenté au serveur. */
function RefusLocal({ message }: { message: string }) {
  return (
    <Alert variant="warning">
      <TriangleAlertIcon />
      <AlertTitle>Fichier non conforme</AlertTitle>
      <AlertDescription>
        <p>{message}</p>
        <p>Rien n'a été envoyé&nbsp;: ce lien est toujours valable, choisissez un autre fichier.</p>
      </AlertDescription>
    </Alert>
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
      "Ce lien n'est pas reconnu\xa0: il a expiré depuis longtemps, ou il a été modifié en le recopiant. Rouvrez le dépôt depuis la carte de la transaction.",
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
      "Suivez-la depuis la carte ETIC Docs de la transaction\xa0: c'est là que s'abandonne une analyse ouverte ou que se reprend une analyse de zéro avec un autre document.",
  },
  etude_incoherente: {
    titre: "Étude incohérente avec sa transaction",
    conduite:
      "Corrigez la transaction dans HubSpot (la carte ETIC Docs nomme l'écart), puis demandez un nouveau lien pour redéposer le document.",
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
        "La connexion a échoué. Vérifiez votre réseau\xa0: si le dépôt a atteint le serveur, le lien a été consommé et il faut en demander un nouveau depuis la carte.",
      consomme: false,
    };
  }
  // Le contexte est contrôlé AVANT le jeton : son refus laisse le lien intact.
  if (refusChamp(erreur, "contexte") !== null) {
    return {
      titre: "Contexte trop long",
      conduite: "Raccourcissez le contexte, puis redéposez\xa0: ce lien est toujours valable.",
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
  return <AlerteRefus titre={titre} message={erreur.message} suite={suite} />;
}

/** Un refus du serveur : son titre (la conduite), le message du serveur, la perte du lien
 *  s'il a été consommé, et comment en obtenir un autre. */
function AlerteRefus({
  titre,
  message,
  consomme = false,
  suite,
}: {
  titre: string;
  message: string;
  consomme?: boolean;
  suite: string;
}) {
  return (
    <Alert variant="destructive">
      <CircleAlertIcon />
      <AlertTitle>{titre}</AlertTitle>
      <AlertDescription>
        <p>{message}</p>
        {consomme && <p>Ce lien de dépôt a été consommé par cette tentative et ne peut plus servir.</p>}
        <p>{suite}</p>
      </AlertDescription>
    </Alert>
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

  return <AlerteRefus titre={titre} message={message} consomme={consomme} suite={suite} />;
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
    <div role="status">
      <EmptyState
        className="border-0"
        icone={CircleCheckIcon}
        titre="Document déposé, analyse lancée"
        description={
          <div className="flex flex-col gap-2">
            <p>
              <span className="font-medium text-foreground">{nomFichier}</span> est rangé dans
              le dossier de l'étude. L'analyse a commencé : {etat.toLocaleLowerCase("fr-FR")}.
            </p>
            <p>
              Elle aboutit en général en moins de deux minutes. Fermez cette fenêtre : la carte
              ETIC Docs de la transaction en affiche le suivi, puis l'aperçu à confirmer.
            </p>
          </div>
        }
      />
    </div>
  );
}
