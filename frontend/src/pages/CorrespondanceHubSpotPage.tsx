import { useState } from "react";
import {
  Alert,
  AlertDescription,
  Badge,
  Button,
  Collapsible,
  CollapsibleContent,
  DisclosureTrigger,
  ErrorBanner,
  FormField,
  Input,
  QueryBoundary,
  ResetButton,
  SaveBar,
  SectionCard,
  SkeletonCard,
  UnsavedChangesDialog,
} from "@etic-insa/ui";
import { ChampChoix } from "../components/ChampChoix";
import { useGardeNavigation } from "../hooks/useGardeNavigation";
import {
  useCorrespondanceHubspot,
  useEnregistrerCorrespondance,
  useOptionsCorrespondance,
  useVerifierCorrespondance,
} from "../hooks/useCorrespondanceHubspot";
import { erreursChamps } from "../lib/erreurs";
import { retourGeneralMasque } from "../lib/retourDefauts";
import type {
  CategorieCorrespondance,
  CorrespondanceHubSpot,
  EntreeCorrespondance,
  OptionPortail,
  VerificationCorrespondance,
} from "../types/api";

/** Ordre et titres des groupes du formulaire. Les valeurs des listes de choix (type de
 *  contrat, type de contact, civilité) se déroulent sous leur propriété. */
const CATEGORIES: { categorie: CategorieCorrespondance; titre: string }[] = [
  { categorie: "propriete_transaction", titre: "Propriétés de la transaction" },
  { categorie: "propriete_contact", titre: "Propriétés de contact" },
  { categorie: "propriete_ligne", titre: "Propriétés des lignes de transaction" },
  { categorie: "association", titre: "Libellés d'association" },
];

const AVERTISSEMENT_OPTIONS =
  "Les options des listes de choix n'ont pas pu être lues sur le portail HubSpot\xa0: saisissez les valeurs telles qu'elles y figurent.";

/** Une option telle que HubSpot l'affiche, suivie de sa valeur quand elle diffère. */
function libelleOption(option: OptionPortail): string {
  return option.libelle === option.valeur ? option.valeur : `${option.libelle} (${option.valeur})`;
}

/** Copie de `_MOTIF_NOM_PROPRIETE` (`backend/app/services/correspondance_hubspot.py`). */
const MOTIF_NOM_PROPRIETE = /^[a-z][a-z0-9_]{0,99}$/;
const LONGUEUR_MAX_LIBELLE = 100;

function estPropriete(categorie: CategorieCorrespondance): boolean {
  return categorie.startsWith("propriete_");
}

/** Même refus de forme que le serveur, pour ne pas envoyer ce qu'il refuserait. */
function erreurLocale(entree: EntreeCorrespondance, saisie: string): string | null {
  if (estPropriete(entree.categorie)) {
    return MOTIF_NOM_PROPRIETE.test(saisie)
      ? null
      : "Minuscules, chiffres et « _ », en commençant par une lettre.";
  }
  if (saisie === "") return "La valeur est obligatoire.";
  if (saisie.length > LONGUEUR_MAX_LIBELLE) {
    return `${LONGUEUR_MAX_LIBELLE} caractères au plus.`;
  }
  return null;
}

/**
 * Noms propres au portail HubSpot : propriétés personnalisées, valeurs des listes de choix
 * (type de contrat, type de contact, civilité), libellés d'association. Chaque nom vaut celui
 * du portail d'ETIC tant qu'il n'est pas réglé ; le serveur vérifie sur le portail ceux qui
 * changent, et « Vérifier sur le portail » les vérifie tous, pour voir un nom renommé ou
 * supprimé côté HubSpot depuis. Les valeurs d'une liste de choix se choisissent parmi les
 * options du portail quand elles ont pu être lues, sinon se saisissent.
 */
export function CorrespondanceHubSpotPage() {
  const correspondance = useCorrespondanceHubspot();
  // Lues avec la correspondance, non un aller-retour après elle.
  const options = useOptionsCorrespondance();
  return (
    <div className="flex flex-col gap-6">
      <QueryBoundary
        requete={correspondance}
        squelette={
          <>
            <SkeletonCard />
            <SkeletonCard />
          </>
        }
      >
        {(donnees) => <Formulaire correspondance={donnees} options={options} />}
      </QueryBoundary>
    </div>
  );
}

function Formulaire({
  correspondance,
  options,
}: {
  correspondance: CorrespondanceHubSpot;
  options: ReturnType<typeof useOptionsCorrespondance>;
}) {
  const enregistrement = useEnregistrerCorrespondance();
  const verification = useVerifierCorrespondance();
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const [deroulees, setDeroulees] = useState<ReadonlySet<string>>(new Set());
  // « Enregistré » jusqu'à la prochaine saisie.
  const [enregistre, setEnregistre] = useState(false);

  const entrees = correspondance.entrees;
  const saisie = (entree: EntreeCorrespondance) => (saisies[entree.cle] ?? entree.valeur).trim();
  const modifiees = Object.fromEntries(
    entrees.filter((entree) => saisie(entree) !== entree.valeur).map((e) => [e.cle, saisie(e)]),
  );
  const nombreModifiees = Object.keys(modifiees).length;
  const erreursLocales = new Map(
    entrees.flatMap((entree) => {
      const message = erreurLocale(entree, saisie(entree));
      return message === null ? [] : [[entree.cle, message] as const];
    }),
  );

  const blocage = useGardeNavigation(nombreModifiees > 0);

  const erreurs = enregistrement.error;
  const erreursServeur = new Map(
    erreursChamps(erreurs)
      .filter((champ) => champ.chemin.startsWith("body.valeurs.") && champ.msg !== null)
      .map((champ) => [champ.chemin.slice("body.valeurs.".length), champ.msg as string]),
  );
  // Un refus placé sous ses champs n'a pas besoin de bandeau.
  const erreurGenerale = erreursServeur.size === 0 ? erreurs : null;

  const enVigueur = Object.fromEntries(entrees.map((entree) => [entree.cle, entree.valeur]));
  // Un écart ne vaut que pour la valeur vérifiée : une valeur rechargée depuis (autre
  // administrateur) l'a peut-être corrigé. Il ne s'affiche que sur un champ inchangé.
  const ecarts = new Map(
    (verification.data?.ecarts ?? [])
      .filter((ecart) => verification.variables?.[ecart.cle] === enVigueur[ecart.cle])
      .map((ecart) => [ecart.cle, ecart.message]),
  );

  function enregistrer() {
    if (nombreModifiees === 0 || erreursLocales.size > 0 || enregistrement.isPending) return;
    enregistrement.mutate(modifiees, {
      onSuccess: () => {
        setSaisies({});
        setEnregistre(true);
        // Les valeurs vérifiées ne sont plus celles en vigueur.
        verification.reset();
      },
    });
  }

  /** « Annuler » : la saisie revient à ce qui est enregistré, et l'erreur d'un enregistrement
   *  raté disparaît avec elle. */
  function annuler() {
    setSaisies({});
    enregistrement.reset();
  }

  const retourGeneralCache = retourGeneralMasque(
    entrees,
    (entree) => saisie(entree) === entree.defaut,
    (entree) => entree.valeur === entree.defaut,
  );

  /** Rétablir ne fait que remplir le formulaire : rien ne part sans « Enregistrer ». */
  function toutRetablir() {
    setEnregistre(false);
    setSaisies(Object.fromEntries(entrees.map((entree) => [entree.cle, entree.defaut])));
  }

  function erreurDe(entree: EntreeCorrespondance): string | undefined {
    // Une saisie modifiée depuis l'envoi n'est plus celle que le serveur a refusée.
    const refusee = enregistrement.variables?.[entree.cle] === saisie(entree);
    return (
      erreursLocales.get(entree.cle) ??
      (refusee ? erreursServeur.get(entree.cle) : undefined) ??
      (saisie(entree) === entree.valeur ? ecarts.get(entree.cle) : undefined)
    );
  }

  function basculer(cle: string, ouvert: boolean) {
    setDeroulees((avant) => {
      const apres = new Set(avant);
      if (ouvert) apres.add(cle);
      else apres.delete(cle);
      return apres;
    });
  }

  /** Le champ d'une entrée : une liste des options du portail quand elles sont données,
   *  sinon une saisie — désactivée tant que ces options se lisent, pour qu'une saisie en
   *  cours ne devienne pas une liste sous le curseur. */
  function champ(entree: EntreeCorrespondance, choix?: OptionPortail[], enAttente = false) {
    const valeur = saisies[entree.cle] ?? entree.valeur;
    const changer = (nouvelle: string) => {
      setEnregistre(false);
      setSaisies((avant) => ({ ...avant, [entree.cle]: nouvelle }));
    };
    const libelle = entree.libelle;
    const erreur = erreurDe(entree);
    // Toujours rendu : l'ajouter pendant la frappe ferait perdre le focus au champ. Le nom
    // par défaut se dit comme la liste le montre.
    const option = choix?.find((candidate) => candidate.valeur === entree.defaut);
    const action = (
      <ResetButton
        valeur={option ? libelleOption(option) : entree.defaut}
        masque={saisie(entree) === entree.defaut}
        disabled={enAttente}
        onRetablir={() => changer(entree.defaut)}
      />
    );
    if (!choix) {
      return (
        <FormField key={entree.cle} libelle={libelle} erreur={erreur} action={action}>
          <Input
            value={valeur}
            disabled={enAttente}
            spellCheck={false}
            autoComplete="off"
            className={estPropriete(entree.categorie) ? "font-mono" : undefined}
            onChange={(e) => changer(e.target.value)}
          />
        </FormField>
      );
    }
    const options = [
      ...(choix.some((option) => option.valeur === valeur)
        ? []
        : [{ valeur, libelle: `${valeur} (absente du portail)` }]),
      ...choix.map((option) => ({ valeur: option.valeur, libelle: libelleOption(option) })),
    ];
    return (
      <ChampChoix
        key={entree.cle}
        libelle={libelle}
        erreur={erreur}
        options={options}
        valeur={valeur}
        onChange={changer}
        action={action}
      />
    );
  }

  /** Une propriété liste de choix : son nom, dans sa colonne comme tout autre champ, et ses
   *  valeurs à dérouler — déroulées d'office quand l'une est en erreur, pour que l'erreur se
   *  voie. Le repli s'ouvre sous la ligne, sur toute la largeur : la racine du repli s'efface
   *  de la grille (`contents`), et la grille dense laisse le champ voisin remonter à côté du
   *  nom. Ses options ne valent que pour le nom sous lequel le serveur les a lues : sous un
   *  autre nom, les valeurs se saisissent. */
  function liste(propriete: EntreeCorrespondance, valeurs: EntreeCorrespondance[]) {
    const enErreur = valeurs.some((entree) => erreurDe(entree) !== undefined);
    const deroulee = deroulees.has(propriete.cle) || enErreur;
    const modifiee = valeurs.some((entree) => saisie(entree) !== entree.valeur);
    const lues = options.data?.options?.[propriete.cle];
    const choix = lues?.propriete === saisie(propriete) ? lues.options : undefined;
    // Rien encore lu sous ce nom, mais une lecture en cours : elle peut en apporter.
    const enAttente = choix === undefined && options.isFetching;
    return (
      <Collapsible
        key={propriete.cle}
        className="contents"
        open={deroulee}
        onOpenChange={(ouvert) => basculer(propriete.cle, ouvert || enErreur)}
      >
        <div className="flex flex-col gap-2">
          {champ(propriete)}
          <DisclosureTrigger className="self-start">
            Valeurs<span className="sr-only">{` de ${propriete.libelle}`}</span>
            {modifiee && " · modifiées"} <Badge variant="secondary">{valeurs.length}</Badge>
          </DisclosureTrigger>
        </div>
        <CollapsibleContent className="grid gap-5 rounded-lg border bg-muted/40 p-4 sm:col-span-2 sm:grid-cols-2">
          {valeurs.map((entree) => champ(entree, choix, enAttente))}
        </CollapsibleContent>
      </Collapsible>
    );
  }

  const avertissementsOptions = options.error
    ? [AVERTISSEMENT_OPTIONS]
    : (options.data?.avertissements ?? []);

  // Le geste vaut pour toute la page : dans l'en-tête de la première section, à droite du
  // titre, plutôt que seul sur sa ligne.
  const verifier = (
    <Button
      type="button"
      variant="outline"
      enCours={verification.isPending}
      onClick={() => verification.mutate(enVigueur)}
    >
      Vérifier sur le portail
    </Button>
  );

  return (
    <>
      <ErrorBanner erreur={verification.error} />
      {verification.data && (
        <ResultatVerification
          nombre={ecarts.size}
          avertissements={verification.data.avertissements}
        />
      )}
      <Avertissements avertissements={avertissementsOptions} />

      <form
        className="flex flex-col gap-6"
        noValidate
        onSubmit={(e) => {
          e.preventDefault();
          enregistrer();
        }}
      >
        <fieldset disabled={enregistrement.isPending} className="contents">
          {CATEGORIES.map(({ categorie, titre }, rang) => (
            <SectionCard key={categorie} titre={titre} actions={rang === 0 ? verifier : undefined}>
              <div className="grid grid-flow-row-dense gap-5 sm:grid-cols-2">
                {entrees
                  .filter((entree) => entree.categorie === categorie && !entree.propriete)
                  .map((entree) => {
                    const valeurs = entrees.filter((autre) => autre.propriete === entree.cle);
                    return valeurs.length > 0 ? liste(entree, valeurs) : champ(entree);
                  })}
              </div>
            </SectionCard>
          ))}
        </fieldset>

        <ErrorBanner erreur={erreurGenerale} />
        <Avertissements avertissements={enregistrement.data?.avertissements ?? []} />
        <SaveBar
          collante
          // Au repos, la barre ne reste que pour offrir le ↶ général.
          masqueeAuRepos={retourGeneralCache}
          modifie={nombreModifiees > 0}
          enCours={enregistrement.isPending}
          desactive={nombreModifiees === 0 || erreursLocales.size > 0}
          enregistre={enregistre && nombreModifiees === 0}
          onAnnuler={Object.keys(saisies).length > 0 ? annuler : undefined}
          retablirDefauts={{ onRetablir: toutRetablir, masque: retourGeneralCache }}
        />
      </form>

      <UnsavedChangesDialog
        blocage={blocage}
        description="La correspondance a été modifiée et n'est pas enregistrée. Si vous quittez la page, la saisie sera perdue."
      />
    </>
  );
}

/** Bilan de la vérification : les écarts sont placés sur leurs champs, le bilan les
 *  compte ; ce qui n'a pas pu être vérifié est dit à part. */
function ResultatVerification({
  nombre,
  avertissements,
}: {
  nombre: number;
  avertissements: VerificationCorrespondance["avertissements"];
}) {
  return (
    <>
      {nombre > 0 && (
        <Alert variant="destructive">
          <AlertDescription>
            {nombre === 1
              ? "Une correspondance ne désigne rien sur le portail HubSpot"
              : `${nombre} correspondances ne désignent rien sur le portail HubSpot`}{" "}
            : corrigez les champs signalés. Tant qu'elles ne le sont pas, ETIC Docs ne trouve pas
            ces noms dans HubSpot.
          </AlertDescription>
        </Alert>
      )}
      {nombre === 0 && avertissements.length === 0 && (
        <Alert variant="success">
          <AlertDescription>Toutes les correspondances existent sur le portail HubSpot.</AlertDescription>
        </Alert>
      )}
      <Avertissements avertissements={avertissements} />
    </>
  );
}

/** Ce que le portail n'a pas laissé lire ou vérifier ; rien sans avertissement. */
function Avertissements({ avertissements }: { avertissements: string[] }) {
  if (avertissements.length === 0) return null;
  return (
    <Alert variant="info">
      <AlertDescription>
        {avertissements.map((avertissement) => (
          <p key={avertissement}>{avertissement}</p>
        ))}
      </AlertDescription>
    </Alert>
  );
}
