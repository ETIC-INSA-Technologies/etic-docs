import { useState } from "react";
import type { CibleGeneration } from "../hooks/useGeneration";
import {
  useConfirmerRetribution,
  useExporterPdf,
  useGenererDocument,
  useSimulerGeneration,
} from "../hooks/useGeneration";
import { useIntervenants } from "../hooks/useEtudes";
import { useTypesDocument } from "../hooks/useTypesDocument";
import {
  donneesManquantesDuRefus,
  grouperDonneesManquantes,
  refusConfirmation,
  tauxInhabituel,
  tauxSaisi,
  type RefusConfirmation,
} from "../lib/generation";
import { formaterNombre } from "../lib/format";
import { libelleContact } from "../lib/intervenants";
import { libelleRole } from "../lib/libelles";
import { estTypeIntervenant, typesGenerables } from "../lib/typesDocument";
import type {
  ApercuGeneration,
  Document,
  DonneeManquante,
  FenetreRetribution,
  IntervenantEtude,
  Regeneration,
  TauxRetribution,
  TypeDocument,
} from "../types/api";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { ErrorState } from "./ErrorState";
import { EtatRequete } from "./EtatRequete";
import { Field, Input, Select } from "./Field";
import { LienExterne } from "./LienExterne";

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
  intervenants,
}: {
  etudeId: string;
  /** Intervenants de CETTE étude (bloc Personnes du JSON) : un document intervenant ne peut
   *  désigner qu'eux, et le serveur refuse tout autre contact. */
  intervenants: IntervenantEtude[];
}) {
  const types = useTypesDocument({ actifs_seulement: true });
  const generables = typesGenerables(types.data);

  const [typeId, setTypeId] = useState("");
  const [contactId, setContactId] = useState("");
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
    if (!(documentIntervenant && estTypeIntervenant(nouveau))) setContactId("");
    setTypeId(valeur);
    oublierApercu();
  }

  function choisirIntervenant(valeur: string) {
    setContactId(valeur);
    oublierApercu();
  }

  const pret = typeId !== "" && (!documentIntervenant || contactId !== "");
  const cible: CibleGeneration = {
    type_document_id: Number(typeId),
    // Le champ n'est ENVOYÉ que pour la famille qui l'attend : sur une autre, même vide, il
    // vaudrait un intervenant fourni et ferait refuser la génération.
    ...(documentIntervenant ? { hubspot_contact_id: contactId } : {}),
  };

  const manquantesDuRefus = donneesManquantesDuRefus(generation.error);
  const refus = refusConfirmation(generation.error);

  /** Vérifie (ou revérifie) : le refus et le document d'une tentative précédente ne disent
   *  plus rien du nouvel aperçu, qui fait foi dès qu'il arrive. */
  function verifier() {
    generation.reset();
    setDocumentGenere(null);
    simulation.mutate(cible, { onSuccess: setApercu, onError: () => setApercu(null) });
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
      <Card>
        <CardHeader titre="Générer un document" />
        <CardBody>
          <EtatRequete
            chargement={types.isPending}
            erreur={types.error}
            vide={generables.length === 0}
            onReessayer={() => void types.refetch()}
            titreVide="Aucun type de document n'est prêt à être généré"
            descriptionVide="Un type ne se génère qu'actif et doté d'un template Drive. Associez un template au type depuis le référentiel des types de documents."
            lignesSquelette={3}
          >
            <div className="grid gap-3 sm:grid-cols-2">
              <Field
                libelle="Type de document"
                indice={
                  documentIntervenant && typeChoisi
                    ? `Famille « ${typeChoisi.famille_libelle} » : ce document est celui d'un intervenant de l'étude, à choisir ci-dessous.`
                    : undefined
                }
              >
                {(id) => (
                  <Select id={id} value={typeId} onChange={(e) => choisirType(e.target.value)}>
                    <option value="">Choisir un type…</option>
                    {generables.map((type) => (
                      <option key={type.id} value={String(type.id)}>
                        {type.code} — {type.libelle}
                      </option>
                    ))}
                  </Select>
                )}
              </Field>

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
          types={generables}
          onChoisirType={choisirType}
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
  const nomsIndisponibles = (connus.data?.sources_indisponibles ?? []).length > 0;

  function indice(): string | undefined {
    if (intervenants.length === 0) {
      return `Aucun intervenant n'est rattaché à cette étude. Associez le contact à la transaction dans HubSpot avec le libellé « ${libelleRole("intervenant")} », puis resynchronisez l'étude.`;
    }
    if (nomsIndisponibles) {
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

/**
 * L'aperçu : ce que la génération produirait, et rien de plus qu'elle ne produirait.
 *
 * Il porte aussi les refus de la génération elle-même, quand les données ont changé entre la
 * vérification et le clic : ils sont rendus par les MÊMES blocs, parce qu'ils disent la même
 * chose — ce n'est pas une panne, c'est l'aperçu qui a vieilli.
 */
function ApercuGenere({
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
    refusManquantes.length > 0 ? refusManquantes : (apercu.donnees_manquantes ?? []);
  const sourcesIndisponibles = apercu.sources_indisponibles ?? [];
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

/** Le taux SERVI pour cette ligne, tel que le contrôle l'affiche : vide tant qu'aucun taux
 *  n'a été confirmé. C'est aussi la valeur à laquelle se compare la saisie pour dire si elle
 *  a changé — d'où une seule écriture, et non deux qui pourraient diverger. */
function texteTaux(ligne: TauxRetribution): string {
  return ligne.taux_pourcent === null || ligne.taux_pourcent === undefined
    ? ""
    : String(ligne.taux_pourcent);
}

/**
 * GEN-08 — la fenêtre de rétribution, un contrôle par intervenant, pré-remplie.
 *
 * Trois propriétés à ne pas perdre :
 *   • les SEUILS sont servis : un taux qui en sort avertit avec la phrase du serveur, et
 *     n'empêche jamais de confirmer — il est inhabituel, pas invalide ;
 *   • un intervenant OMIS garde le taux enregistré : seules les lignes renseignées partent,
 *     et la fenêtre ne remet pas à zéro ce qu'elle n'a pas montré ;
 *   • le taux est un entier de 0 à 100 réglé par pas de 1 %, pas une fraction : c'est ce que
 *     le contrôle envoie, et le JSON d'étude reçoit la fraction correspondante.
 */
function FenetreTaux({
  etudeId,
  fenetre,
  onConfirme,
}: {
  etudeId: string;
  fenetre: FenetreRetribution;
  onConfirme: (fenetre: FenetreRetribution) => void;
}) {
  const confirmation = useConfirmerRetribution(etudeId);
  const connus = useIntervenants();
  const taux = fenetre.taux ?? [];
  // `null` tant que rien n'est saisi : les contrôles montrent alors la version du serveur et
  // suivent d'eux-mêmes une confirmation. Une saisie en cours, elle, n'est jamais écrasée.
  const [saisies, setSaisies] = useState<Record<string, string> | null>(null);
  const valeurs =
    saisies ??
    Object.fromEntries(taux.map((ligne) => [ligne.hubspot_contact_id, texteTaux(ligne)]));

  // Vide : l'intervenant garde son taux enregistré. Saisi mais hors de 0 à 100 ou non
  // entier : invalide, et rien ne part tant qu'il le reste.
  const invalide = (contactId: string) => {
    const valeur = valeurs[contactId] ?? "";
    return valeur.trim() !== "" && tauxSaisi(valeur) === null;
  };
  const unInvalide = taux.some((ligne) => invalide(ligne.hubspot_contact_id));
  const aEnvoyer = taux.flatMap((ligne) => {
    const valeur = tauxSaisi(valeurs[ligne.hubspot_contact_id] ?? "");
    return valeur === null
      ? []
      : [{ hubspot_contact_id: ligne.hubspot_contact_id, taux_pourcent: valeur }];
  });
  const modifie = taux.some(
    (ligne) => (valeurs[ligne.hubspot_contact_id] ?? "") !== texteTaux(ligne),
  );

  function confirmer() {
    confirmation.mutate(aEnvoyer, {
      onSuccess: (enregistree) => {
        // La saisie repart de la réponse du serveur, et l'aperçu est revérifié : une donnée
        // manquante « rétribution » disparaît alors d'elle-même de la liste.
        setSaisies(null);
        onConfirme(enregistree);
      },
    });
  }

  return (
    <div className="rounded-lg border border-line px-4 py-3">
      <p className="text-sm font-semibold text-ink">Rétribution des intervenants</p>
      <p className="mt-1 max-w-prose text-sm text-muted">
        Part du prix du JEH qui revient à chaque intervenant, en pourcentage entier.
      </p>

      {taux.length === 0 ? (
        <p className="mt-3 text-sm text-muted">
          Aucun intervenant n'est rattaché à cette étude : il n'y a pas de taux à fixer.
        </p>
      ) : (
        <>
          <ul className="mt-3 space-y-3">
            {taux.map((ligne) => {
              const valeur = valeurs[ligne.hubspot_contact_id] ?? "";
              const enErreur = invalide(ligne.hubspot_contact_id);
              const inhabituel = !enErreur && tauxInhabituel(tauxSaisi(valeur), fenetre);
              // Identifiant STABLE du message : il est posé hors du champ, et
              // l'`aria-describedby` de celui-ci doit le désigner exactement.
              const idMessage = `taux-${ligne.hubspot_contact_id}-message`;
              return (
                <li key={ligne.hubspot_contact_id} className="flex flex-wrap items-start gap-3">
                  <div className="w-28">
                    <Field
                      libelle={libelleContact(ligne.hubspot_contact_id, connus.data?.items)}
                    >
                      {(id) => (
                        <Input
                          id={id}
                          type="text"
                          inputMode="numeric"
                          value={valeur}
                          aria-invalid={enErreur || undefined}
                          aria-describedby={enErreur || inhabituel ? idMessage : undefined}
                          onChange={(e) =>
                            setSaisies({ ...valeurs, [ligne.hubspot_contact_id]: e.target.value })
                          }
                        />
                      )}
                    </Field>
                  </div>
                  <div className="min-w-0 flex-1 pt-5 text-sm">
                    <span className="text-muted">
                      {typeof ligne.nb_jeh === "number"
                        ? `${formaterNombre(ligne.nb_jeh)} JEH sur l'étude`
                        : "Aucune phase ne cite cette personne pour le moment."}
                    </span>
                    {enErreur ? (
                      <p id={idMessage} className="text-danger">
                        Saisissez un nombre entier de 0 à 100.
                      </p>
                    ) : inhabituel ? (
                      <p id={idMessage} className="text-warn">
                        {fenetre.message_inhabituel}
                      </p>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>

          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button
              taille="sm"
              variante="secondaire"
              disabled={aEnvoyer.length === 0 || !modifie || unInvalide}
              occupe={confirmation.isPending}
              onClick={confirmer}
            >
              Enregistrer les taux
            </Button>
            {modifie && (
              <Button taille="sm" variante="discret" onClick={() => setSaisies(null)}>
                Annuler
              </Button>
            )}
            {confirmation.isSuccess && !modifie && (
              <span className="text-xs text-ok">Taux enregistrés.</span>
            )}
          </div>
          {confirmation.error && (
            <div className="mt-3">
              <ErrorState erreur={confirmation.error} compact />
            </div>
          )}
        </>
      )}
    </div>
  );
}

/**
 * GEN-03, GEN-05 — le document produit, et son export PDF.
 *
 * L'export est **à la demande** : le document Google reste éditable, et c'est une fois relu
 * qu'un PDF a un sens. Un second export remplace le précédent, dont le fichier part à la
 * corbeille du Drive — d'où un bouton qui reste disponible, et non un export qui disparaît
 * après le premier clic.
 *
 * Le document produit n'est **pas** recopié dans un état local : l'export rend le document mis
 * à jour, et `onExporte` le remonte là où il est déjà stocké. Une copie locale restait sur le
 * premier résultat quand une seconde génération suivait sans démontage du composant — la fiche
 * montrait alors un lien Drive vers le fichier que le remplacement venait de mettre à la
 * corbeille.
 */
function DocumentProduit({
  document: courant,
  onExporte,
}: {
  document: Document;
  onExporte: (document: Document) => void;
}) {
  const pdf = useExporterPdf();

  return (
    <Card>
      <CardHeader
        titre="Document généré"
        actions={<Badge ton="ok">{courant.statut_libelle}</Badge>}
      />
      <CardBody className="space-y-3">
        <p className="text-sm">
          {courant.lien_drive ? (
            <LienExterne href={courant.lien_drive} className="font-medium">
              {courant.nom_fichier}
            </LienExterne>
          ) : (
            <span className="font-medium text-ink">{courant.nom_fichier}</span>
          )}
        </p>

        <div className="flex flex-wrap items-center gap-3">
          <Button
            taille="sm"
            variante="secondaire"
            occupe={pdf.isPending}
            onClick={() => pdf.mutate(courant.id, { onSuccess: onExporte })}
          >
            {courant.lien_pdf ? "Réexporter en PDF" : "Exporter en PDF"}
          </Button>
          {courant.lien_pdf && (
            <LienExterne href={courant.lien_pdf} className="text-sm">
              Ouvrir le PDF
            </LienExterne>
          )}
        </div>

        {pdf.error && <ErrorState erreur={pdf.error} compact />}
      </CardBody>
    </Card>
  );
}
