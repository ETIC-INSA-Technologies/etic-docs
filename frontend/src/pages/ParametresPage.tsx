import { useId, useState } from "react";
import { ErreurApi } from "@etic-insa/auth";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { EmptyState } from "../components/EmptyState";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select } from "../components/Field";
import { Modal } from "../components/Modal";
import { PageHeader } from "../components/PageHeader";
import { Table, Td, Th, Tr } from "../components/Table";
import { useBlocageNavigation } from "../hooks/useBlocageNavigation";
import { SaisiesContext, useSaisieSignalee, useSaisies } from "../hooks/useSaisies";
import {
  useCreerParametre,
  useEnregistrerParametre,
  useModelesIa,
  useParametres,
} from "../hooks/useParametres";
import { erreursChamps } from "../lib/erreurs";
import {
  CLES_REGLAGES,
  CLE_DELAI_VALIDITE_PROPOSITION,
  CLE_DUREE_RECETTE_FINALE,
  CLE_DUREE_RECETTE_INTERMEDIAIRE,
  CLE_IA_CLE_API,
  CLE_IA_EFFORT,
  CLE_IA_MODELE,
  CLE_POURCENTAGE_ACOMPTE,
  CLE_POURCENTAGE_ECO_PARTICIPATION,
  CLE_POURCENTAGE_FRAIS_GESTION,
  CLE_PRIX_JEH_DEFAUT,
  CLE_SIGNATURE_ADRESSE_PRESIDENT,
  CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS,
  CLE_SIGNATURE_VALIDITE_JOURS,
  CLE_SLACK_CANAL_ALERTES,
  SIGNATURE_RAPPEL_MAX_JOURS,
  SIGNATURE_VALIDITE_MAX_JOURS,
  canalSlackValide,
  signatureRappelValide,
  signatureValiditeValide,
  DELAI_VALIDITE_MAX_JOURS,
  PRIX_JEH_MAXIMUM,
  type AdressePresident,
  adressePresidentDepuisValeur,
  emailValide,
  EFFORTS_IA,
  EFFORT_IA_DEFAUT,
  DUREE_RECETTE_MAX_SEMAINES,
  LONGUEUR_MAX_CLE_API,
  LONGUEUR_MAX_CLE_PARAMETRE,
  analyserNombre,
  apercuSecret,
  arrondiAuCentieme,
  cleApiValide,
  cleParametreValide,
  delaiValiditeValide,
  dureeRecetteValide,
  formeCanonique,
  modeleIaValide,
  nombreAuCentieme,
  pourcentageAcompteValide,
  pourcentageValide,
  prixJehValide,
  secretARessaisir,
} from "../lib/parametres";
import type { Parametre } from "../types/api";

/** Chaque réglage dit à la page s'il porte une saisie non enregistrée : la page retient alors
 *  la navigation. */
function useSignalerModification(modifie: boolean) {
  useSaisieSignalee(useId(), modifie);
}

/**
 * ADM-04 — Paramètres applicatifs persistés, page volontairement extensible.
 *
 * Deux niveaux, et c'est voulu :
 *   • les réglages que le code CONSOMME (frais par défaut, clé API et modèle
 *     du fournisseur d'IA) ont leur libellé, leur unité et leur validation
 *     propres : un pourcentage se saisit en %, une clé API ne se relit pas ;
 *   • tout le reste est rendu tel qu'il est stocké, sans liste codée en dur, et
 *     une clé s'y crée à la main — c'est ce qui rend la page extensible.
 *
 * Un réglage du premier groupe n'apparaît PAS dans le tableau : deux chemins
 * d'écriture pour une même clé, c'est une valeur brute qui contourne sa propre
 * validation — et, pour la clé API, un champ prérempli de l'aperçu que le
 * serveur refuse (422).
 *
 * Comme le reste de l'admin, la page est réservée à `eticdocs.manage` par le
 * routeur — il n'en existe aucune variante en lecture.
 */
export function ParametresPage() {
  const parametres = useParametres();
  const [creationOuverte, setCreationOuverte] = useState(false);
  const saisies = useSaisies();

  useBlocageNavigation(
    saisies.enCours,
    "Un réglage a été modifié et n'est pas enregistré. Quitter cette page perdra la saisie.",
  );

  const tous = parametres.data ?? [];
  const parCle = new Map(tous.map((parametre) => [parametre.cle, parametre]));
  const autres = tous.filter((parametre) => !CLES_REGLAGES.includes(parametre.cle));

  return (
    <SaisiesContext.Provider value={saisies.signaler}>
      <PageHeader
        titre="Paramètres généraux"
        description="Valeurs de configuration modifiables par un administrateur."
        actions={
          // Dans l'en-tête et non dans le tableau : c'est quand la table est
          // vide que la création sert le plus.
          <Button variante="primaire" onClick={() => setCreationOuverte(true)}>
            Nouveau paramètre
          </Button>
        }
      />

      {/* `vide` est faux par construction : les réglages ci-dessous s'affichent
          même quand aucune clé n'est enregistrée — c'est là qu'on vient les
          régler pour la première fois. L'état vide est celui du seul tableau. */}
      <EtatRequete
        chargement={parametres.isPending}
        erreur={parametres.error}
        vide={false}
        onReessayer={() => void parametres.refetch()}
        titreVide="Aucun paramètre enregistré"
        lignesSquelette={8}
      >
        <div className="grid gap-4">
          <Card>
            <CardHeader
              titre="Frais par défaut"
              description="Part du montant total de l'étude, frais compris. S'applique à chaque import du phasage aux frais qui n'ont pas de règle fixée dans la carte et que la transaction HubSpot ne porte pas."
            />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <ReglageNombre
                cle={CLE_POURCENTAGE_FRAIS_GESTION}
                libelle="Frais de gestion"
                usuel={15}
                parametre={parCle.get(CLE_POURCENTAGE_FRAIS_GESTION)}
                config={REGLAGE_POURCENTAGE}
              />
              <ReglageNombre
                cle={CLE_POURCENTAGE_ECO_PARTICIPATION}
                libelle="Éco-participation"
                usuel={3}
                parametre={parCle.get(CLE_POURCENTAGE_ECO_PARTICIPATION)}
                config={REGLAGE_POURCENTAGE}
              />
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              titre="Prix du JEH par défaut"
              description="Prix d'une phase dont le phasage technique ne donne pas le prix du JEH. L'analyse du phasage dit quelles phases l'ont reçu ; le commercial peut le corriger phase par phase."
            />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <ReglageNombre
                cle={CLE_PRIX_JEH_DEFAUT}
                libelle="Prix du JEH"
                usuel={450}
                parametre={parCle.get(CLE_PRIX_JEH_DEFAUT)}
                config={REGLAGE_PRIX_JEH}
              />
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              titre="Génération des documents"
              description="Acompte proposé pour une proposition commerciale, une convention d'étude ou un bon de commande, en part du montant total hors taxe, durée de la recette d'un livrable intermédiaire et du livrable final, et durée de validité d'une proposition commerciale."
            />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <ReglageNombre
                cle={CLE_POURCENTAGE_ACOMPTE}
                libelle="Acompte"
                usuel={30}
                parametre={parCle.get(CLE_POURCENTAGE_ACOMPTE)}
                config={REGLAGE_ACOMPTE}
              />
              <ReglageNombre
                cle={CLE_DUREE_RECETTE_INTERMEDIAIRE}
                libelle="Recette d'un livrable intermédiaire"
                usuel={1}
                parametre={parCle.get(CLE_DUREE_RECETTE_INTERMEDIAIRE)}
                config={REGLAGE_DUREE_RECETTE}
              />
              <ReglageNombre
                cle={CLE_DUREE_RECETTE_FINALE}
                libelle="Recette du livrable final"
                usuel={2}
                parametre={parCle.get(CLE_DUREE_RECETTE_FINALE)}
                config={REGLAGE_DUREE_RECETTE}
              />
              <ReglageNombre
                cle={CLE_DELAI_VALIDITE_PROPOSITION}
                libelle="Validité d'une proposition"
                usuel={30}
                parametre={parCle.get(CLE_DELAI_VALIDITE_PROPOSITION)}
                config={REGLAGE_DELAI_VALIDITE}
              />
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              titre="Signature électronique"
              description="Le président signe en premier chaque document envoyé en signature. Durée d'une demande et rappel avant son expiration."
            />
            <CardBody className="grid gap-4 sm:grid-cols-2">
              <ReglageAdressePresident parametre={parCle.get(CLE_SIGNATURE_ADRESSE_PRESIDENT)} />
              <ReglageNombre
                cle={CLE_SIGNATURE_VALIDITE_JOURS}
                libelle="Validité d'une demande de signature"
                usuel={30}
                parametre={parCle.get(CLE_SIGNATURE_VALIDITE_JOURS)}
                config={REGLAGE_SIGNATURE_VALIDITE}
              />
              <ReglageNombre
                cle={CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS}
                libelle="Rappel avant expiration"
                usuel={5}
                parametre={parCle.get(CLE_SIGNATURE_RAPPEL_EXPIRATION_JOURS)}
                config={REGLAGE_SIGNATURE_RAPPEL}
              />
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              titre="Slack"
              description="Canal où ETIC Docs signale les erreurs à corriger : accès refusé par un service, crédits de signature épuisés, dossier de signature bloqué, notification non postée. Vide : aucune alerte."
            />
            <CardBody>
              <ReglageCanalAlertes parametre={parCle.get(CLE_SLACK_CANAL_ALERTES)} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              titre="Analyse du phasage"
              description="Clé, modèle et effort de Claude pour lire le phasage technique déposé."
            />
            <CardBody className="grid gap-5">
              <ReglageCleApi parametre={parCle.get(CLE_IA_CLE_API)} />
              <ReglageModele parametre={parCle.get(CLE_IA_MODELE)} />
              <ReglageEffort parametre={parCle.get(CLE_IA_EFFORT)} />
            </CardBody>
          </Card>

          <Card>
            <CardHeader
              titre="Autres paramètres"
              description="Valeurs enregistrées telles quelles, en JSON."
            />
            {autres.length === 0 ? (
              <CardBody>
                <EmptyState
                  titre="Aucun autre paramètre enregistré"
                  // Sans clé en base, chaque traitement applique sa valeur par défaut
                  // (le seuil de fraîcheur retombe par exemple sur 24 h). Rien ne
                  // vient du fichier .env.
                  description="Tant qu'une clé n'est pas enregistrée, sa valeur par défaut s'applique."
                />
              </CardBody>
            ) : (
              <Table>
                <thead>
                  <tr>
                    <Th>Clé</Th>
                    <Th>Valeur (JSON)</Th>
                    <Th />
                  </tr>
                </thead>
                <tbody>
                  {autres.map((parametre) => (
                    <LigneParametre key={parametre.cle} parametre={parametre} />
                  ))}
                </tbody>
              </Table>
            )}
          </Card>
        </div>
      </EtatRequete>

      {creationOuverte && (
        <ModaleParametre
          clesExistantes={tous.map((parametre) => parametre.cle)}
          onFermer={() => setCreationOuverte(false)}
        />
      )}
    </SaisiesContext.Provider>
  );
}

/**
 * Pourcentage par défaut de frais de gestion ou d'éco-participation (§5.4.4), en
 * % du montant total de l'étude, frais compris.
 *
 * Décision du 2026-10-04 : les frais tournent autour de 15 % et 3 % du prix de
 * l'étude. Le JSON d'étude porte des montants en euros, que le serveur calcule
 * depuis ce pourcentage quand ni la carte ni la transaction n'en fixent un.
 *
 * Un champ vidé n'efface rien : « Enregistrer » reste inactif. La suppression
 * d'une clé n'existe pas au contrat, et le serveur se replierait alors en
 * silence sur 15 % et 3 %.
 */
interface ConfigNombre {
  unite: string;
  inputMode: "decimal" | "numeric";
  /** Marge droite du champ, pour que la saisie ne passe pas sous l'unité. */
  classeSaisie: string;
  analyser: (texte: string) => number | null;
  valide: (nombre: number) => boolean;
  /** Valeur envoyée au serveur. */
  arrondir: (nombre: number) => number;
  /** Texte initial du champ pour la valeur enregistrée. */
  depuis: (valeur: unknown) => string;
  /** Une valeur enregistrée que le serveur ignore : le champ doit le dire. */
  inexploitable: (valeur: unknown) => boolean;
  indiceInexploitable: string;
  messageNonNombre: string;
  messageHorsBornes: string;
  libelleEnregistrer: (libelle: string) => string;
}

function ReglageNombre({
  cle,
  libelle,
  usuel,
  parametre,
  config,
}: {
  cle: string;
  libelle: string;
  /** Repli du serveur quand la clé n'est pas réglée (`POURCENTAGE_*_DEFAUT`). */
  usuel: number;
  parametre: Parametre | undefined;
  config: ConfigNombre;
}) {
  const enregistrement = useEnregistrerParametre();
  const [texte, setTexte] = useState(() => config.depuis(parametre?.valeur));

  const saisie = texte.trim();
  const nombre = config.analyser(texte);
  const admis = nombre !== null && config.valide(nombre);

  let erreurLocale: string | null = null;
  if (saisie !== "" && nombre === null) {
    erreurLocale = config.messageNonNombre;
  } else if (nombre !== null && !admis) {
    erreurLocale = config.messageHorsBornes;
  }

  const valeur = admis ? config.arrondir(nombre) : null;
  const modifie = valeur !== null && formeCanonique(valeur) !== formeCanonique(parametre?.valeur);
  useSignalerModification(modifie || erreurLocale !== null);

  // Une valeur enregistrée inexploitable laisserait le champ vide : le dire,
  // plutôt que de faire croire à un réglage absent. Le serveur refuse cette
  // écriture ; il n'en subsiste qu'une posée hors de l'API, qu'il ignore.
  const valeurInexploitable = parametre !== undefined && config.inexploitable(parametre.valeur);

  return (
    <div>
      <Field libelle={libelle} indice={valeurInexploitable ? config.indiceInexploitable : undefined}>
        {(id) => (
          <div className="flex items-center gap-2">
            <div className="relative min-w-0 flex-1">
              <Input
                id={id}
                value={texte}
                inputMode={config.inputMode}
                autoComplete="off"
                placeholder={String(usuel)}
                aria-invalid={erreurLocale !== null || undefined}
                aria-describedby={`${id}-unite`}
                className={config.classeSaisie}
                onChange={(e) => setTexte(e.target.value)}
              />
              <span
                id={`${id}-unite`}
                className="pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm text-muted"
              >
                {config.unite}
              </span>
            </div>
            <Button
              taille="sm"
              variante="primaire"
              aria-label={config.libelleEnregistrer(libelle)}
              disabled={!modifie}
              occupe={enregistrement.isPending}
              onClick={() => enregistrement.mutate({ cle, valeur })}
            >
              Enregistrer
            </Button>
          </div>
        )}
      </Field>
      <MessageReglage erreurLocale={erreurLocale} erreurServeur={enregistrement.error} />
    </div>
  );
}

const REGLAGE_POURCENTAGE: ConfigNombre = {
  unite: "%",
  inputMode: "decimal",
  classeSaisie: "pr-8",
  analyser: (texte) => analyserNombre(texte, true),
  valide: pourcentageValide,
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  inexploitable: (valeur) => typeof valeur !== "number",
  indiceInexploitable:
    "La valeur enregistrée n'est pas un pourcentage : elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: "Ce pourcentage s'écrit en chiffres : 15 pour 15 %.",
  // Même refus que le serveur : négatif, il allégerait le devis ; 100 % n'a pas de sens.
  messageHorsBornes: "Ce pourcentage se règle de 0 à moins de 100 : 15 pour 15 %.",
  libelleEnregistrer: (libelle) => `Enregistrer le pourcentage « ${libelle} »`,
};

/** L'acompte par défaut : de 1 % à 99 %, au centième. */
const REGLAGE_ACOMPTE: ConfigNombre = {
  ...REGLAGE_POURCENTAGE,
  valide: pourcentageAcompteValide,
  inexploitable: (valeur) => !(typeof valeur === "number" && pourcentageAcompteValide(valeur)),
  messageHorsBornes: "De 1 % à 99 %, au centième.",
};

/**
 * Prix du JEH par défaut, en euros au centime (PHA-04) : de plus de 0 à
 * `PRIX_JEH_MAXIMUM`. Même conduite que les pourcentages : un champ vidé
 * n'efface rien, le serveur se replie sur 450 €.
 */
const REGLAGE_PRIX_JEH: ConfigNombre = {
  unite: "€",
  inputMode: "decimal",
  classeSaisie: "pr-8",
  analyser: (texte) => analyserNombre(texte.replace(/€\s*$/, "")),
  valide: prixJehValide,
  arrondir: arrondiAuCentieme,
  depuis: nombreAuCentieme,
  inexploitable: (valeur) => !(typeof valeur === "number" && prixJehValide(valeur)),
  indiceInexploitable:
    "La valeur enregistrée n'est pas un prix admis : elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: "Le prix du JEH s'écrit en chiffres : 450 pour 450 €.",
  messageHorsBornes: `Le prix du JEH va de plus de 0 à ${PRIX_JEH_MAXIMUM} €, au centime.`,
  libelleEnregistrer: () => "Enregistrer le prix du JEH par défaut",
};

/**
 * Durée de la recette d'un livrable, en semaines entières : l'échéancier la
 * dessine après chaque phase qui livre. Même conduite que les pourcentages :
 * un champ vidé n'efface rien, le serveur se replie sur 2 semaines.
 */
const REGLAGE_DUREE_RECETTE: ConfigNombre = {
  unite: "semaines",
  inputMode: "numeric",
  classeSaisie: "pr-20",
  analyser: (texte) => analyserNombre(texte),
  valide: dureeRecetteValide,
  arrondir: (nombre) => nombre,
  depuis: (valeur) => (typeof valeur === "number" ? String(valeur) : ""),
  inexploitable: (valeur) => !(typeof valeur === "number" && dureeRecetteValide(valeur)),
  indiceInexploitable:
    "La valeur enregistrée n'est pas une durée admise : elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: `La durée de recette est un nombre entier de semaines, de 1 à ${DUREE_RECETTE_MAX_SEMAINES}.`,
  messageHorsBornes: `La durée de recette est un nombre entier de semaines, de 1 à ${DUREE_RECETTE_MAX_SEMAINES}.`,
  libelleEnregistrer: (libelle) => `Enregistrer la durée « ${libelle} »`,
};

/**
 * Délai de validité d'une proposition commerciale, en jours entiers depuis sa
 * génération. Même conduite que la durée de recette : un champ vidé n'efface
 * rien, le serveur se replie sur 30 jours.
 */
const REGLAGE_DELAI_VALIDITE: ConfigNombre = {
  unite: "jours",
  inputMode: "numeric",
  classeSaisie: "pr-14",
  analyser: (texte) => analyserNombre(texte),
  valide: delaiValiditeValide,
  arrondir: (nombre) => nombre,
  depuis: (valeur) => (typeof valeur === "number" ? String(valeur) : ""),
  inexploitable: (valeur) => !(typeof valeur === "number" && delaiValiditeValide(valeur)),
  indiceInexploitable:
    "La valeur enregistrée n'est pas un délai admis : elle est ignorée tant qu'elle n'est pas corrigée ici.",
  messageNonNombre: `Le délai de validité est un nombre entier de jours, de 1 à ${DELAI_VALIDITE_MAX_JOURS}.`,
  messageHorsBornes: `Le délai de validité est un nombre entier de jours, de 1 à ${DELAI_VALIDITE_MAX_JOURS}.`,
  libelleEnregistrer: () => "Enregistrer le délai de validité",
};

/** Durée pendant laquelle une demande de signature reste signable, en jours entiers. */
const REGLAGE_SIGNATURE_VALIDITE: ConfigNombre = {
  ...REGLAGE_DELAI_VALIDITE,
  valide: signatureValiditeValide,
  inexploitable: (valeur) => !(typeof valeur === "number" && signatureValiditeValide(valeur)),
  messageNonNombre: `La validité est un nombre entier de jours, de 1 à ${SIGNATURE_VALIDITE_MAX_JOURS}.`,
  messageHorsBornes: `La validité est un nombre entier de jours, de 1 à ${SIGNATURE_VALIDITE_MAX_JOURS}.`,
  libelleEnregistrer: () => "Enregistrer la validité d'une demande de signature",
};

/** Nombre de jours avant l'échéance où un rappel est posté dans le canal Slack de l'étude. */
const REGLAGE_SIGNATURE_RAPPEL: ConfigNombre = {
  ...REGLAGE_DELAI_VALIDITE,
  valide: signatureRappelValide,
  inexploitable: (valeur) => !(typeof valeur === "number" && signatureRappelValide(valeur)),
  messageNonNombre: `Le rappel se règle en nombre entier de jours, de 1 à ${SIGNATURE_RAPPEL_MAX_JOURS}.`,
  messageHorsBornes: `Le rappel se règle en nombre entier de jours, de 1 à ${SIGNATURE_RAPPEL_MAX_JOURS}.`,
  libelleEnregistrer: () => "Enregistrer le rappel avant expiration",
};

/**
 * Canal Slack des alertes : identifiant de canal, ou vide pour couper les alertes
 * (une clé ne se supprime pas : le vide est la valeur « désactivé »).
 */
function ReglageCanalAlertes({ parametre }: { parametre: Parametre | undefined }) {
  const enregistrement = useEnregistrerParametre();
  const enregistre = typeof parametre?.valeur === "string" ? parametre.valeur : "";
  const [texte, setTexte] = useState(enregistre);

  // Un identifiant Slack est en majuscules : collé en minuscules, il reste le même canal.
  const saisie = texte.trim().toUpperCase();
  const erreurLocale = canalSlackValide(saisie)
    ? null
    : "Un canal se désigne par son identifiant, comme C0123ABCD.";
  const modifie = erreurLocale === null && saisie !== enregistre;

  return (
    <div>
      <Field
        libelle="Canal des alertes"
        indice="L'identifiant se lit dans Slack, détails du canal, en bas (ID du canal)."
      >
        {(id) => (
          <div className="flex items-center gap-2">
            <Input
              id={id}
              value={texte}
              autoComplete="off"
              spellCheck={false}
              placeholder="C0123ABCD"
              aria-invalid={erreurLocale !== null || undefined}
              className="min-w-0 flex-1 font-mono"
              onChange={(e) => setTexte(e.target.value)}
            />
            <Button
              taille="sm"
              variante="primaire"
              aria-label="Enregistrer le canal des alertes"
              disabled={!modifie}
              occupe={enregistrement.isPending}
              onClick={() => enregistrement.mutate({ cle: CLE_SLACK_CANAL_ALERTES, valeur: saisie })}
            >
              Enregistrer
            </Button>
          </div>
        )}
      </Field>
      <MessageReglage erreurLocale={erreurLocale} erreurServeur={enregistrement.error} />
    </div>
  );
}

/**
 * Clé API du fournisseur d'IA — **écriture seule** (NFR-02).
 *
 * L'API ne renvoie jamais le secret : sa valeur arrive sous la forme d'un aperçu
 * (premiers caractères, suivis de points). L'écran affiche donc cet aperçu comme
 * un état, jamais comme une valeur modifiable, et le champ de saisie part
 * toujours vide : ce qu'on y écrit REMPLACE la clé enregistrée. Renvoyer
 * l'aperçu, ce serait effacer la clé par sa propre représentation — le serveur
 * refuse d'ailleurs cette écriture (422).
 */
function ReglageCleApi({ parametre }: { parametre: Parametre | undefined }) {
  const enregistrement = useEnregistrerParametre();
  const [texte, setTexte] = useState("");

  const apercu = apercuSecret(parametre?.valeur);
  const saisie = texte.trim();
  const erreurLocale =
    saisie !== "" && !cleApiValide(texte)
      ? "Cette clé semble incomplète : collez-la en entier, telle que le fournisseur l'a délivrée."
      : null;
  useSignalerModification(saisie !== "");

  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {parametre === undefined ? (
          <>
            <Badge ton="warn">Aucune clé enregistrée</Badge>
            <span className="text-xs text-muted">
              Sans clé, l'analyse du phasage ne peut pas être lancée.
            </span>
          </>
        ) : secretARessaisir(parametre.valeur) ? (
          <>
            <Badge ton="warn">Clé à ressaisir</Badge>
            <span className="text-xs text-muted">
              Sans clé, l'analyse du phasage ne peut pas être lancée.
            </span>
          </>
        ) : (
          <>
            <Badge ton="ok">Clé enregistrée</Badge>
            {apercu && <code className="font-mono text-xs text-ink">{apercu}</code>}
          </>
        )}
      </div>

      <Field
        libelle={parametre === undefined ? "Clé API" : "Remplacer la clé API"}
        indice="La clé ne se relit pas : seuls ses premiers caractères s'affichent. Ce qui est saisi ici remplace la clé enregistrée."
      >
        {(id) => (
          <div className="flex items-center gap-2">
            <Input
              id={id}
              // Écriture seule : le champ ne porte JAMAIS la valeur enregistrée,
              // et le navigateur n'a rien à préremplir ici.
              type="password"
              value={texte}
              maxLength={LONGUEUR_MAX_CLE_API}
              autoComplete="off"
              spellCheck={false}
              placeholder="Coller la clé API Claude"
              aria-invalid={erreurLocale !== null || undefined}
              className="min-w-0 flex-1 font-mono"
              onChange={(e) => setTexte(e.target.value)}
            />
            <Button
              taille="sm"
              variante="primaire"
              // Champ vide : rien à envoyer. Un enregistrement à vide n'efface
              // pas la clé, il ne part simplement pas.
              disabled={saisie === "" || erreurLocale !== null}
              occupe={enregistrement.isPending}
              onClick={() =>
                enregistrement.mutate(
                  { cle: CLE_IA_CLE_API, valeur: saisie },
                  { onSuccess: () => setTexte("") },
                )
              }
            >
              {parametre === undefined ? "Enregistrer la clé" : "Remplacer la clé"}
            </Button>
          </div>
        )}
      </Field>
      <MessageReglage erreurLocale={erreurLocale} erreurServeur={enregistrement.error} />
    </div>
  );
}

/**
 * Modèle utilisé pour l'analyse du phasage : un identifiant de modèle, sans espace.
 *
 * Choisi dans la liste que le fournisseur rend pour la clé enregistrée, qui suit
 * ses sorties et retraits. Sans cette liste — pas de clé, clé refusée, fournisseur
 * injoignable —, l'identifiant se saisit à la main, comme avant.
 */
function ReglageModele({ parametre }: { parametre: Parametre | undefined }) {
  const enregistrement = useEnregistrerParametre();
  const modeles = useModelesIa();
  const enregistre = typeof parametre?.valeur === "string" ? parametre.valeur : "";
  const [texte, setTexte] = useState(enregistre);

  const saisie = texte.trim();
  const erreurLocale =
    saisie !== "" && !modeleIaValide(saisie)
      ? "Un modèle se désigne par son identifiant, sans espace."
      : null;
  const modifie =
    saisie !== "" &&
    erreurLocale === null &&
    formeCanonique(saisie) !== formeCanonique(parametre?.valeur);
  useSignalerModification(modifie || erreurLocale !== null);

  // Comme pour un montant : une valeur enregistrée hors de l'API, ici inexploitable,
  // se dit plutôt que de laisser un champ vide passer pour un réglage absent.
  const valeurInexploitable = parametre !== undefined && typeof parametre.valeur !== "string";

  function indice(): string | undefined {
    if (parametre === undefined) {
      return "Aucun modèle enregistré : l'application utilise son modèle par défaut.";
    }
    if (valeurInexploitable) {
      return "La valeur enregistrée n'est pas un modèle : l'application utilise son modèle par défaut.";
    }
    return undefined;
  }

  // Le modèle enregistré reste affiché même quand le fournisseur ne le propose
  // plus : l'écran dit ce qui est réglé, pas ce qu'il voudrait voir réglé. De même
  // pour un identifiant saisi à la main avant que la liste n'arrive : la liste
  // montre ce qu'« Enregistrer » enverrait.
  const options = modeles.data ?? [];
  const horsListe = [...new Set([enregistre, texte])].filter(
    (valeur) => valeur !== "" && !options.some((modele) => modele.id === valeur),
  );

  return (
    <div>
      <Field libelle="Modèle" indice={indice()}>
        {(id) => (
          <div className="flex items-center gap-2">
            {modeles.isError ? (
              <Input
                id={id}
                value={texte}
                autoComplete="off"
                spellCheck={false}
                aria-invalid={erreurLocale !== null || undefined}
                className="min-w-0 flex-1 font-mono"
                onChange={(e) => setTexte(e.target.value)}
              />
            ) : (
              <Select
                id={id}
                value={texte}
                disabled={modeles.isPending}
                className="min-w-0 flex-1"
                onChange={(e) => setTexte(e.target.value)}
              >
                {/* Sans réglage, rien n'est présélectionné : « Enregistrer » ne
                    s'allume que sur un choix. */}
                {texte === "" && (
                  <option value="" disabled>
                    Choisir un modèle
                  </option>
                )}
                {horsListe.map((valeur) => (
                  <option key={valeur} value={valeur}>
                    {modeles.isPending ? valeur : `${valeur} (indisponible)`}
                  </option>
                ))}
                {options.map((modele) => (
                  <option key={modele.id} value={modele.id}>
                    {modele.nom}
                  </option>
                ))}
              </Select>
            )}
            <Button
              taille="sm"
              variante="primaire"
              aria-label="Enregistrer le modèle"
              disabled={!modifie}
              occupe={enregistrement.isPending}
              onClick={() => enregistrement.mutate({ cle: CLE_IA_MODELE, valeur: saisie })}
            >
              Enregistrer
            </Button>
          </div>
        )}
      </Field>
      <MessageReglage erreurLocale={erreurLocale} erreurServeur={enregistrement.error} />
    </div>
  );
}

/**
 * Effort de Claude (`ia.effort`) : la profondeur de sa réflexion, donc la durée de
 * l'analyse. Une liste fermée, celle du serveur (`EFFORTS_IA`) ; sans réglage, c'est
 * le défaut de l'application qui s'applique, et la liste le montre présélectionné.
 */
function ReglageEffort({ parametre }: { parametre: Parametre | undefined }) {
  const enregistrement = useEnregistrerParametre();
  const enregistre =
    EFFORTS_IA.find((effort) => effort.valeur === parametre?.valeur)?.valeur ?? null;
  const [choix, setChoix] = useState(enregistre ?? EFFORT_IA_DEFAUT);
  const modifie = choix !== enregistre;
  // Sans réglage, la liste montre le défaut présélectionné : ce n'est pas une saisie à perdre.
  useSignalerModification(choix !== (enregistre ?? EFFORT_IA_DEFAUT));

  const indice =
    enregistre === null
      ? "Aucun effort valable enregistré : l'application utilise « Faible »."
      : "Un effort plus élevé rend l'analyse plus lente, pas forcément plus juste.";

  return (
    <div>
      <Field libelle="Effort" indice={indice}>
        {(id) => (
          <div className="flex items-center gap-2">
            <Select
              id={id}
              value={choix}
              className="min-w-0 flex-1"
              onChange={(e) => setChoix(e.target.value)}
            >
              {EFFORTS_IA.map((effort) => (
                <option key={effort.valeur} value={effort.valeur}>
                  {effort.libelle}
                </option>
              ))}
            </Select>
            <Button
              taille="sm"
              variante="primaire"
              aria-label="Enregistrer l'effort"
              disabled={!modifie}
              occupe={enregistrement.isPending}
              onClick={() => enregistrement.mutate({ cle: CLE_IA_EFFORT, valeur: choix })}
            >
              Enregistrer
            </Button>
          </div>
        )}
      </Field>
      <MessageReglage erreurLocale={null} erreurServeur={enregistrement.error} />
    </div>
  );
}

/**
 * Adresse de signature du président (`signature.adresse_president`) : cochée, la
 * demande de signature du président part à cette adresse, toujours la même, au
 * lieu de celle d'ETIC Members ; il signe toujours sous son nom. Le champ de
 * l'adresse n'apparaît que case cochée. Décochée, l'adresse est gardée pour la
 * prochaine fois — la dernière valable : une saisie fautive, masquée, ne bloque
 * pas l'enregistrement.
 */
function ReglageAdressePresident({ parametre }: { parametre: Parametre | undefined }) {
  const enregistrement = useEnregistrerParametre();
  const enregistre = adressePresidentDepuisValeur(parametre?.valeur);
  const [active, setActive] = useState(enregistre?.active ?? false);
  const [texte, setTexte] = useState(enregistre?.email ?? "");

  const saisie = texte.trim();
  const email =
    active || emailValide(saisie) ? saisie || null : (enregistre?.email ?? null);
  const valeur: AdressePresident = { active, email };
  const erreurLocale = active ? erreurAdressePresident(saisie) : null;
  // Sans réglage, la case décochée sans adresse est l'état en vigueur : rien à enregistrer.
  const enVigueur = parametre?.valeur ?? { active: false, email: null };
  const modifie = erreurLocale === null && formeCanonique(valeur) !== formeCanonique(enVigueur);
  useSignalerModification(modifie || erreurLocale !== null);

  // L'indice suit la case : le champ visible dit où partiront les demandes une fois enregistré.
  const indice =
    parametre !== undefined && enregistre === null
      ? "La valeur enregistrée est inexploitable : les demandes partent à l'adresse d'ETIC Members."
      : active
        ? "Les demandes du président partent à cette adresse."
        : "Les demandes du président partent à son adresse dans ETIC Members.";

  return (
    <div className="grid gap-3">
      {/* Le bouton reste sur la ligne de la case : décocher s'enregistre aussi. */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex items-center gap-2 text-sm text-ink">
          <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} />
          Envoyer les demandes du président à une adresse de signature fixe
        </label>
        <Button
          taille="sm"
          variante="primaire"
          aria-label="Enregistrer l'adresse de signature"
          disabled={!modifie}
          occupe={enregistrement.isPending}
          onClick={() => enregistrement.mutate({ cle: CLE_SIGNATURE_ADRESSE_PRESIDENT, valeur })}
        >
          Enregistrer
        </Button>
      </div>
      {active ? (
        <Field libelle="Adresse de signature" indice={indice}>
          {(id) => (
            <Input
              id={id}
              type="email"
              value={texte}
              autoComplete="off"
              spellCheck={false}
              aria-invalid={erreurLocale !== null || undefined}
              onChange={(e) => setTexte(e.target.value)}
            />
          )}
        </Field>
      ) : (
        <p className="text-sm text-muted">{indice}</p>
      )}
      <MessageReglage erreurLocale={erreurLocale} erreurServeur={enregistrement.error} />
    </div>
  );
}

/** Ce que le serveur refuserait, case cochée (`adresse_president_valide`) : une adresse
 *  absente ou mal formée. */
function erreurAdressePresident(saisie: string): string | null {
  if (saisie !== "" && !emailValide(saisie)) {
    return "Saisissez une adresse e-mail valide (ex. signature@etic-insa.com).";
  }
  if (saisie === "") {
    return "Saisissez l'adresse à laquelle envoyer les demandes du président.";
  }
  return null;
}

/** Refus d'un réglage : la saisie d'abord — tant qu'elle est fautive, rien n'est parti. */
function MessageReglage({
  erreurLocale,
  erreurServeur,
}: {
  erreurLocale: string | null;
  erreurServeur: unknown;
}) {
  if (erreurLocale !== null) {
    return (
      <p role="alert" className="mt-1 text-sm text-danger">
        {erreurLocale}
      </p>
    );
  }
  if (!erreurServeur) return null;
  return (
    <div className="mt-2">
      <ErreurEnregistrement erreur={erreurServeur} />
    </div>
  );
}

/** Analyse la saisie d'une valeur : le paramètre est un JSON typé (scalaire ou
 *  objet, DATABASE.md §4.8), on refuse localement ce qui n'est pas parsable
 *  plutôt que d'envoyer une chaîne au hasard que le backend rejetterait. */
function analyserValeur(texte: string): { valeur: unknown; erreur: string | null } {
  try {
    return { valeur: JSON.parse(texte), erreur: null };
  } catch {
    return {
      valeur: undefined,
      erreur: 'JSON invalide (exemples : 12, "texte", true, {"a":1}).',
    };
  }
}

function LigneParametre({ parametre }: { parametre: Parametre }) {
  const enregistrement = useEnregistrerParametre();

  const [texte, setTexte] = useState(() => JSON.stringify(parametre.valeur));
  const { valeur: valeurAnalysee, erreur: erreurLocale } = analyserValeur(texte);
  // Comparaison des VALEURS, pas du texte : `{ "a" : 1 }` enregistré revient
  // `{"a":1}`, et « Enregistrer » ne doit pas rester actif sur une valeur que
  // le serveur vient d'accepter.
  const modifie =
    erreurLocale !== null || formeCanonique(valeurAnalysee) !== formeCanonique(parametre.valeur);
  useSignalerModification(modifie);

  return (
    <>
      <Tr>
        <Td className="font-mono font-medium text-ink">{parametre.cle}</Td>
        <Td>
          <Input
            value={texte}
            spellCheck={false}
            aria-label={`Valeur de ${parametre.cle}`}
            onChange={(e) => setTexte(e.target.value)}
            className="font-mono"
          />
        </Td>
        <Td>
          <Button
            taille="sm"
            variante="primaire"
            disabled={!modifie || erreurLocale !== null}
            occupe={enregistrement.isPending}
            onClick={() => enregistrement.mutate({ cle: parametre.cle, valeur: valeurAnalysee })}
          >
            Enregistrer
          </Button>
        </Td>
      </Tr>
      {(erreurLocale || enregistrement.error) && (
        <tr>
          <Td className="bg-canvas" />
          <td className="border-b border-line px-4 py-2" colSpan={2}>
            {erreurLocale ? (
              <p role="alert" className="text-sm text-danger">
                {erreurLocale}
              </p>
            ) : (
              <ErreurEnregistrement erreur={enregistrement.error} />
            )}
          </td>
        </tr>
      )}
    </>
  );
}

/**
 * Création d'une clé, par `POST /api/v1/parametres` : le serveur refuse une clé
 * déjà présente (`409`) au lieu de l'écraser comme le ferait `PUT`. Le refus
 * local d'une clé déjà listée n'est qu'un confort ; celle qu'un autre
 * administrateur vient de créer n'est connue que du serveur, dont le refus
 * s'affiche dans la modale.
 */
function ModaleParametre({
  clesExistantes,
  onFermer,
}: {
  clesExistantes: string[];
  onFermer: () => void;
}) {
  const creation = useCreerParametre();
  const [cle, setCle] = useState("");
  const [texte, setTexte] = useState("");

  const cleSaisie = cle.trim();
  let erreurCle: string | null = null;
  if (cleSaisie !== "" && !cleParametreValide(cleSaisie)) {
    erreurCle =
      "Clé invalide : minuscules, chiffres et « _ », segments séparés par des points, " +
      `${LONGUEUR_MAX_CLE_PARAMETRE} caractères au plus.`;
  } else if (CLES_REGLAGES.includes(cleSaisie)) {
    // Ces clés ont leur champ, leur unité et leur validation : les créer en JSON
    // brut contournerait tout cela.
    erreurCle = "Ce réglage se modifie dans son propre champ, en haut de la page.";
  } else if (clesExistantes.includes(cleSaisie)) {
    erreurCle = "Cette clé existe déjà : modifiez sa valeur dans la liste.";
  }
  const { valeur, erreur: erreurValeur } = analyserValeur(texte);
  const erreurValeurAffichee = texte.trim() === "" ? null : erreurValeur;
  const complet = cleSaisie !== "" && texte.trim() !== "" && !erreurCle && !erreurValeur;

  function creer() {
    creation.mutate({ cle: cleSaisie, valeur }, { onSuccess: onFermer });
  }

  return (
    <Modal
      titre="Nouveau paramètre"
      description="Une clé n'a d'effet que si un traitement de l'application la lit ; la valeur est ensuite modifiable dans la liste."
      onFermer={onFermer}
      actions={
        <>
          <Button variante="secondaire" onClick={onFermer}>
            Annuler
          </Button>
          <Button variante="primaire" disabled={!complet} occupe={creation.isPending} onClick={creer}>
            Créer
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Field
          libelle="Clé"
          indice="Minuscules, chiffres et « _ », segments séparés par des points : seuil.fraicheur_heures."
        >
          {(id) => (
            <Input
              id={id}
              value={cle}
              maxLength={LONGUEUR_MAX_CLE_PARAMETRE}
              spellCheck={false}
              autoComplete="off"
              className="font-mono"
              onChange={(e) => setCle(e.target.value)}
            />
          )}
        </Field>
        {erreurCle && (
          <p role="alert" className="text-sm text-danger">
            {erreurCle}
          </p>
        )}

        <Field libelle="Valeur (JSON)" indice='Exemples : 12, "texte", true, {"a":1}.'>
          {(id) => (
            <Input
              id={id}
              value={texte}
              spellCheck={false}
              autoComplete="off"
              className="font-mono"
              onChange={(e) => setTexte(e.target.value)}
            />
          )}
        </Field>
        {erreurValeurAffichee && (
          <p role="alert" className="text-sm text-danger">
            {erreurValeurAffichee}
          </p>
        )}
      </div>

      {creation.error && (
        <div className="mt-3">
          <ErreurEnregistrement erreur={creation.error} />
        </div>
      )}
    </Modal>
  );
}

/** Refus qui appellent une correction de la saisie, pas une nouvelle tentative. */
const STATUTS_SAISIE_REFUSEE: readonly number[] = [400, 409, 422];

/**
 * Refus de saisie du serveur (`400` sur la clé, `409` clé déjà existante, `422`
 * sur la valeur) : le message du serveur dit quoi corriger, on le montre comme
 * un refus de saisie et non comme une panne. Les valeurs admises, quand le
 * serveur les donne, sont listées (`details.valeurs_admises`), tout comme les
 * motifs d'un refus de schéma (`details.errors[].msg`) — seul `msg` est montré,
 * `loc` et `type` sont des internes du contrat, et un motif qui redit le message
 * n'est pas répété. Tout le reste passe par l'état d'erreur commun.
 */
function ErreurEnregistrement({ erreur }: { erreur: unknown }) {
  if (!(erreur instanceof ErreurApi) || !STATUTS_SAISIE_REFUSEE.includes(erreur.status)) {
    return <ErrorState erreur={erreur} compact />;
  }
  const admises = valeursAdmises(erreur.details);
  const attendu = erreur.details?.["attendu"];
  const motifs = [
    ...new Set(
      erreursChamps(erreur)
        .map((champ) => champ.msg)
        .filter((msg): msg is string => msg !== null && msg !== erreur.message),
    ),
  ];
  return (
    <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
      <p className="text-sm font-semibold text-danger">Saisie refusée</p>
      <p className="mt-1 max-w-prose text-sm text-ink">{erreur.message}</p>
      {motifs.length > 0 && (
        <ul className="mt-1 list-disc pl-5 text-sm text-ink">
          {motifs.map((motif) => (
            <li key={motif}>{motif}</li>
          ))}
        </ul>
      )}
      {admises.length > 0 ? (
        <p className="mt-1 text-sm text-ink">
          Valeurs admises :{" "}
          {admises.map((admise, index) => (
            <span key={admise}>
              {index > 0 && ", "}
              <code className="font-mono">{admise}</code>
            </span>
          ))}
        </p>
      ) : (
        typeof attendu === "string" && <p className="mt-1 text-sm text-ink">Attendu : {attendu}.</p>
      )}
    </div>
  );
}

function valeursAdmises(details: Record<string, unknown> | null): string[] {
  const liste = details?.["valeurs_admises"];
  if (!Array.isArray(liste)) return [];
  return liste
    .filter((element) => ["string", "number", "boolean"].includes(typeof element))
    .map((element) => JSON.stringify(element));
}
