import { useState } from "react";
import type { ChoixAcompte, CibleGeneration } from "../hooks/useGeneration";
import {
  useEnregistrerAcompte,
  useGenerationOccupee,
  useGenererDocument,
  useSimulerGeneration,
} from "../hooks/useGeneration";
import { useTypesDocument } from "../hooks/useTypesDocument";
import type { AvenantDemande } from "../lib/avenants";
import { donneesManquantesDuRefus, refusConfirmation, refusRendApercuPerime } from "../lib/generation";
import { typesGenerables } from "../lib/typesDocument";
import type { ApercuGeneration, Document, TypeContrat } from "../types/api";
import { Button } from "./Button";
import { Card, CardBody, CardHeader } from "./Card";
import { ChampTypeDocument } from "./ChampTypeDocument";
import { ErrorState } from "./ErrorState";
import { DocumentsEtude } from "./etude/DocumentsEtude";
import { EtatRequete } from "./EtatRequete";
import { ApercuGenere } from "./generation/ApercuGenere";
import type { ReponseDemande } from "./generation/DemandesGeneration";
import { DocumentProduit } from "./generation/DocumentProduit";

/**
 * ADM-06 — génération des documents d'étude et intervenants depuis la fiche d'une étude :
 * un `eticdocs.manage` y dispose des mêmes actions de génération que la carte HubSpot. Les
 * frais et les taux de rétribution, eux, se fixent depuis la carte ; ici, ils se corrigent
 * dans le JSON d'étude (MET-17).
 *
 * Quatre partis pris tiennent cet écran :
 *
 *   • **la vérification précède la génération, et elle n'écrit rien.** Ce qui manque et ce
 *     qui serait remplacé se lisent AVANT le clic qui génère, dans
 *     l'aperçu que le serveur rend sans créer de fichier — pas dans un message d'erreur
 *     après coup. Elle est déclenchée explicitement : elle resynchronise l'étude depuis
 *     HubSpot, ce qu'un choix de type dans une liste ne doit pas faire à chaque frappe ;
 *   • **le serveur décide de ce que la fenêtre demande** (§5.7). Un intervenant ou un
 *     livrable à désigner, une confirmation à donner arrivent dans l'aperçu (`demandes`) :
 *     l'écran ne déduit rien du type choisi. Répondre à une désignation relance aussitôt la
 *     vérification, sur la cible complétée ;
 *   • **rien n'est reformulé.** Chaque donnée manquante arrive avec sa provenance et la
 *     phrase qui dit où la corriger ; la régénération arrive avec l'avenant qu'elle suggère.
 *     L'écran affiche, il ne décide pas ;
 *   • **un changement de type jette l'aperçu.** Un aperçu porte sur un type précis : le
 *     garder à l'écran après un changement de type ferait générer autre chose que ce qui a
 *     été vérifié. La génération envoie le type et les désignations de l'aperçu, jamais
 *     l'état des listes.
 */
export function GenerationEtude({
  etudeId,
  actif = true,
  typeContrat,
}: {
  etudeId: string;
  /** Faux tant que l'onglet qui porte l'écran est masqué : la liste des documents attend. */
  actif?: boolean;
  /** Type de contrat de l'étude : il choisit le template d'un type qui en a un par contrat. */
  typeContrat?: TypeContrat;
}) {
  const types = useTypesDocument({ archive: false });
  const generables = typesGenerables(types.data, typeContrat);

  // Soit un type choisi dans la liste, soit l'avenant demandé par « + » sur un document
  // signé — l'intervenant d'un RMAV est alors repris de son RM par le serveur.
  const [choix, setChoix] = useState<Choix>({ nature: "type", typeId: "" });
  const avenant = choix.nature === "avenant" ? choix.demande : null;
  const typeId = choix.nature === "type" ? choix.typeId : "";

  const simulation = useSimulerGeneration(etudeId);
  const acompte = useEnregistrerAcompte(etudeId);
  const generation = useGenererDocument(etudeId);
  // Toute action de génération en vol — celles des fenêtres de l'aperçu comprises — gèle les
  // autres : chacune remplace l'aperçu, et la réponse arrivée la dernière ferait foi.
  const occupe = useGenerationOccupee(etudeId);
  const [documentGenere, setDocumentGenere] = useState<Document | null>(null);
  // Le dernier aperçu reçu, gardé à l'écran pendant une revérification : sans lui, la carte
  // disparaîtrait le temps de l'appel — et avec elle la demande à laquelle on vient de répondre.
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
    setChoix({ nature: "type", typeId: valeur });
    oublierApercu();
  }

  /** L'aperçu de `cibleVerifiee` remplace le précédent dès qu'il arrive. */
  function simuler(cibleVerifiee: CibleGeneration) {
    simulation.mutate(cibleVerifiee, { onSuccess: setApercu, onError: () => setApercu(null) });
  }

  /** « Faire un avenant » : le choix vaut demande, la vérification part aussitôt. */
  function faireAvenant(demande: AvenantDemande) {
    setChoix({ nature: "avenant", demande });
    oublierApercu();
    simuler(cibleAvenant(demande));
  }

  const pret = avenant !== null || typeId !== "";
  // Ce que la vérification examine : le type choisi, ou l'avenant et son document d'origine.
  // Les désignations n'y figurent pas : elles s'ajoutent en réponse aux demandes de l'aperçu.
  const cible: CibleGeneration = avenant
    ? cibleAvenant(avenant)
    : { type_document_id: Number(typeId) };

  const manquantesDuRefus = donneesManquantesDuRefus(generation.error);
  const refus = refusConfirmation(generation.error);

  /** Vérifie (ou revérifie) : le refus et le document d'une tentative précédente ne disent
   *  plus rien du nouvel aperçu, qui fait foi dès qu'il arrive. Une revérification garde les
   *  désignations déjà répondues. */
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

  function generer(confirmation: boolean) {
    if (apercu === null) return;
    const aGenerer = apercu.cible;
    generation.mutate(
      { ...aGenerer, confirmation },
      {
        // Seul reste le document produit : l'aperçu qui l'a précédé, avec son bouton actif,
        // ferait remplacer au second clic le brouillon tout juste créé.
        onSuccess: (document) => {
          setDocumentGenere(document);
          simulation.reset();
          setApercu(null);
        },
        // L'étude a bougé depuis la vérification (document passé à « envoyé » ou « signé »,
        // brouillon modifié, génération ou avenant concurrent) : l'aperçu rafraîchi dit ce qui
        // a changé, demande de confirmation comprise. Le refus reste affiché à côté.
        onError: (erreur) => {
          if (refusRendApercuPerime(erreur)) simuler(aGenerer);
        },
      },
    );
  }

  return (
    <div className="space-y-4">
      <DocumentsEtude etudeId={etudeId} actif={actif} onFaireAvenant={faireAvenant} />

      <Card>
        <CardHeader titre="Générer un document" />
        <CardBody>
          <EtatRequete
            chargement={types.isPending}
            erreur={types.error}
            vide={generables.length === 0 && avenant === null}
            onReessayer={() => void types.refetch()}
            titreVide="Aucun type de document n'est prêt à être généré"
            descriptionVide="Un type ne se génère que non archivé et doté d'un template Drive. Associez un template au type depuis le référentiel des types de documents."
            lignesSquelette={3}
          >
            {avenant ? (
              <div className="flex flex-wrap items-center gap-2 text-sm text-ink">
                <span>
                  {avenant.type.libelle} ({avenant.type.code_affiche}) — {avenant.parent.nom_fichier}
                </span>
                <Button taille="sm" variante="discret" onClick={() => choisirType("")}>
                  Choisir un autre type
                </Button>
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <ChampTypeDocument types={generables} valeur={typeId} onChoisir={choisirType} />
              </div>
            )}

            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Button
                variante="primaire"
                disabled={!pret || occupe}
                occupe={simulation.isPending}
                onClick={verifier}
              >
                {apercu ? "Vérifier à nouveau" : "Vérifier avant de générer"}
              </Button>
            </div>

            {simulation.error && (
              <div className="mt-3">
                <ErrorState erreur={simulation.error} compact />
              </div>
            )}
          </EtatRequete>
        </CardBody>
      </Card>

      {apercu && (
        <ApercuGenere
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
            generation.error && manquantesDuRefus.length === 0 && refus === null
              ? generation.error
              : null
          }
        />
      )}

      {documentGenere && (
        <DocumentProduit
          document={documentGenere}
          avertissements={generation.data?.avertissements}
          onExporte={setDocumentGenere}
        />
      )}
    </div>
  );
}

/** Ce qui sera vérifié puis généré : un type de la liste, ou un avenant. */
type Choix = { nature: "type"; typeId: string } | { nature: "avenant"; demande: AvenantDemande };

/** Un avenant se demande par son type et son document d'origine, sans intervenant : celui
 *  d'un RMAV est repris du RM qu'il complète. */
function cibleAvenant({ parent, type }: AvenantDemande): CibleGeneration {
  return { type_document_id: type.id, document_parent_id: parent.id };
}
