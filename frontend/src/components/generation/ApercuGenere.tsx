import { grouperDonneesManquantes, type RefusConfirmation } from "../../lib/generation";
import type {
  ApercuGeneration,
  DonneeManquante,
  FenetreRetribution,
  Regeneration,
  TypeDocument,
} from "../../types/api";
import { Badge } from "../Badge";
import { Button } from "../Button";
import { Card, CardBody, CardHeader, Donnee } from "../Card";
import { ErrorState } from "../ErrorState";
import { LienExterne } from "../LienExterne";
import { FenetreTaux } from "./FenetreTaux";

/**
 * L'aperçu : ce que la génération produirait, et rien de plus qu'elle ne produirait.
 *
 * Il porte aussi les refus de la génération elle-même, quand les données ont changé entre la
 * vérification et le clic : ils sont rendus par les MÊMES blocs, parce qu'ils disent la même
 * chose — ce n'est pas une panne, c'est l'aperçu qui a vieilli.
 */
export function ApercuGenere({
  etudeId,
  apercu,
  types,
  onChoisirType,
  enCours,
  onGenerer,
  onRevalider,
  onRetribution,
  refusManquantes,
  refusConfirmation: refus,
  erreurGeneration,
}: {
  etudeId: string;
  apercu: ApercuGeneration;
  types: TypeDocument[];
  onChoisirType: (typeId: string) => void;
  enCours: boolean;
  onGenerer: (confirmation: boolean) => void;
  onRevalider: () => void;
  onRetribution: (fenetre: FenetreRetribution) => void;
  refusManquantes: DonneeManquante[];
  refusConfirmation: RefusConfirmation | null;
  erreurGeneration: unknown;
}) {
  // Le refus de la génération fait foi sur l'aperçu : il est plus récent que lui.
  const manquantes =
    refusManquantes.length > 0 ? refusManquantes : apercu.donnees_manquantes;
  const sourcesIndisponibles = apercu.sources_indisponibles;
  const perime = refusManquantes.length > 0;
  const confirmationDue = apercu.regeneration?.confirmation_requise === true || refus !== null;
  const generationPossible = !perime && apercu.generation_possible;

  return (
    <Card>
      <CardHeader
        titre={`${apercu.type_code} — ${apercu.type_libelle}`}
        actions={<Badge ton="neutre">{apercu.famille_libelle}</Badge>}
      />
      <CardBody className="space-y-4">
        <dl className="grid gap-4 sm:grid-cols-2">
          <Donnee libelle="Nom du fichier">
            <span className="break-words">{apercu.nom_fichier}</span>
          </Donnee>
          <Donnee libelle="Prêt à générer">
            {generationPossible ? (
              <Badge ton="ok">Oui</Badge>
            ) : (
              <Badge ton="warn">
                {manquantes.length} donnée{manquantes.length > 1 ? "s" : ""} à compléter
              </Badge>
            )}
          </Donnee>
        </dl>

        {sourcesIndisponibles.length > 0 && (
          <p className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2 text-sm text-ink">
            Une source externe n'a pas répondu pendant la vérification : les données qu'elle
            fournit peuvent apparaître comme manquantes alors qu'elles existent. Réessayez dans
            quelques instants avant de corriger quoi que ce soit.
          </p>
        )}

        {manquantes.length > 0 && (
          <DonneesManquantes donnees={manquantes} perime={perime} onRevalider={onRevalider} />
        )}

        {apercu.regeneration && (
          <BlocRegeneration
            regeneration={apercu.regeneration}
            message={refus?.message ?? apercu.regeneration.message}
            avenantCode={refus?.avenantCode ?? apercu.regeneration.avenant_code ?? null}
            types={types}
            onChoisirType={onChoisirType}
          />
        )}

        {apercu.retribution && (
          <FenetreTaux
            etudeId={etudeId}
            fenetre={apercu.retribution}
            onConfirme={onRetribution}
          />
        )}

        {erreurGeneration ? <ErrorState erreur={erreurGeneration} compact /> : null}

        <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4">
          <Button
            variante="primaire"
            disabled={!generationPossible}
            occupe={enCours}
            // `confirmation` n'est posée que lorsque la régénération l'exige : la poser sans
            // qu'elle soit due ne change rien, mais laisserait croire qu'elle a été demandée.
            onClick={() => onGenerer(confirmationDue)}
          >
            {confirmationDue ? "Générer malgré tout" : "Générer le document"}
          </Button>
          {!generationPossible && (
            <span className="text-xs text-muted">
              Corrigez les données ci-dessus, puis relancez la vérification.
            </span>
          )}
        </div>
      </CardBody>
    </Card>
  );
}

/**
 * GEN-04 — ce qui manque, groupé par l'endroit où le corriger.
 *
 * Le libellé de la donnée, sa provenance et la phrase d'action sont rédigés par le serveur :
 * ils sont affichés tels quels. Reformuler « aucun contact ne tient ce rôle » en « donnée
 * absente » ferait perdre exactement ce qui permet de la corriger.
 */
function DonneesManquantes({
  donnees,
  perime,
  onRevalider,
}: {
  donnees: DonneeManquante[];
  perime: boolean;
  onRevalider: () => void;
}) {
  return (
    <div role="alert" className="rounded-lg border border-warn/30 bg-warn/5 px-4 py-3">
      <p className="text-sm font-semibold text-warn">
        {perime
          ? "La génération a été refusée : des données manquent"
          : "Ce document ne peut pas être généré en l'état"}
      </p>
      {perime && (
        <p className="mt-1 max-w-prose text-sm text-ink">
          Les données ont changé depuis la vérification. Aucun fichier n'a été créé.
        </p>
      )}
      <div className="mt-3 space-y-3">
        {grouperDonneesManquantes(donnees).map((groupe) => (
          <div key={groupe.cle}>
            <p className="text-xs font-semibold tracking-wide text-muted uppercase">
              {groupe.libelle}
            </p>
            <ul className="mt-1 space-y-1.5">
              {groupe.elements.map((donnee) => (
                <li key={`${donnee.cle}-${donnee.libelle}`} className="text-sm">
                  <span className="font-medium text-ink">{donnee.libelle}</span>
                  <span className="ml-2 font-mono text-xs text-muted">{donnee.cle}</span>
                  <p className="max-w-prose text-sm text-ink">{donnee.message}</p>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>
      {perime && (
        <div className="mt-3">
          <Button taille="sm" variante="secondaire" onClick={onRevalider}>
            Relancer la vérification
          </Button>
        </div>
      )}
    </div>
  );
}

/**
 * GEN-06 — ce que la génération ferait d'un document de même type déjà présent.
 *
 * Deux issues, et elles ne se ressemblent pas : un brouillon généré CÈDE SA PLACE, son
 * fichier partant à la corbeille du Drive, sans rien demander ; un document envoyé ou signé
 * est CONSERVÉ, et la confirmation commence par suggérer l'avenant plutôt que le doublon.
 * La suggestion est un bouton qui change le type choisi — la formuler sans l'outiller
 * reviendrait à demander à l'utilisateur de retrouver lui-même le bon type.
 */
function BlocRegeneration({
  regeneration,
  message,
  avenantCode,
  types,
  onChoisirType,
}: {
  regeneration: Regeneration;
  message: string;
  avenantCode: string | null;
  types: TypeDocument[];
  onChoisirType: (typeId: string) => void;
}) {
  const remplacement = regeneration.issue === "remplacement";
  const avenant = avenantCode
    ? types.find((type) => type.code === avenantCode)
    : undefined;
  const bordure = remplacement ? "border-info/30 bg-info/5" : "border-warn/30 bg-warn/5";
  const couleur = remplacement ? "text-info" : "text-warn";

  return (
    <div className={`rounded-lg border px-4 py-3 ${bordure}`}>
      <p className={`text-sm font-semibold ${couleur}`}>
        {remplacement
          ? "Un brouillon de ce type existe déjà : il sera remplacé"
          : "Un document de ce type a déjà été envoyé ou signé"}
      </p>
      <p className="mt-1 max-w-prose text-sm text-ink">{message}</p>
      <p className="mt-2 flex flex-wrap items-center gap-2 text-sm">
        <LienExterne href={regeneration.document.lien_drive}>
          {regeneration.document.nom_fichier}
        </LienExterne>
        <Badge ton="neutre">{regeneration.document.statut_libelle}</Badge>
      </p>
      {avenant && (
        <div className="mt-3">
          <Button taille="sm" variante="secondaire" onClick={() => onChoisirType(String(avenant.id))}>
            Générer plutôt un {avenant.libelle.toLocaleLowerCase("fr-FR")}
          </Button>
        </div>
      )}
    </div>
  );
}
