import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Badge,
  Button,
  ButtonLink,
  EmptyState,
  ErrorBanner,
  QueryBoundary,
  QueryErrorBanner,
  SectionCard,
  SelectField,
  SkeletonCard,
  TooltipButton,
} from "@etic-insa/ui";
import { FilesIcon } from "lucide-react";
import type { ChoixAcompte, CibleGeneration } from "../hooks/useGeneration";
import {
  useEnregistrerAcompte,
  useGenerationOccupee,
  useGenererDocument,
  useSimulerGeneration,
} from "../hooks/useGeneration";
import { useDocumentsEtude } from "../hooks/useDocuments";
import { useTypesDocument } from "../hooks/useTypesDocument";
import type { AvenantDemande } from "../lib/avenants";
import { PARAM_AVENANT_DE, PARAM_TYPE, adresseDocument } from "../lib/etudes";
import {
  donneesManquantesDuRefus,
  refusConfirmation,
  refusRendApercuPerime,
  refusSansPhoto,
} from "../lib/generation";
import {
  estTypeAvenant,
  estTypeIntervenant,
  libelleTypeDocument,
  typesGenerables,
} from "../lib/typesDocument";
import type { ApercuGeneration, Document, TypeContrat, TypeDocument } from "../types/api";
import { ApercuGenere } from "./generation/ApercuGenere";
import type { ReponseDemande } from "./generation/DemandesGeneration";
import { DocumentProduit } from "./generation/DocumentProduit";
import { EtapesGeneration } from "./generation/EtapesGeneration";

/**
 * ADM-06 — génération d'un document d'étude ou d'intervenant, sur sa propre page
 * (`/etudes/:id/documents/nouveau`) : un `eticdocs.manage` y dispose des mêmes actions de
 * génération que la carte HubSpot. Quatre étapes : choisir, vérifier et compléter, générer,
 * résultat.
 *
 * Quatre partis pris tiennent cet écran :
 *
 *   • **la vérification précède la génération, et elle n'écrit rien.** Ce qui manque et ce
 *     qui serait remplacé se lisent AVANT le clic qui génère, dans l'aperçu que le serveur
 *     rend sans créer de fichier. Elle est déclenchée explicitement : elle resynchronise
 *     l'étude depuis HubSpot, ce qu'un choix de type ne doit pas faire à chaque changement ;
 *   • **le serveur décide de ce que la page demande** (§5.7). Un intervenant ou un livrable à
 *     désigner, une confirmation à donner arrivent dans l'aperçu (`demandes`) : l'écran ne
 *     déduit rien du type choisi. Répondre à une désignation relance aussitôt la
 *     vérification, sur la cible complétée ;
 *   • **rien n'est reformulé.** Chaque donnée manquante arrive avec sa provenance et la
 *     phrase qui dit où la corriger ; la régénération arrive avec l'avenant qu'elle suggère ;
 *   • **un changement de type jette l'aperçu.** Un aperçu porte sur un type précis : le
 *     garder après un changement de type ferait générer autre chose que ce qui a été vérifié.
 *
 * Le type choisi est dans l'adresse (`?type=`), comme l'avenant demandé depuis la liste des
 * documents (`?avenant-de=<document>&type=<type d'avenant>`), qui se vérifie aussitôt.
 */
export function GenerationEtude({
  etudeId,
  typeContrat,
}: {
  etudeId: string;
  /** Type de contrat de l'étude : il choisit le template d'un type qui en a un par contrat. */
  typeContrat?: TypeContrat;
}) {
  const [parametres, setParametres] = useSearchParams();
  const types = useTypesDocument({ nonArchives: true });
  const generables = typesGenerables(types.data, typeContrat);

  // L'avenant demandé par l'adresse : son document d'origine se retrouve parmi ceux de l'étude.
  const avenantDe = parametres.get(PARAM_AVENANT_DE);
  const documents = useDocumentsEtude(avenantDe ? Number(etudeId) : null);
  const [avenant, setAvenant] = useState<AvenantDemande | null>(null);
  // Un type de l'adresse que la liste ne propose pas (archivé, sans template, autre contrat)
  // ne se vérifie pas : il n'est pas choisi.
  const typeAdresse = avenant === null ? (parametres.get(PARAM_TYPE) ?? "") : "";
  const typeId = generables.some((type) => String(type.id) === typeAdresse) ? typeAdresse : "";

  const simulation = useSimulerGeneration(etudeId);
  const acompte = useEnregistrerAcompte(etudeId);
  const generation = useGenererDocument(etudeId);
  // Toute action de génération en vol — celles de l'aperçu comprises — gèle les autres :
  // chacune remplace l'aperçu, et la réponse arrivée la dernière ferait foi.
  const occupe = useGenerationOccupee(etudeId);
  const [documentGenere, setDocumentGenere] = useState<Document | null>(null);
  // Le dernier aperçu reçu, gardé à l'écran pendant une revérification : sans lui, il
  // disparaîtrait le temps de l'appel — et avec lui la demande à laquelle on vient de répondre.
  const [apercu, setApercu] = useState<ApercuGeneration | null>(null);

  /** Un aperçu ne vaut que pour le type qu'il a examiné : en changer le jette, avec le refus
   *  et le document de la tentative précédente. */
  function oublierApercu() {
    simulation.reset();
    acompte.reset();
    generation.reset();
    setDocumentGenere(null);
    setApercu(null);
  }

  function choisirType(valeur: string) {
    setAvenant(null);
    setParametres(valeur ? { [PARAM_TYPE]: valeur } : {}, { replace: true });
    oublierApercu();
  }

  /** L'aperçu de `cibleVerifiee` remplace le précédent dès qu'il arrive. */
  function simuler(cibleVerifiee: CibleGeneration) {
    simulation.mutate(cibleVerifiee, { onSuccess: setApercu, onError: () => setApercu(null) });
  }

  /** « Faire un avenant » : le choix vaut demande, la vérification part aussitôt. */
  function faireAvenant(demande: AvenantDemande) {
    // L'adresse va le demander à son tour : c'est fait.
    avenantLance.current = String(demande.parent.id);
    setAvenant(demande);
    setParametres(
      { [PARAM_AVENANT_DE]: String(demande.parent.id), [PARAM_TYPE]: String(demande.type.id) },
      { replace: true },
    );
    oublierApercu();
    simuler(cibleAvenant(demande));
  }

  // Un avenant demandé par l'adresse (« Faire un avenant » d'un document) se vérifie dès que
  // son document d'origine est connu, une seule fois.
  const avenantLance = useRef<string | null>(null);
  const demandeAdresse = avenantDe
    ? avenantDepuisAdresse(documents.data?.items, avenantDe, parametres.get(PARAM_TYPE))
    : null;
  useEffect(() => {
    if (demandeAdresse === null || avenantLance.current === avenantDe) return;
    avenantLance.current = avenantDe;
    faireAvenant(demandeAdresse);
    // `faireAvenant` change à chaque rendu ; la garde ci-dessus le rend sans effet ensuite.
  });

  const pret = avenant !== null || typeId !== "";
  // Ce que la vérification examine : le type choisi, ou l'avenant et son document d'origine.
  const cible: CibleGeneration = avenant
    ? cibleAvenant(avenant)
    : { type_document_id: Number(typeId) };

  const manquantesDuRefus = donneesManquantesDuRefus(generation.error);
  const refus = refusConfirmation(generation.error);

  /** Vérifie (ou revérifie) : le refus et le document d'une tentative précédente ne disent
   *  plus rien du nouvel aperçu. Une revérification garde les désignations déjà répondues. */
  function verifier() {
    generation.reset();
    acompte.reset();
    setDocumentGenere(null);
    simuler(apercu ? apercu.cible : cible);
  }

  /** Une désignation répondue complète la cible de l'aperçu, et la vérification repart. */
  function repondre(reponse: ReponseDemande) {
    if (apercu === null) return;
    generation.reset();
    simuler({ ...apercu.cible, ...reponse });
  }

  /** L'acompte enregistré (GEN-18) : l'aperçu recalculé par le serveur remplace l'affiché. */
  function enregistrerAcompte(choix: ChoixAcompte) {
    if (apercu === null) return;
    generation.reset();
    acompte.mutate({ ...apercu.cible, ...choix }, { onSuccess: setApercu });
  }

  function generer(confirmation: boolean, sansPhoto: boolean, forcer: boolean) {
    if (apercu === null) return;
    const aGenerer = apercu.cible;
    generation.mutate(
      {
        ...aGenerer,
        confirmation,
        ...(sansPhoto ? { sans_photo: true as const } : {}),
        ...(forcer ? { forcer: true as const } : {}),
      },
      {
        // Seul reste le document produit : l'aperçu qui l'a précédé, avec son bouton actif,
        // ferait remplacer au second clic le brouillon tout juste créé.
        onSuccess: (document) => {
          setDocumentGenere(document);
          simulation.reset();
          setApercu(null);
        },
        // L'étude a bougé depuis la vérification : l'aperçu rafraîchi dit ce qui a changé,
        // demande de confirmation comprise. Le refus reste affiché à côté.
        onError: (erreur) => {
          if (refusRendApercuPerime(erreur)) simuler(aGenerer);
        },
      },
    );
  }

  const etape = documentGenere ? "resultat" : apercu ? "verifier" : "choisir";

  if (documentGenere) {
    return (
      <div className="flex flex-col gap-4">
        <EtapesGeneration etape={etape} />
        <DocumentProduit
          document={documentGenere}
          avertissements={generation.data?.avertissements}
          balisesNonRemplacees={generation.data?.balises_non_remplacees}
          onExporte={setDocumentGenere}
          actions={
            <>
              <ButtonLink
                variant="outline"
                href={adresseDocument(etudeId, documentGenere.id)}
              >
                Voir dans les documents de l'étude
              </ButtonLink>
              <Button variant="ghost" onClick={() => choisirType("")}>
                Générer un autre document
              </Button>
            </>
          }
        />
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <EtapesGeneration etape={etape} />
      <SectionCard titre="Document à générer">
        <QueryBoundary requete={types} squelette={<SkeletonCard />}>
          {() =>
            generables.length === 0 && avenant === null && !avenantDe ? (
              <EmptyState
                icone={FilesIcon}
                titre="Aucun type de document n'est prêt à être généré"
                description="Un type ne se génère que non archivé et doté d'un template Drive."
                action={
                  <ButtonLink variant="outline" href="/types-document">
                    Ouvrir les types de documents
                  </ButtonLink>
                }
              />
            ) : (
              <div className="flex flex-col gap-4">
                {avenantDe ? (
                  <>
                    <ChoixAvenant
                      avenant={avenant}
                      chargement={documents.isPending}
                      introuvable={documents.isSuccess && demandeAdresse === null}
                      onAutreType={() => choisirType("")}
                    />
                    <QueryErrorBanner requete={documents} />
                  </>
                ) : (
                  <ChampType types={generables} valeur={typeId} onChoisir={choisirType} />
                )}
                <div>
                  <TooltipButton
                    // Un aperçu affiché : l'action principale devient « Générer le document ».
                    variant={apercu ? "outline" : "default"}
                    disabled={!pret || occupe}
                    verrou={!pret ? "Choisissez d'abord le document à générer." : undefined}
                    enCours={simulation.isPending}
                    onClick={verifier}
                  >
                    Vérifier
                  </TooltipButton>
                </div>
                {simulation.error ? <ErrorBanner erreur={simulation.error} /> : null}
              </div>
            )
          }
        </QueryBoundary>
      </SectionCard>

      {apercu && (
        <ApercuGenere
          etudeId={etudeId}
          apercu={apercu}
          onFaireAvenant={faireAvenant}
          onRepondre={repondre}
          onApercu={(recalcule) => {
            // La correction est écrite : le refus d'une génération antérieure ne dit plus rien.
            generation.reset();
            setApercu(recalcule);
          }}
          enregistrementAcompte={acompte.isPending}
          erreurAcompte={acompte.error}
          onEnregistrerAcompte={enregistrerAcompte}
          occupe={occupe}
          verification={simulation.isPending}
          enCours={generation.isPending}
          onGenerer={generer}
          onRevalider={verifier}
          refusManquantes={manquantesDuRefus}
          refusConfirmation={refus}
          erreurGeneration={
            generation.error &&
            manquantesDuRefus.length === 0 &&
            refus === null &&
            !refusSansPhoto(generation.error)
              ? generation.error
              : null
          }
        />
      )}
    </div>
  );
}

/**
 * Choix du type d'un document à générer. L'indication dit POURQUOI un intervenant sera
 * demandé : c'est la famille du type, et elle seule, qui décide qu'un document désigne un
 * intervenant (MET-16).
 */
function ChampType({
  types,
  valeur,
  onChoisir,
}: {
  types: readonly TypeDocument[];
  valeur: string;
  onChoisir: (typeId: string) => void;
}) {
  const typeChoisi = types.find((type) => String(type.id) === valeur);
  return (
    <SelectField
      libelle="Type de document"
      className="max-w-md"
      valeur={valeur || null}
      options={types.map((type) => ({
        valeur: String(type.id),
        libelle: libelleTypeDocument(type),
      }))}
      placeholder="Choisir un type…"
      onValeurChange={onChoisir}
      description={
        // Un avenant reprend l'intervenant de son document d'origine : rien à choisir.
        typeChoisi && estTypeIntervenant(typeChoisi) && !estTypeAvenant(typeChoisi)
          ? `Famille « ${typeChoisi.famille_libelle} »\xa0: ce document est celui d'un intervenant de l'étude, choisi après la vérification.`
          : undefined
      }
    />
  );
}

/** L'avenant demandé : son type et le document qu'il complète, ou pourquoi on ne le trouve pas. */
function ChoixAvenant({
  avenant,
  chargement,
  introuvable,
  onAutreType,
}: {
  avenant: AvenantDemande | null;
  chargement: boolean;
  introuvable: boolean;
  onAutreType: () => void;
}) {
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {avenant ? (
        <>
          <Badge variant="outline">{avenant.type.code_affiche}</Badge>
          <span>
            {avenant.type.libelle} de {avenant.parent.nom_fichier}
          </span>
        </>
      ) : chargement ? (
        <span className="text-muted-foreground">Recherche du document d'origine…</span>
      ) : introuvable ? (
        <span className="text-muted-foreground">
          Cet avenant ne peut pas être fait : le document d'origine est introuvable ou ne
          l'accepte plus.
        </span>
      ) : null}
      <Button size="sm" variant="ghost" onClick={onAutreType}>
        Choisir un autre type
      </Button>
    </div>
  );
}

/** L'avenant que l'adresse demande, s'il est possible : son document d'origine parmi ceux de
 *  l'étude, et le type parmi les avenants que le serveur y offre. */
function avenantDepuisAdresse(
  documents: readonly Document[] | undefined,
  parentId: string,
  typeId: string | null,
): AvenantDemande | null {
  const parent = documents?.find((document) => String(document.id) === parentId);
  const type = parent?.types_avenant_possibles?.find((possible) => String(possible.id) === typeId);
  return parent && type ? { parent, type } : null;
}

/** Un avenant se demande par son type et son document d'origine, sans intervenant : celui
 *  d'un RMAV est repris du RM qu'il complète. */
function cibleAvenant({ parent, type }: AvenantDemande): CibleGeneration {
  return { type_document_id: type.id, document_parent_id: parent.id };
}
