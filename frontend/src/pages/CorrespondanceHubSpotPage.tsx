import { useState } from "react";
import { ErreurApi } from "@etic-insa/auth";
import { Button } from "../components/Button";
import { Card, CardBody, CardHeader } from "../components/Card";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Input, Select, idErreur } from "../components/Field";
import { IconeChevron } from "../components/Icones";
import { PageHeader } from "../components/PageHeader";
import { useBlocageNavigation } from "../hooks/useBlocageNavigation";
import {
  useCorrespondanceHubspot,
  useEnregistrerCorrespondance,
  useOptionsCorrespondance,
  useVerifierCorrespondance,
} from "../hooks/useCorrespondanceHubspot";
import { erreursChamps } from "../lib/erreurs";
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
  "Les options des listes de choix n'ont pas pu être lues sur le portail HubSpot : saisissez les valeurs telles qu'elles y figurent.";

/** Une option telle que HubSpot l'affiche, suivie de sa valeur quand elle diffère. */
function libelleOption(option: OptionPortail): string {
  return option.libelle === option.valeur ? option.valeur : `${option.libelle} (${option.valeur})`;
}

/** Copie de `_MOTIF_NOM_PROPRIETE` (`backend/app/services/correspondance_hubspot.py`). */
const MOTIF_NOM_PROPRIETE = /^[a-z][a-z0-9_]{0,99}$/;
const LONGUEUR_MAX_LIBELLE = 100;

function estPropriete(categorie: CategorieCorrespondance): boolean {
  return (
    categorie === "propriete_transaction" ||
    categorie === "propriete_contact" ||
    categorie === "propriete_ligne"
  );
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

  return (
    <>
      <PageHeader
        titre="Correspondance HubSpot"
        description="Noms internes utilisés dans le portail HubSpot pour les propriétés, les types de contrat et les rôles des contacts."
      />
      <EtatRequete
        chargement={correspondance.isPending}
        erreur={correspondance.error}
        onReessayer={() => void correspondance.refetch()}
        lignesSquelette={10}
      >
        {correspondance.data && <Formulaire correspondance={correspondance.data} />}
      </EtatRequete>
    </>
  );
}

function Formulaire({ correspondance }: { correspondance: CorrespondanceHubSpot }) {
  const enregistrement = useEnregistrerCorrespondance();
  const verification = useVerifierCorrespondance();
  const options = useOptionsCorrespondance();
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const [deroulees, setDeroulees] = useState<ReadonlySet<string>>(new Set());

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

  useBlocageNavigation(
    nombreModifiees > 0,
    "La correspondance a été modifiée et n'est pas enregistrée. Quitter cette page perdra la saisie.",
  );

  const erreurs = enregistrement.error;
  const erreursServeur = new Map(
    erreursChamps(erreurs)
      .filter((champ) => champ.chemin.startsWith("body.valeurs.") && champ.msg !== null)
      .map((champ) => [champ.chemin.slice("body.valeurs.".length), champ.msg as string]),
  );
  const erreurGenerale =
    erreurs && !(erreurs instanceof ErreurApi && erreurs.status === 422 && erreursServeur.size > 0);

  const enVigueur = Object.fromEntries(entrees.map((entree) => [entree.cle, entree.valeur]));
  // Un écart ne vaut que pour la valeur vérifiée : une valeur rechargée depuis (autre
  // administrateur) l'a peut-être corrigé. Il ne s'affiche que sur un champ inchangé.
  const ecarts = new Map(
    (verification.data?.ecarts ?? [])
      .filter((ecart) => verification.variables?.[ecart.cle] === enVigueur[ecart.cle])
      .map((ecart) => [ecart.cle, ecart.message]),
  );

  function enregistrer() {
    enregistrement.mutate(modifiees, {
      onSuccess: () => {
        setSaisies({});
        // Les valeurs vérifiées ne sont plus celles en vigueur.
        verification.reset();
      },
    });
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

  function basculer(cle: string) {
    setDeroulees((avant) => {
      const apres = new Set(avant);
      if (!apres.delete(cle)) apres.add(cle);
      return apres;
    });
  }

  /** Le champ d'une entrée : une liste des options du portail quand elles sont données,
   *  sinon une saisie — désactivée tant que ces options se lisent, pour qu'une saisie en
   *  cours ne devienne pas une liste sous le curseur. */
  function champ(entree: EntreeCorrespondance, choix?: OptionPortail[], enAttente = false) {
    const valeur = saisies[entree.cle] ?? entree.valeur;
    const erreur = erreurDe(entree);
    const commun = {
      value: valeur,
      "aria-invalid": erreur !== undefined || undefined,
      onChange: (e: { target: { value: string } }) =>
        setSaisies((avant) => ({ ...avant, [entree.cle]: e.target.value })),
    };
    return (
      <Field
        key={entree.cle}
        libelle={entree.libelle}
        erreur={erreur}
        indice={
          saisie(entree) !== entree.defaut ? (
            <>
              Par défaut : <code className="font-mono">{entree.defaut}</code>
            </>
          ) : undefined
        }
      >
        {(id) =>
          choix ? (
            <Select id={id} {...commun} aria-describedby={erreur ? idErreur(id) : undefined}>
              {!choix.some((option) => option.valeur === valeur) && (
                <option value={valeur}>{`${valeur} (absente du portail)`}</option>
              )}
              {choix.map((option) => (
                <option key={option.valeur} value={option.valeur}>
                  {libelleOption(option)}
                </option>
              ))}
            </Select>
          ) : (
            <Input
              id={id}
              {...commun}
              placeholder={entree.defaut}
              disabled={enAttente}
              spellCheck={false}
              autoComplete="off"
              className={estPropriete(entree.categorie) ? "font-mono" : ""}
              aria-describedby={erreur ? idErreur(id) : undefined}
            />
          )
        }
      </Field>
    );
  }

  /** Une propriété liste de choix : son nom, et ses valeurs à dérouler — déroulées d'office
   *  quand l'une est en erreur, pour que l'erreur se voie. Ses options ne valent que pour le
   *  nom sous lequel le serveur les a lues : sous un autre nom, les valeurs se saisissent. */
  function liste(propriete: EntreeCorrespondance, valeurs: EntreeCorrespondance[]) {
    const deroulee =
      deroulees.has(propriete.cle) || valeurs.some((entree) => erreurDe(entree) !== undefined);
    const modifiee = valeurs.some((entree) => saisie(entree) !== entree.valeur);
    const lues = options.data?.options?.[propriete.cle];
    const choix = lues?.propriete === saisie(propriete) ? lues.options : undefined;
    // Rien encore lu sous ce nom, mais une lecture en cours : elle peut en apporter.
    const enAttente = choix === undefined && options.isFetching;
    const idValeurs = `${propriete.cle}-valeurs`;
    return (
      <div key={propriete.cle} className="grid gap-3 sm:col-span-2">
        <div className="grid gap-x-4 gap-y-2 sm:grid-cols-2">
          {champ(propriete)}
          <button
            type="button"
            aria-expanded={deroulee}
            aria-controls={deroulee ? idValeurs : undefined}
            onClick={() => basculer(propriete.cle)}
            className="inline-flex h-9 w-fit items-center gap-1.5 text-sm text-muted hover:text-ink sm:mt-5"
          >
            <IconeChevron
              taille={14}
              className={`shrink-0 transition-transform ${deroulee ? "rotate-90" : ""}`}
            />
            {"Valeurs "}
            <span className="sr-only">{`de ${propriete.libelle} `}</span>({valeurs.length})
            {modifiee && " · modifiées"}
          </button>
        </div>
        {deroulee && (
          <div id={idValeurs} className="grid gap-4 border-l-2 border-line pl-4 sm:grid-cols-2">
            {valeurs.map((entree) => champ(entree, choix, enAttente))}
          </div>
        )}
      </div>
    );
  }

  const avertissementsOptions = options.error
    ? [AVERTISSEMENT_OPTIONS]
    : (options.data?.avertissements ?? []);

  return (
    <div className="grid gap-4">
      <Avertissements avertissements={avertissementsOptions} />
      {CATEGORIES.map(({ categorie, titre }) => (
        <Card key={categorie}>
          <CardHeader titre={titre} />
          <CardBody className="grid gap-4 sm:grid-cols-2">
            {entrees
              .filter((entree) => entree.categorie === categorie && !entree.propriete)
              .map((entree) => {
                const valeurs = entrees.filter((autre) => autre.propriete === entree.cle);
                return valeurs.length > 0 ? liste(entree, valeurs) : champ(entree);
              })}
          </CardBody>
        </Card>
      ))}

      {erreurGenerale && <ErrorState erreur={erreurs} compact />}
      <Avertissements avertissements={enregistrement.data?.avertissements ?? []} />

      {verification.error && <ErrorState erreur={verification.error} compact />}
      {verification.data && (
        <ResultatVerification
          nombre={ecarts.size}
          avertissements={verification.data.avertissements}
        />
      )}

      <div className="flex flex-wrap justify-between gap-2">
        <Button
          variante="secondaire"
          occupe={verification.isPending}
          onClick={() => verification.mutate(enVigueur)}
        >
          Vérifier sur le portail
        </Button>
        <div className="flex gap-2">
          <Button
            variante="secondaire"
            disabled={Object.keys(saisies).length === 0 || enregistrement.isPending}
            onClick={() => setSaisies({})}
          >
            Annuler
          </Button>
          <Button
            variante="primaire"
            disabled={nombreModifiees === 0 || erreursLocales.size > 0}
            occupe={enregistrement.isPending}
            onClick={enregistrer}
          >
            Enregistrer
          </Button>
        </div>
      </div>
    </div>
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
        <div role="alert" className="rounded-lg border border-danger/30 bg-danger/5 px-4 py-3">
          <p className="text-sm text-ink">
            {nombre === 1
              ? "Une correspondance ne désigne rien sur le portail HubSpot"
              : `${nombre} correspondances ne désignent rien sur le portail HubSpot`}{" "}
            : corrigez les champs signalés. Tant qu'elles ne le sont pas, ETIC Docs ne trouve pas
            ces noms dans HubSpot.
          </p>
        </div>
      )}
      {nombre === 0 && avertissements.length === 0 && (
        <div role="status" className="rounded-lg border border-ok/30 bg-ok/5 px-4 py-3">
          <p className="text-sm text-ok">
            Toutes les correspondances existent sur le portail HubSpot.
          </p>
        </div>
      )}
      <Avertissements avertissements={avertissements} />
    </>
  );
}

/** Ce que le portail n'a pas laissé lire ou vérifier ; rien sans avertissement. */
function Avertissements({ avertissements }: { avertissements: string[] }) {
  if (avertissements.length === 0) return null;
  return (
    <div role="status" className="rounded-lg border border-info/30 bg-info/5 px-4 py-3">
      {avertissements.map((avertissement) => (
        <p key={avertissement} className="text-sm text-ink">
          {avertissement}
        </p>
      ))}
    </div>
  );
}
