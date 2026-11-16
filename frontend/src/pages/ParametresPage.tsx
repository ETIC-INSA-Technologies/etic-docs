import { useMemo, useState } from "react";
import type { ErreurApi } from "@etic-insa/auth";
import {
  Button,
  Disclosure,
  ErrorBanner,
  FormField,
  Input,
  QueryBoundary,
  SaveBar,
  SectionCard,
  SkeletonCard,
  UnsavedChangesDialog,
  useSaveByKey,
} from "@etic-insa/ui";
import {
  ChampAdressePresident,
  ChampCanal,
  ChampCleApi,
  ChampEffort,
  ChampModele,
  ChampNombre,
  type ErreurReglage,
} from "../components/parametres/ChampsReglages";
import { DialogueNouveauParametre } from "../components/parametres/DialogueNouveauParametre";
import {
  ACOMPTE,
  ECO_PARTICIPATION,
  FRAIS_GESTION,
  PRIX_JEH,
  RAPPEL_SIGNATURE,
  RECETTE_FINALE,
  RECETTE_INTERMEDIAIRE,
  REGLAGES_NOMBRE,
  SEUIL_FRAICHEUR,
  TAUX_NORMAL_MAX,
  TAUX_NORMAL_MIN,
  VALIDITE_PROPOSITION,
  VALIDITE_SIGNATURE,
  choixEffort,
  defautNombre,
  defautTexte,
  enVigueur,
  etatAdresse,
  etatCanal,
  etatCleApi,
  etatEffort,
  etatJson,
  etatsIntervalleRetribution,
  ordonnerEnvois,
  valeurInexploitable,
  valeurSaisie,
  etatModele,
  etatNombre,
  nombreAuDefaut,
  saisieAdresse,
  texteEnregistre,
  texteInitialModele,
  texteInitialNombre,
  vautDefaut,
  type EtatReglage,
  type ReglageNombre,
  type SaisieAdresse,
} from "../components/parametres/reglages";
import { useGardeNavigation } from "../hooks/useGardeNavigation";
import {
  useReglagesParametres,
  useEnregistrerParametre,
  useParametres,
} from "../hooks/useParametres";
import { lignesRefus, saisieRefusee } from "../lib/erreurs";
import { retourGeneralMasque } from "../lib/retourDefauts";
import {
  CLE_IA_CLE_API,
  CLE_IA_EFFORT,
  CLE_IA_MODELE,
  CLE_SIGNATURE_ADRESSE_PRESIDENT,
  CLE_SLACK_CANAL_ALERTES,
  formeCanonique,
  secretARessaisir,
} from "../lib/parametres";
import type { Parametre, ReglageParametre } from "../types/api";

/**
 * ADM-04 — Paramètres généraux : un formulaire, rangé par domaine, et un seul enregistrement.
 *
 * Deux niveaux, et c'est voulu :
 *   • les réglages que le code CONSOMME ont leur libellé, leur unité et leur validation
 *     propres : un pourcentage se saisit en %, une clé API ne se relit pas ;
 *   • tout le reste est rendu tel qu'il est stocké, en JSON, et une clé s'y crée à la main —
 *     c'est ce qui rend la page extensible. Ce second niveau, rare, est replié (« Paramètres
 *     avancés »), et s'ouvre de lui-même quand l'une de ses saisies est à corriger.
 *
 * Un réglage du premier groupe n'apparaît PAS dans le second : deux chemins d'écriture pour une
 * même clé, c'est une valeur brute qui contourne sa propre validation — et, pour la clé API, un
 * champ prérempli de l'aperçu que le serveur refuse (422).
 *
 * « Enregistrer » écrit chaque réglage modifié, l'un après l'autre (la clé API avant le modèle,
 * que le fournisseur liste pour elle) ; un refus s'affiche sous son champ.
 */
export function ParametresPage() {
  const parametres = useParametres();
  const reglages = useReglagesParametres();
  const squelette = (
    <>
      <SkeletonCard />
      <SkeletonCard />
    </>
  );
  return (
    <div className="flex flex-col gap-6">
      <QueryBoundary requete={parametres} squelette={squelette}>
        {(liste) => (
          <QueryBoundary requete={reglages} squelette={squelette}>
            {(registre) => <FormulaireParametres parametres={liste} reglages={registre} />}
          </QueryBoundary>
        )}
      </QueryBoundary>
    </div>
  );
}

/** Les clés que la page présente chacune dans son champ ; les autres vont aux paramètres
 *  avancés, en JSON, et ne s'y créent pas (leur champ les règle). */
const CLES_PRESENTEES: readonly string[] = [
  ...REGLAGES_NOMBRE.map((reglage) => reglage.cle),
  CLE_SIGNATURE_ADRESSE_PRESIDENT,
  CLE_SLACK_CANAL_ALERTES,
  CLE_IA_CLE_API,
  CLE_IA_MODELE,
  CLE_IA_EFFORT,
];

/** Un réglage qui a un défaut : le texte qui le rétablit, et si la saisie ou ce qui est
 *  enregistré le valent déjà. Calculé une fois, pour le ↶ du champ comme pour le ↶ général. */
interface Retour {
  cle: string;
  texte: string;
  saisieAuDefaut: boolean;
  enregistreVautDefaut: boolean;
}

function FormulaireParametres({
  parametres,
  reglages,
}: {
  parametres: Parametre[];
  /** Le registre du serveur : défaut, bornes et refus de chaque clé que le code consomme. */
  reglages: ReglageParametre[];
}) {
  // Ce qui est enregistré ne change pas à la frappe : lu une fois par liste reçue.
  const { parCle, registre, autres } = useMemo(
    () => ({
      parCle: new Map(parametres.map((parametre) => [parametre.cle, parametre])),
      registre: new Map(reglages.map((regle) => [regle.cle, regle])),
      // Les autres paramètres, en JSON : leur texte et leur forme comparable. Une clé du
      // registre que la page ne présente pas y reste, pour rester modifiable.
      autres: parametres
        .filter((parametre) => !CLES_PRESENTEES.includes(parametre.cle))
        .map((parametre) => ({
          parametre,
          texte: JSON.stringify(parametre.valeur),
          forme: formeCanonique(parametre.valeur),
        })),
    }),
    [parametres, reglages],
  );
  /** Ce que le registre servi dit d'une clé. Absente (registre d'une autre version du serveur),
   *  une règle neutre : ni défaut ni borne, et le serveur juge seul. */
  const regle = (cle: string): ReglageParametre =>
    registre.get(cle) ?? {
      cle,
      defaut: null,
      refus: "Valeur refusée par le serveur.",
      bornes: {},
      entier: false,
    };

  /* -- Saisie : seulement ce qui a été touché, le reste se lit dans la liste ---------------- */
  const [textes, setTextes] = useState<Record<string, string>>({});
  const [adresse, setAdresse] = useState<SaisieAdresse | null>(null);
  const { refus, panne, enCours, enregistre, enregistrer: envoyer, ...suivi } =
    useSaveByKey<ErreurApi>();
  const [creationOuverte, setCreationOuverte] = useState(false);
  const [avanceOuvert, setAvanceOuvert] = useState(false);
  const enregistrement = useEnregistrerParametre();

  // Ce qui est à l'écran : la saisie, ou à défaut le texte de la valeur enregistrée.
  const texte = (cle: string, enregistreLu: string) => textes[cle] ?? enregistreLu;
  const lu = (cle: string) => parCle.get(cle);
  // Une valeur enregistrée inexploitable (hors de l'API) laisse le champ vide — son indice le
  // dit : reprise dans le champ, elle passerait pour une saisie à corriger et bloquerait
  // l'enregistrement de toute la page.
  const defautDe = (reglage: ReglageNombre) => defautNombre(regle(reglage.cle));
  const modeleDefaut = defautTexte(regle(CLE_IA_MODELE));
  const effortDefaut = defautTexte(regle(CLE_IA_EFFORT));
  // La valeur qui s'applique : l'enregistrée, sinon le défaut du serveur.
  const vigueur = (cle: string) => enVigueur(lu(cle), regle(cle).defaut);
  const texteNombre = (reglage: ReglageNombre) =>
    texte(reglage.cle, texteInitialNombre(reglage, regle(reglage.cle), vigueur(reglage.cle)));
  const cleApiEnregistree = lu(CLE_IA_CLE_API);
  const cleLisible =
    cleApiEnregistree !== undefined && !secretARessaisir(cleApiEnregistree.valeur);
  const adresseCourante = adresse ?? saisieAdresse(lu(CLE_SIGNATURE_ADRESSE_PRESIDENT));
  const canal = texte(CLE_SLACK_CANAL_ALERTES, texteEnregistre(lu(CLE_SLACK_CANAL_ALERTES)));
  const cleApi = texte(CLE_IA_CLE_API, "");
  const modele = texte(CLE_IA_MODELE, texteInitialModele(vigueur(CLE_IA_MODELE)));
  const effort = texte(CLE_IA_EFFORT, choixEffort(lu(CLE_IA_EFFORT), effortDefaut));

  // Dans l'ordre d'écriture : la clé API avant le modèle.
  const etats = new Map<string, EtatReglage>([
    ...REGLAGES_NOMBRE.map(
      (reglage) =>
        [
          reglage.cle,
          etatNombre(reglage, regle(reglage.cle), texteNombre(reglage), vigueur(reglage.cle)),
        ] as const,
    ),
    [
      CLE_SIGNATURE_ADRESSE_PRESIDENT,
      etatAdresse(
        adresseCourante,
        lu(CLE_SIGNATURE_ADRESSE_PRESIDENT),
        regle(CLE_SIGNATURE_ADRESSE_PRESIDENT).refus,
      ),
    ],
    [
      CLE_SLACK_CANAL_ALERTES,
      etatCanal(canal, lu(CLE_SLACK_CANAL_ALERTES), regle(CLE_SLACK_CANAL_ALERTES).refus),
    ],
    [CLE_IA_CLE_API, etatCleApi(cleApi, regle(CLE_IA_CLE_API).refus)],
    [CLE_IA_MODELE, etatModele(modele, vigueur(CLE_IA_MODELE), regle(CLE_IA_MODELE).refus)],
    [CLE_IA_EFFORT, etatEffort(effort, lu(CLE_IA_EFFORT), effortDefaut)],
    ...autres.map(
      ({ parametre: { cle }, texte: enregistre, forme }) =>
        [cle, etatJson(cle, forme, texte(cle, enregistre))] as const,
    ),
  ]);
  // Les deux bornes du taux normal se jugent ensemble, comme le serveur les jugera : la saisie,
  // sinon la valeur qu'il applique — l'enregistrée si elle est admise, sinon le défaut.
  const appliquee = (reglage: ReglageNombre) => {
    const enPlace = vigueur(reglage.cle);
    return valeurInexploitable(regle(reglage.cle), enPlace) ? defautDe(reglage) : (enPlace as number);
  };
  const aLEcran = (reglage: ReglageNombre) =>
    valeurSaisie(reglage, texteNombre(reglage)) ?? appliquee(reglage);
  const intervalle = etatsIntervalleRetribution(
    etats.get(TAUX_NORMAL_MIN.cle)!,
    etats.get(TAUX_NORMAL_MAX.cle)!,
    aLEcran(TAUX_NORMAL_MIN),
    aLEcran(TAUX_NORMAL_MAX),
  );
  etats.set(TAUX_NORMAL_MIN.cle, intervalle.basse);
  etats.set(TAUX_NORMAL_MAX.cle, intervalle.haute);
  const liste = [...etats.values()];
  const modifie = liste.some((etat) => etat.erreur !== null || etat.envoi !== null);
  const aCorriger = liste.some((etat) => etat.erreur !== null);
  const envois = ordonnerEnvois(
    liste.flatMap((etat) => (etat.envoi ? [etat.envoi] : [])),
    appliquee(TAUX_NORMAL_MAX),
  );
  // Une saisie à corriger, ou refusée, ne reste pas repliée : elle bloquerait l'enregistrement
  // sans se montrer.
  const avanceAVoir = autres.some(({ parametre }) => erreur(parametre.cle) !== null);

  /** La saisie fautive d'abord (tant qu'elle l'est, rien n'est parti), puis le refus du serveur. */
  function erreur(cle: string): ErreurReglage {
    const local = etats.get(cle)?.erreur ?? null;
    if (local !== null) return local;
    const refuse = refus[cle];
    return refuse ? lignesRefus(refuse) : null;
  }

  function changer(cle: string, valeur: string) {
    suivi.saisieChangee(cle);
    setTextes((avant) => ({ ...avant, [cle]: valeur }));
  }

  async function enregistrer() {
    if (envois.length === 0 || aCorriger || enCours) return;
    await envoyer(
      envois,
      async (envoi) => {
        await enregistrement.mutateAsync(envoi);
        // Rien ne reste à l'écran de la clé qui vient d'être envoyée.
        if (envoi.cle === CLE_IA_CLE_API) setTextes((avant) => ({ ...avant, [CLE_IA_CLE_API]: "" }));
      },
      (erreur) => (saisieRefusee(erreur) ? erreur : null),
    );
  }

  function annuler() {
    setTextes({});
    setAdresse(null);
    suivi.oublierTout();
  }

  /* -- Retour aux valeurs par défaut : il remplit le formulaire, rien ne part sans Enregistrer -- */
  const retour = (cle: string, texteDefaut: string, saisieAuDefaut: boolean): Retour => ({
    cle,
    texte: texteDefaut,
    saisieAuDefaut,
    enregistreVautDefaut: vautDefaut(vigueur(cle), regle(cle).defaut),
  });
  const retours = new Map<string, Retour>();
  for (const reglage of REGLAGES_NOMBRE) {
    const defaut = defautDe(reglage);
    if (defaut === null) continue;
    const auDefaut = nombreAuDefaut(reglage, texteNombre(reglage), defaut);
    retours.set(reglage.cle, retour(reglage.cle, reglage.depuis(defaut), auDefaut));
  }
  if (modeleDefaut !== null) {
    retours.set(CLE_IA_MODELE, retour(CLE_IA_MODELE, modeleDefaut, modele.trim() === modeleDefaut));
  }
  if (effortDefaut !== null) {
    retours.set(CLE_IA_EFFORT, retour(CLE_IA_EFFORT, effortDefaut, effort === effortDefaut));
  }
  const auDefaut = (cle: string) => retours.get(cle)?.saisieAuDefaut ?? true;
  const retourGeneralCache = retourGeneralMasque(
    [...retours.values()],
    (r) => r.saisieAuDefaut,
    (r) => r.enregistreVautDefaut,
  );

  function toutRetablir() {
    // Seulement ce qui s'en écarte : un champ déjà au défaut garde son refus éventuel.
    for (const { cle, texte: texteDefaut, saisieAuDefaut } of retours.values()) {
      if (!saisieAuDefaut) changer(cle, texteDefaut);
    }
  }

  /* -- Une saisie n'est jamais perdue sans qu'on l'ait voulu --------------------------------- */
  const blocage = useGardeNavigation(modifie);

  const nombre = (reglage: ReglageNombre) => (
    <ChampNombre
      reglage={reglage}
      regle={regle(reglage.cle)}
      texte={texteNombre(reglage)}
      parametre={lu(reglage.cle)}
      auDefaut={auDefaut(reglage.cle)}
      erreur={erreur(reglage.cle)}
      onChange={(valeur) => changer(reglage.cle, valeur)}
    />
  );

  return (
    <>
      <form
        className="flex flex-col gap-6"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          void enregistrer();
        }}
      >
        <fieldset disabled={enCours} className="contents">
          <SectionCard
            titre="Montants par défaut"
            description="Pour une étude dont la carte, la transaction ou le phasage ne les donnent pas."
          >
            <div className="grid gap-5 sm:grid-cols-3">
              {nombre(PRIX_JEH)}
              {nombre(FRAIS_GESTION)}
              {nombre(ECO_PARTICIPATION)}
            </div>
          </SectionCard>

          <SectionCard titre="Documents générés">
            <div className="grid gap-5 sm:grid-cols-2">
              {nombre(ACOMPTE)}
              {nombre(VALIDITE_PROPOSITION)}
              {nombre(RECETTE_INTERMEDIAIRE)}
              {nombre(RECETTE_FINALE)}
            </div>
          </SectionCard>

          <SectionCard
            titre="Rétribution des intervenants"
            description="Hors de cet intervalle, la fenêtre de rétribution signale un taux inhabituel, sans le refuser."
          >
            <div className="grid gap-5 sm:grid-cols-2">
              {nombre(TAUX_NORMAL_MIN)}
              {nombre(TAUX_NORMAL_MAX)}
            </div>
          </SectionCard>

          <SectionCard titre="Signature électronique">
            <div className="grid gap-5 sm:grid-cols-2">
              {nombre(VALIDITE_SIGNATURE)}
              {nombre(RAPPEL_SIGNATURE)}
              <ChampAdressePresident
                saisie={adresseCourante}
                parametre={lu(CLE_SIGNATURE_ADRESSE_PRESIDENT)}
                erreur={erreur(CLE_SIGNATURE_ADRESSE_PRESIDENT)}
                onChange={(suivante) => {
                  suivi.saisieChangee(CLE_SIGNATURE_ADRESSE_PRESIDENT);
                  setAdresse(suivante);
                }}
              />
            </div>
          </SectionCard>

          <SectionCard titre="Analyse des documents">
            <div className="grid gap-5 sm:grid-cols-2">
              <div className="sm:col-span-2">
                <ChampCleApi
                  texte={cleApi}
                  parametre={lu(CLE_IA_CLE_API)}
                  erreur={erreur(CLE_IA_CLE_API)}
                  onChange={(valeur) => changer(CLE_IA_CLE_API, valeur)}
                />
              </div>
              <ChampModele
                texte={modele}
                parametre={lu(CLE_IA_MODELE)}
                defaut={modeleDefaut}
                auDefaut={auDefaut(CLE_IA_MODELE)}
                cleLisible={cleLisible}
                erreur={erreur(CLE_IA_MODELE)}
                onChange={(valeur) => changer(CLE_IA_MODELE, valeur)}
              />
              <ChampEffort
                choix={effort}
                parametre={lu(CLE_IA_EFFORT)}
                defaut={effortDefaut}
                auDefaut={auDefaut(CLE_IA_EFFORT)}
                erreur={erreur(CLE_IA_EFFORT)}
                onChange={(valeur) => changer(CLE_IA_EFFORT, valeur)}
              />
            </div>
          </SectionCard>

          {/* Deux cartes d'un champ chacune : côte à côte, plutôt que deux demi-lignes vides. */}
          <div className="grid gap-6 lg:grid-cols-2">
            <SectionCard
              titre="Slack"
              description="Erreurs à corriger&nbsp;: accès refusé par un service, crédits de signature épuisés, notification non postée."
            >
              <ChampCanal
                texte={canal}
                erreur={erreur(CLE_SLACK_CANAL_ALERTES)}
                onChange={(valeur) => changer(CLE_SLACK_CANAL_ALERTES, valeur)}
              />
            </SectionCard>
            <SectionCard titre="Synchronisation avec HubSpot">{nombre(SEUIL_FRAICHEUR)}</SectionCard>
          </div>

          <Disclosure
            variante="carte"
            titre="Paramètres avancés"
            compteur={autres.length > 0 ? autres.length : undefined}
            ouvert={avanceOuvert || avanceAVoir}
            onOuvertChange={setAvanceOuvert}
          >
            <div className="flex flex-col gap-4 py-2">
              {autres.length === 0 ? (
                // Sans clé en base, chaque traitement applique sa valeur par défaut. Rien ne
                // vient du fichier .env.
                <p className="text-sm text-muted-foreground">
                  Aucun autre paramètre enregistré. Tant qu'une clé n'est pas enregistrée, sa
                  valeur par défaut s'applique.
                </p>
              ) : (
                <div className="grid gap-5 sm:grid-cols-2">
                  {autres.map(({ parametre: { cle }, texte: enregistre }) => (
                    <FormField key={cle} libelle={cle} erreur={erreur(cle)}>
                      <Input
                        value={texte(cle, enregistre)}
                        spellCheck={false}
                        autoComplete="off"
                        onChange={(e) => changer(cle, e.target.value)}
                      />
                    </FormField>
                  ))}
                </div>
              )}
              <Button
                type="button"
                variant="outline"
                className="self-end"
                onClick={() => setCreationOuverte(true)}
              >
                Nouveau paramètre
              </Button>
            </div>
          </Disclosure>
        </fieldset>

        <ErrorBanner erreur={panne} />
        <SaveBar
          collante
          // Au repos, la barre ne reste que pour offrir le ↶ général.
          masqueeAuRepos
          modifie={modifie}
          enCours={enCours}
          desactive={envois.length === 0 || aCorriger}
          enregistre={enregistre}
          onAnnuler={modifie ? annuler : undefined}
          retablirDefauts={{ onRetablir: toutRetablir, masque: retourGeneralCache }}
        />
      </form>

      <DialogueNouveauParametre
        ouvert={creationOuverte}
        onOuvertChange={setCreationOuverte}
        clesExistantes={parametres.map((parametre) => parametre.cle)}
        clesPresentees={CLES_PRESENTEES}
      />

      <UnsavedChangesDialog
        blocage={blocage}
        description="Des paramètres ont été modifiés et ne sont pas enregistrés. Si vous quittez la page, la saisie sera perdue."
      />
    </>
  );
}
