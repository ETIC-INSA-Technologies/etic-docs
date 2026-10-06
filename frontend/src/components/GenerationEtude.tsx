import { useState } from "react";
import type { CibleGeneration } from "../hooks/useGeneration";
import { useGenererDocument, useSimulerGeneration } from "../hooks/useGeneration";
import { useIntervenants } from "../hooks/useEtudes";
import { useTypesDocument } from "../hooks/useTypesDocument";
import type { AvenantDemande } from "../lib/avenants";
import { donneesManquantesDuRefus, refusConfirmation } from "../lib/generation";
import { libelleContact, nomsIndisponibles } from "../lib/intervenants";
import { libelleRole } from "../lib/libelles";
import { estTypeIntervenant, typesGenerables } from "../lib/typesDocument";
import type {
  ApercuGeneration,
  Document,
  FenetreRetribution,
  IntervenantEtude,
} from "../types/api";
import { Button } from "./Button";
import { Card, CardBody, CardHeader } from "./Card";
import { ChampTypeDocument } from "./ChampTypeDocument";
import { ErrorState } from "./ErrorState";
import { DocumentsEtude } from "./etude/DocumentsEtude";
import { EtatRequete } from "./EtatRequete";
import { Field, Select } from "./Field";
import { ApercuGenere } from "./generation/ApercuGenere";
import { DocumentProduit } from "./generation/DocumentProduit";

/**
 * ADM-06 — génération des documents d'étude et intervenants depuis la fiche d'une étude :
 * un `eticdocs.manage` y dispose des mêmes actions que la carte HubSpot.
 *
 * Trois partis pris tiennent cet écran :
 *
 *   • **la vérification précède la génération, et elle n'écrit rien.** Ce qui manque, ce qui
 *     serait remplacé et les taux de rétribution se lisent AVANT le clic qui génère, dans
 *     l'aperçu que le serveur rend sans créer de fichier — pas dans un message d'erreur
 *     après coup. Elle est déclenchée explicitement : elle resynchronise l'étude depuis
 *     HubSpot, ce qu'un choix de type dans une liste ne doit pas faire à chaque frappe ;
 *   • **rien n'est reformulé.** Chaque donnée manquante arrive avec sa provenance et la
 *     phrase qui dit où la corriger ; la régénération arrive avec l'avenant qu'elle suggère ;
 *     les seuils d'un taux inhabituel sont servis. L'écran affiche, il ne décide pas ;
 *   • **un changement de choix jette l'aperçu.** Un aperçu porte sur un type et un
 *     intervenant précis : le garder à l'écran après un changement de type ferait générer
 *     autre chose que ce qui a été vérifié.
 */
export function GenerationEtude({
  etudeId,
  actif = true,
  intervenants,
}: {
  etudeId: string;
  /** Faux tant que l'onglet qui porte l'écran est masqué : la liste des documents attend. */
  actif?: boolean;
  /** Intervenants de CETTE étude (bloc Personnes du JSON) : un document intervenant ne peut
   *  désigner qu'eux, et le serveur refuse tout autre contact. */
  intervenants: IntervenantEtude[];
}) {
  const types = useTypesDocument({ archive: false });
  const generables = typesGenerables(types.data);

  // Soit un type choisi dans la liste (et son intervenant), soit l'avenant demandé par « + »
  // sur un document signé — l'intervenant d'un ARM est alors repris de son RM par le serveur.
  const [choix, setChoix] = useState<Choix>({ nature: "type", typeId: "", contactId: "" });
  const avenant = choix.nature === "avenant" ? choix.demande : null;
  const typeId = choix.nature === "type" ? choix.typeId : "";
  const contactId = choix.nature === "type" ? choix.contactId : "";
  const typeChoisi = generables.find((type) => String(type.id) === typeId);
  const documentIntervenant = estTypeIntervenant(typeChoisi);

  const simulation = useSimulerGeneration(etudeId);
  const generation = useGenererDocument(etudeId);
  const [documentGenere, setDocumentGenere] = useState<Document | null>(null);
  // Le dernier aperçu reçu, gardé à l'écran pendant une revérification : sans lui, la carte
  // (et la fenêtre de rétribution qu'elle porte) disparaîtrait le temps de l'appel.
  const [apercu, setApercu] = useState<ApercuGeneration | null>(null);

  /** Un aperçu ne vaut que pour le couple qu'il a examiné : changer l'un ou l'autre le jette,
   *  avec le refus et le document de la tentative précédente. */
  function oublierApercu() {
    simulation.reset();
    generation.reset();
    setDocumentGenere(null);
    setApercu(null);
  }

  function choisirType(valeur: string) {
    // Le type commande le champ « Intervenant » : passer à un type d'une autre famille oublie
    // la personne choisie, pour qu'un intervenant retenu sur un récapitulatif de mission ne
    // parte jamais avec une convention. D'un document intervenant à un autre (RM → avenant),
    // c'est la même personne.
    const nouveau = generables.find((type) => String(type.id) === valeur);
    const garde = documentIntervenant && estTypeIntervenant(nouveau);
    setChoix({ nature: "type", typeId: valeur, contactId: garde ? contactId : "" });
    oublierApercu();
  }

  function choisirIntervenant(valeur: string) {
    setChoix({ nature: "type", typeId, contactId: valeur });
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

  const pret = avenant !== null || (typeId !== "" && (!documentIntervenant || contactId !== ""));
  const cible: CibleGeneration = avenant
    ? cibleAvenant(avenant)
    : {
        type_document_id: Number(typeId),
        // Le champ n'est ENVOYÉ que pour la famille qui l'attend : sur une autre, même vide,
        // il vaudrait un intervenant fourni et ferait refuser la génération.
        ...(documentIntervenant ? { hubspot_contact_id: contactId } : {}),
      };

  const manquantesDuRefus = donneesManquantesDuRefus(generation.error);
  const refus = refusConfirmation(generation.error);

  /** Vérifie (ou revérifie) : le refus et le document d'une tentative précédente ne disent
   *  plus rien du nouvel aperçu, qui fait foi dès qu'il arrive. */
  function verifier() {
    generation.reset();
    setDocumentGenere(null);
    simuler(cible);
  }

  /** Les taux viennent d'être enregistrés : la fenêtre affiche la réponse sans attendre, et la
   *  revérification recalcule ce qui manquait. */
  function apresRetribution(fenetre: FenetreRetribution) {
    setApercu((courant) => courant && { ...courant, retribution: fenetre });
    verifier();
  }

  function generer(confirmation: boolean) {
    generation.mutate(
      { ...cible, confirmation },
      {
        // Seul reste le document produit : l'aperçu qui l'a précédé, avec son bouton actif,
        // ferait remplacer au second clic le brouillon tout juste créé.
        onSuccess: (document) => {
          setDocumentGenere(document);
          simulation.reset();
          setApercu(null);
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
                  Avenant <span className="font-mono">{avenant.type.code}</span> de «{" "}
                  {avenant.parent.nom_fichier} »
                </span>
                <Button taille="sm" variante="discret" onClick={() => choisirType("")}>
                  Choisir un autre type
                </Button>
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2">
                <ChampTypeDocument types={generables} valeur={typeId} onChoisir={choisirType} />

                {/* Demandé quand, et seulement quand, le type choisi appartient à la famille
                    « intervenant » : un document d'une autre famille n'en désigne aucun. */}
                {documentIntervenant && (
                  <ChampIntervenant
                    intervenants={intervenants}
                    valeur={contactId}
                    onChanger={choisirIntervenant}
                  />
                )}
              </div>
            )}

            <div className="mt-4 flex flex-wrap items-center gap-2">
              <Button
                variante="primaire"
                disabled={!pret}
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
          etudeId={etudeId}
          apercu={apercu}
          onFaireAvenant={faireAvenant}
          enCours={generation.isPending}
          onGenerer={generer}
          onRevalider={verifier}
          onRetribution={apresRetribution}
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
        <DocumentProduit document={documentGenere} onExporte={setDocumentGenere} />
      )}
    </div>
  );
}

/** Ce qui sera vérifié puis généré : un type de la liste et son intervenant, ou un avenant. */
type Choix =
  | { nature: "type"; typeId: string; contactId: string }
  | { nature: "avenant"; demande: AvenantDemande };

/** Un avenant se demande par son type et son document d'origine, sans intervenant : celui
 *  d'un ARM est repris du RM qu'il complète. */
function cibleAvenant({ parent, type }: AvenantDemande): CibleGeneration {
  return { type_document_id: type.id, document_parent_id: parent.id };
}

/**
 * MET-16 — l'intervenant du document, choisi parmi ceux de CETTE étude.
 *
 * Les options sont les intervenants du bloc Personnes du JSON, nommés depuis HubSpot au
 * moment où ils s'affichent (MET-18 : aucun nom n'est stocké ici). La liste de l'import,
 * elle, réunit les intervenants de toutes les études : ici, l'étude est connue, et proposer
 * un contact qui n'y intervient pas serait proposer un refus.
 */
function ChampIntervenant({
  intervenants,
  valeur,
  onChanger,
}: {
  intervenants: IntervenantEtude[];
  valeur: string;
  onChanger: (valeur: string) => void;
}) {
  const connus = useIntervenants();

  function indice(): string | undefined {
    if (intervenants.length === 0) {
      return `Aucun intervenant n'est rattaché à cette étude. Associez le contact à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude.`;
    }
    if (nomsIndisponibles(connus.data)) {
      return "HubSpot n'a pas répondu : les intervenants sont proposés sans leur nom.";
    }
    return undefined;
  }

  return (
    <Field libelle="Intervenant de l'étude" indice={indice()}>
      {(id) => (
        <Select
          id={id}
          value={valeur}
          disabled={intervenants.length === 0}
          onChange={(e) => onChanger(e.target.value)}
        >
          <option value="">Choisir un intervenant…</option>
          {intervenants.map((intervenant) => (
            <option key={intervenant.hubspot_contact_id} value={intervenant.hubspot_contact_id}>
              {libelleContact(intervenant.hubspot_contact_id, connus.data?.items)}
            </option>
          ))}
        </Select>
      )}
    </Field>
  );
}
