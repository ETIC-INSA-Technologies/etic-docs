import { useState } from "react";
import { TAILLE_MAX_CONTEXTE } from "../api/phasage";
import {
  useAbandonnerPhasage,
  useAppliquerPhasage,
  useCompleterPhasage,
  useDeposerPhasage,
  useEtatPhasage,
  useReverifierPhasage,
} from "../hooks/usePhasage";
import {
  analyseEnAttenteDUneIssue,
  analyseFermee,
  ecartSansContrepartie,
  formaterValeurEcart,
  grouperManques,
  refusPhasageLocal,
  SANS_CONTREPARTIE_HUBSPOT,
  tonEtatAnalyse,
} from "../lib/phasage";
import { formaterDateHeure } from "../lib/format";
import type { AnalysePhasage, EcartPhasage, ManquePhasage } from "../types/api";
import { ApercuPhasage } from "./ApercuPhasage";
import { Badge } from "./Badge";
import { Button } from "./Button";
import { Card, CardBody, CardHeader, Donnee } from "./Card";
import { EtatRequete } from "./EtatRequete";
import { ErrorState } from "./ErrorState";
import { Field, Textarea } from "./Field";

/**
 * ADM-06 — dépôt et suivi du phasage depuis la vue d'une étude : un
 * `eticdocs.manage` y dispose des mêmes actions que la carte HubSpot.
 *
 * Trois partis pris tiennent cet écran :
 *
 *   • **l'analyse est asynchrone et rien ne pousse.** L'état est INTERROGÉ
 *     (`useEtatPhasage`), à cadence rapprochée tant qu'elle travaille, plus du
 *     tout dès qu'elle attend l'utilisateur ou qu'elle est terminée. L'écran
 *     n'est jamais bloqué pendant ce temps (NFR-10) ;
 *   • **rien de brut n'est montré.** Un manque désigne son champ par un chemin
 *     (`phases[0].intervenants[2].nb_jeh`) : il est traduit en langage métier.
 *     Un écart porte deux valeurs nues : elles sont montrées côte à côte, avec
 *     ce que dit le phasage et ce que dit la transaction ;
 *   • **l'attente a trois issues, et ce sont trois choix** (PHA-05), pas trois
 *     boutons alignés : chacune est présentée avec ce qu'elle suppose d'avoir
 *     fait avant et ce qu'elle coûte — seule la troisième jette le travail fait.
 */
export function PhasageEtude({ etudeId }: { etudeId: string }) {
  const etat = useEtatPhasage(etudeId);

  return (
    <EtatRequete
      // `isPending` et non `isFetching` : une interrogation de suivi ne doit pas
      // faire clignoter l'écran toutes les trois secondes.
      chargement={etat.isPending}
      erreur={etat.error}
      vide={!etat.data}
      onReessayer={() => void etat.refetch()}
      titreVide="État du phasage indisponible"
      descriptionVide="Le serveur n'a rien renvoyé pour cette étude. Réessayez dans un instant."
      lignesSquelette={4}
    >
      {etat.data &&
        (etat.data.phasage_attendu === false ? (
          <SansPhasage />
        ) : etat.data.analyse ? (
          <SuiviAnalyse
            etudeId={etudeId}
            analyse={etat.data.analyse}
            depotPossible={etat.data.depot_possible !== false}
            enInterrogation={etat.isFetching}
            onActualiser={() => void etat.refetch()}
          />
        ) : (
          <PremiereAnalyse etudeId={etudeId} />
        ))}
    </EtatRequete>
  );
}

/** Une convention cadre n'a pas de phases propres : il n'y a pas de phasage à
 *  attendre, et proposer d'en déposer un serait une invitation à se tromper. */
function SansPhasage() {
  return (
    <Card>
      <CardHeader titre="Analyse du phasage technique" />
      <CardBody>
        <p className="max-w-prose text-sm text-ink">
          Cette étude n'attend pas de phasage technique : une convention cadre n'a pas de
          phases propres. Le contenu technique est porté par les bons de commande qui s'y
          rattachent.
        </p>
      </CardBody>
    </Card>
  );
}

/** Aucune analyse n'a jamais eu lieu : ce n'est pas une erreur, c'est le point
 *  de départ de toute étude — d'où une invitation à déposer, et non un message
 *  d'échec. */
function PremiereAnalyse({ etudeId }: { etudeId: string }) {
  return (
    <Card>
      <CardHeader
        titre="Analyse du phasage technique"
        description="Le PDF du phasage est rangé dans le dossier de l'étude, puis analysé pour en extraire la synthèse, les phases avec leurs intervenants et leurs JEH, les livrables et les éléments à fournir par le client."
      />
      <CardBody>
        <p className="mb-4 max-w-prose text-sm text-muted">
          Aucune analyse n'a encore eu lieu pour cette étude. Rien n'est écrit dans le JSON
          d'étude avant votre confirmation de l'aperçu.
        </p>
        <FormulaireDepot etudeId={etudeId} libelleBouton="Déposer et lancer l'analyse" />
      </CardBody>
    </Card>
  );
}

/* -- Suivi d'une analyse --------------------------------------------------- */

function SuiviAnalyse({
  etudeId,
  analyse,
  depotPossible,
  enInterrogation,
  onActualiser,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  depotPossible: boolean;
  enInterrogation: boolean;
  onActualiser: () => void;
}) {
  const enCours = analyse.etat === "en_cours";
  const fermee = analyseFermee(analyse.etat);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader
          titre="Analyse du phasage technique"
          description={
            <>
              Document analysé : <span className="font-medium text-ink">{analyse.fichier}</span> ·
              déposé le {formaterDateHeure(analyse.created_at)}
            </>
          }
          actions={
            <>
              <Badge ton={tonEtatAnalyse(analyse.etat)}>{analyse.etat_libelle}</Badge>
              {enCours && (
                <Button taille="sm" occupe={enInterrogation} onClick={onActualiser}>
                  Actualiser
                </Button>
              )}
            </>
          }
        />
        <CardBody className="space-y-4">
          <EtatCourant analyse={analyse} />

          {/* L'abandon n'est pas une des trois issues : il ferme l'analyse sans
              rien appliquer, et se tient donc à l'écart des actions qui la font
              avancer. Il reste possible tant qu'elle est ouverte. */}
          {!fermee && <Abandon etudeId={etudeId} enCours={enCours} />}
        </CardBody>
      </Card>

      {analyseEnAttenteDUneIssue(analyse.etat) && (
        <TroisIssues etudeId={etudeId} analyse={analyse} />
      )}

      {analyse.etat === "prete" && analyse.apercu && (
        <>
          <ApercuPhasage apercu={analyse.apercu} />
          <Confirmation etudeId={etudeId} />
        </>
      )}

      {fermee && depotPossible && (
        <Card>
          <CardHeader
            titre="Nouvelle analyse"
            description="Cette étude n'a plus d'analyse ouverte : un nouveau dépôt en commence une autre, sans toucher à celle-ci."
          />
          <CardBody>
            <FormulaireDepot etudeId={etudeId} libelleBouton="Déposer et lancer une analyse" />
          </CardBody>
        </Card>
      )}

      <Suivi analyse={analyse} />
    </div>
  );
}

/** Ce que l'état courant veut dire, et ce qu'il appelle — une phrase par état,
 *  jamais le code machine. */
function EtatCourant({ analyse }: { analyse: AnalysePhasage }) {
  const manques = analyse.manques ?? [];
  const ecarts = analyse.ecarts ?? [];
  // Le contrôle de cohérence n'a pas pu avoir lieu : une liste d'écarts vide
  // n'y veut PAS dire « aucun écart », et le taire ferait confirmer sans filet.
  const crmInjoignable = analyse.erreur?.code === "hubspot_indisponible";

  switch (analyse.etat) {
    case "en_cours":
      return (
        <p role="status" className="max-w-prose text-sm text-ink">
          L'analyse est en cours : le document a été transmis au fournisseur d'IA. Elle aboutit
          en général en moins de deux minutes, et cet écran se met à jour tout seul — vous
          pouvez le quitter et y revenir.
        </p>
      );

    case "incomplete":
      return (
        <div className="space-y-3">
          <p className="max-w-prose text-sm text-ink">
            L'analyse a abouti, mais le document ne dit pas tout ce que le JSON d'étude attend.
            Rien n'a été inventé : ce qui manque est listé tel quel.
          </p>
          <Manques manques={manques} />
        </div>
      );

    case "en_attente":
      return (
        <div className="space-y-3">
          {crmInjoignable ? (
            <div className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
              <p className="max-w-prose text-sm text-ink">{analyse.erreur?.message}</p>
              <p className="mt-1 max-w-prose text-xs text-muted">
                Ce n'est pas une analyse sans écart : le contrôle de cohérence avec la
                transaction n'a pas pu avoir lieu, et rien ne dit si le phasage s'en écarte.
                Revérifiez quand HubSpot répond de nouveau.
              </p>
            </div>
          ) : (
            <p className="max-w-prose text-sm text-ink">
              Le résultat est complet, mais il s'écarte de la transaction HubSpot. Rien n'est
              appliqué tant que l'écart demeure ; le travail déjà fait est conservé.
            </p>
          )}
          {ecarts.length > 0 && <Ecarts ecarts={ecarts} />}
          {manques.length > 0 && <Manques manques={manques} />}
        </div>
      );

    case "prete":
      return (
        <p className="max-w-prose text-sm text-ink">
          Le résultat est complet et concorde avec la transaction. Vérifiez l'aperçu ci-dessous :
          rien n'est écrit tant que vous ne confirmez pas.
        </p>
      );

    case "appliquee":
      return (
        <p className="max-w-prose text-sm text-ok">
          Analyse appliquée le {formaterDateHeure(analyse.applique_le)}. Les blocs de provenance
          phasage du JSON d'étude en sont issus ; les documents déjà générés n'ont pas été
          modifiés.
        </p>
      );

    case "abandonnee":
      return (
        <p className="max-w-prose text-sm text-muted">
          Analyse abandonnée. Rien n'a été écrit dans le JSON d'étude ; le document et le
          résultat sont conservés pour la traçabilité.
        </p>
      );

    default:
      // `echouee`, et tout état que le serveur ajouterait : son libellé est déjà
      // affiché en badge, et son message d'erreur est rédigé pour être lu.
      return (
        <div className="space-y-2">
          {analyse.erreur ? (
            <div role="alert" className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
              <p className="max-w-prose text-sm text-ink">{analyse.erreur.message}</p>
            </div>
          ) : null}
          <p className="max-w-prose text-sm text-muted">
            Rien n'a été écrit dans le JSON d'étude. Un nouveau dépôt relance une analyse.
          </p>
        </div>
      );
  }
}

/* -- Manques et écarts ----------------------------------------------------- */

/** PHA-02 — ce que le document ne dit pas, groupé par ce que cela concerne.
 *  Le chemin brut du champ ne sort jamais : il n'a de sens que pour un développeur. */
function Manques({ manques }: { manques: ManquePhasage[] }) {
  const groupes = grouperManques(manques);
  if (groupes.length === 0) return null;

  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
        {manques.length === 1 ? "Information manquante" : `${manques.length} informations manquantes`}
      </h3>
      <ul className="space-y-2">
        {groupes.map((groupe) => (
          <li key={groupe.titre} className="rounded-md border border-line px-3 py-2">
            <p className="text-sm font-medium text-ink">{groupe.titre}</p>
            <ul className="mt-1 space-y-1">
              {groupe.manques.map((manque) => (
                <li key={manque.chemin} className="text-sm text-muted">
                  <span className="text-ink">{manque.libelle}</span> — {manque.raison}
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** PHA-04 — les écarts, chacun avec ses deux valeurs côte à côte : ce que le
 *  phasage dit, ce que la transaction dit. Le libellé de l'écart est rédigé par
 *  le serveur, comme pour une incohérence. */
function Ecarts({ ecarts }: { ecarts: EcartPhasage[] }) {
  return (
    <div>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
        {ecarts.length === 1 ? "Écart avec la transaction" : `${ecarts.length} écarts avec la transaction`}
      </h3>
      <ul className="space-y-3">
        {ecarts.map((ecart, index) => (
          <li key={`${ecart.ecart}-${index}`} className="rounded-md border border-line px-3 py-2">
            <p className="text-sm font-medium text-ink">{ecart.ecart_libelle}</p>
            <table className="mt-1 text-sm">
              <thead>
                <tr className="text-xs text-muted">
                  <th scope="col" className="pr-4 text-left font-medium">
                    Phasage analysé
                  </th>
                  <th scope="col" className="text-left font-medium">
                    Transaction HubSpot
                  </th>
                </tr>
              </thead>
              <tbody>
                <tr className="align-baseline">
                  <td className="pr-4 text-ink">
                    {formaterValeurEcart(ecart.ecart, ecart.valeurs?.["etic_docs"])}
                  </td>
                  <td className="text-ink">
                    {ecartSansContrepartie(ecart)
                      ? SANS_CONTREPARTIE_HUBSPOT
                      : formaterValeurEcart(ecart.ecart, ecart.valeurs?.["hubspot"])}
                  </td>
                </tr>
              </tbody>
            </table>
          </li>
        ))}
      </ul>
    </div>
  );
}

/* -- Les trois issues de l'attente (PHA-05) -------------------------------- */

/**
 * Trois issues, présentées comme trois CHOIX : chacune porte ce qu'elle suppose
 * d'avoir fait avant, ce qu'elle coûte et ce qu'elle préserve. Alignées en
 * boutons, elles se vaudraient — or la troisième jette le travail fait et les
 * deux premières le gardent, et seule la deuxième appelle le fournisseur d'IA.
 */
function TroisIssues({ etudeId, analyse }: { etudeId: string; analyse: AnalysePhasage }) {
  return (
    <Card>
      <CardHeader
        titre="Sortir de l'attente"
        description="Trois façons de reprendre, sans perdre le travail déjà fait — sauf la dernière, qui repart d'un autre document."
      />
      <ol className="divide-y divide-line">
        <li className="px-4 py-4">
          <Reverifier etudeId={etudeId} etat={analyse.etat} />
        </li>
        <li className="px-4 py-4">
          <Completer etudeId={etudeId} analyse={analyse} />
        </li>
        <li className="px-4 py-4">
          <ReprendreDeZero etudeId={etudeId} />
        </li>
      </ol>
    </Card>
  );
}

/**
 * La revérification recontrôle le RÉSULTAT CONSERVÉ, sans rien redemander à
 * l'IA. Ce qu'elle peut lever dépend donc de l'état :
 *
 *   • `en_attente`, c'est l'issue attendue — l'écart vient de la transaction,
 *     corrigée dans HubSpot, et le recontrôle en prend acte ;
 *   • `incomplete`, ce qui manque vient du DOCUMENT : la recontrôler ne peut
 *     rien y ajouter. Le serveur l'accepte, mais l'intitulé ne doit pas faire
 *     croire le contraire — c'est le complément qui lève un manque.
 */
function Reverifier({ etudeId, etat }: { etudeId: string; etat: string }) {
  const reverification = useReverifierPhasage(etudeId);
  const ecartAvecLeCrm = etat === "en_attente";
  return (
    <Issue
      titre={
        ecartAvecLeCrm ? "Corriger HubSpot, puis revérifier" : "Revérifier le résultat conservé"
      }
      description={
        ecartAvecLeCrm
          ? "La transaction a été corrigée — un contact associé avec le libellé « Intervenant.e », un nombre de JEH, un montant. Le résultat conservé est recontrôlé tel quel, sans nouvel appel au fournisseur d'IA, donc sans coût ni risque de réponse différente."
          : "Ce qui manque vient du document, pas de la transaction : un recontrôle ne l'ajoutera donc pas. Il ne sert ici qu'à reprendre la main après une correction faite ailleurs dans l'étude — pour lever un manque, complétez par un contexte."
      }
      erreur={reverification.error}
    >
      <Button
        variante="primaire"
        taille="sm"
        occupe={reverification.isPending}
        onClick={() => reverification.mutate()}
      >
        Revérifier la cohérence
      </Button>
    </Issue>
  );
}

function Completer({ etudeId, analyse }: { etudeId: string; analyse: AnalysePhasage }) {
  const complement = useCompleterPhasage(etudeId);
  const [texte, setTexte] = useState("");
  const contexte = texte.trim();

  return (
    <Issue
      titre="Compléter par un contexte"
      description="Ce que le document ne dit pas, mais que vous savez : une date de phase, la répartition des JEH, le nom complet d'un intervenant. Le fournisseur d'IA reprend le résultat conservé et le document à la lumière de ce texte — c'est un nouvel appel, et l'analyse repasse en cours."
      erreur={complement.error}
    >
      <div className="space-y-2">
        <ContextesDeja contextes={analyse.contextes ?? []} />
        <Field
          libelle="Contexte complémentaire"
          indice={`${contexte.length} / ${TAILLE_MAX_CONTEXTE} caractères`}
        >
          {(id) => (
            <Textarea
              id={id}
              rows={4}
              value={texte}
              maxLength={TAILLE_MAX_CONTEXTE}
              disabled={complement.isPending}
              placeholder="La phase 2 se déroule du 3 au 28 mars ; les JEH y sont répartis à parts égales entre les deux intervenants."
              onChange={(e) => setTexte(e.target.value)}
            />
          )}
        </Field>
        <Button
          variante="primaire"
          taille="sm"
          disabled={contexte === ""}
          occupe={complement.isPending}
          onClick={() => complement.mutate(contexte, { onSuccess: () => setTexte("") })}
        >
          Relancer avec ce contexte
        </Button>
      </div>
    </Issue>
  );
}

/** Les contextes déjà fournis : sans eux, on redemande à l'IA ce qu'on lui a
 *  déjà dit, sans savoir qu'elle ne l'a pas retenu. */
function ContextesDeja({ contextes }: { contextes: { texte: string; ajoute_le?: string | null }[] }) {
  if (contextes.length === 0) return null;
  return (
    <div className="rounded-md border border-line bg-canvas/60 px-3 py-2">
      <p className="text-xs font-medium text-muted">
        {contextes.length === 1 ? "Contexte déjà fourni" : "Contextes déjà fournis"}
      </p>
      <ul className="mt-1 space-y-1">
        {contextes.map((contexte, index) => (
          <li key={index} className="text-sm text-ink">
            <span className="text-pretty">{contexte.texte}</span>
            {contexte.ajoute_le && (
              <span className="ml-2 text-xs text-muted">{formaterDateHeure(contexte.ajoute_le)}</span>
            )}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ReprendreDeZero({ etudeId }: { etudeId: string }) {
  return (
    <Issue
      titre="Reprendre de zéro avec un autre document"
      description="Le phasage lui-même était à corriger. L'analyse en cours est abandonnée — son résultat et ses contextes sont perdus pour la suite, mais conservés en traçabilité — et une nouvelle commence sur le document déposé."
    >
      <FormulaireDepot etudeId={etudeId} reprise libelleBouton="Abandonner et repartir de ce PDF" />
    </Issue>
  );
}

/** Une issue : ce qu'elle suppose, ce qu'elle fait, et son contrôle. */
function Issue({
  titre,
  description,
  erreur,
  children,
}: {
  titre: string;
  description: string;
  erreur?: unknown;
  children: React.ReactNode;
}) {
  return (
    <div className="grid gap-3 lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]">
      <div className="min-w-0">
        <h3 className="text-sm font-semibold text-ink">{titre}</h3>
        <p className="mt-1 max-w-prose text-xs text-muted">{description}</p>
      </div>
      <div className="min-w-0 space-y-2">
        {children}
        {erreur ? <ErrorState erreur={erreur} compact /> : null}
      </div>
    </div>
  );
}

/* -- Dépôt, confirmation, abandon ------------------------------------------ */

/**
 * Dépôt d'un PDF, avec ou sans reprise de zéro.
 *
 * Les contrôles de forme sont faits AVANT l'envoi — un fichier qui n'est pas un
 * PDF ou qui dépasse la taille admise ne part pas. Ici, aucun lien n'est en jeu ;
 * c'est l'aller-retour, et le temps de l'utilisateur, qui sont épargnés.
 */
function FormulaireDepot({
  etudeId,
  reprise = false,
  libelleBouton,
}: {
  etudeId: string;
  reprise?: boolean;
  libelleBouton: string;
}) {
  const depot = useDeposerPhasage(etudeId);
  const [fichier, setFichier] = useState<File | null>(null);
  const [refus, setRefus] = useState<string | null>(null);

  async function envoyer() {
    if (!fichier) return;
    const refusLocal = await refusPhasageLocal(fichier);
    setRefus(refusLocal);
    if (refusLocal) return;
    const formulaire = new FormData();
    formulaire.append("fichier", fichier);
    formulaire.append("etude_id", etudeId);
    if (reprise) formulaire.append("reprise", "true");
    depot.mutate(formulaire, { onSuccess: () => setFichier(null) });
  }

  return (
    <div className="space-y-2">
      <Field libelle="Phasage technique (PDF, 20 Mo au plus)">
        {(id) => (
          <input
            id={id}
            type="file"
            accept=".pdf,application/pdf"
            disabled={depot.isPending}
            className="w-full text-sm text-ink file:mr-3 file:rounded-md file:border file:border-line file:bg-canvas file:px-3 file:py-1.5 file:text-sm file:text-ink"
            onChange={(e) => {
              setFichier(e.target.files?.[0] ?? null);
              setRefus(null);
            }}
          />
        )}
      </Field>

      {refus && (
        <p role="alert" className="text-sm text-danger">
          {refus}
        </p>
      )}
      {depot.error ? <ErrorState erreur={depot.error} compact /> : null}

      <Button
        variante="primaire"
        taille="sm"
        disabled={fichier === null}
        occupe={depot.isPending}
        onClick={() => void envoyer()}
      >
        {libelleBouton}
      </Button>
    </div>
  );
}

/**
 * PHA-06 — la confirmation, sous l'aperçu et non au-dessus : on confirme ce
 * qu'on vient de lire. Elle dit ce qu'elle REMPLACE, parce que c'est un
 * remplacement intégral et non une fusion.
 */
function Confirmation({ etudeId }: { etudeId: string }) {
  const application = useAppliquerPhasage(etudeId);

  return (
    <div className="rounded-lg border border-accent/40 bg-accent/5 px-4 py-3">
      <p className="text-sm font-semibold text-ink">Avant de confirmer</p>
      <p className="mt-1 max-w-prose text-sm text-ink">
        Confirmer remplace intégralement, dans le JSON d'étude, la synthèse, les phases et leurs
        intervenants, les livrables et les éléments à fournir par le client par ce qui est
        affiché ci-dessus. Le reste du JSON — identité de l'étude, montants, dates, personnes —
        n'est pas touché, et les documents déjà générés ne sont pas modifiés.
      </p>
      <p className="mt-1 max-w-prose text-xs text-muted">
        Une correction faite à la main sur ces blocs sera donc remplacée. L'application est
        journalisée.
      </p>

      {application.error ? (
        <div className="mt-3">
          <ErrorState erreur={application.error} compact />
        </div>
      ) : null}

      <div className="mt-3">
        <Button
          variante="primaire"
          occupe={application.isPending}
          onClick={() => application.mutate()}
        >
          Confirmer et appliquer au JSON d'étude
        </Button>
      </div>
    </div>
  );
}

/** Ferme l'analyse ouverte sans rien écrire. Deux temps : l'action, puis sa
 *  confirmation — c'est le seul geste de cet écran qui perd du travail. */
function Abandon({ etudeId, enCours }: { etudeId: string; enCours: boolean }) {
  const abandon = useAbandonnerPhasage(etudeId);
  const [demande, setDemande] = useState(false);

  return (
    <div className="border-t border-line pt-3">
      {demande ? (
        <div className="flex flex-wrap items-center gap-2">
          <p className="max-w-prose text-sm text-ink">
            Abandonner cette analyse ? Rien ne sera écrit dans le JSON d'étude.
            {enCours
              ? " L'analyse est encore en cours : si elle aboutit malgré tout, son résultat ne sera pas retenu."
              : ""}
          </p>
          <Button
            taille="sm"
            variante="secondaire"
            occupe={abandon.isPending}
            onClick={() => abandon.mutate(undefined, { onSuccess: () => setDemande(false) })}
          >
            Oui, abandonner
          </Button>
          <Button taille="sm" variante="discret" onClick={() => setDemande(false)}>
            Revenir
          </Button>
        </div>
      ) : (
        <Button taille="sm" variante="discret" onClick={() => setDemande(true)}>
          Abandonner l'analyse
        </Button>
      )}
      {abandon.error ? (
        <div className="mt-2">
          <ErrorState erreur={abandon.error} compact />
        </div>
      ) : null}
    </div>
  );
}

/** PHA-07 — la trace : quel modèle, combien d'appels, quels contextes. Discret,
 *  mais présent : c'est ce qui permet de comprendre après coup ce qui a été
 *  demandé au fournisseur, et ce que chaque relance a coûté. */
function Suivi({ analyse }: { analyse: AnalysePhasage }) {
  const contextes = analyse.contextes ?? [];
  return (
    <Card>
      <CardHeader titre="Suivi de l'analyse" />
      <dl className="grid grid-cols-2 gap-4 px-4 py-4 sm:grid-cols-4">
        <Donnee libelle="Dernière évolution">{formaterDateHeure(analyse.updated_at)}</Donnee>
        <Donnee libelle="Appels au fournisseur">{analyse.nb_appels_ia}</Donnee>
        <Donnee libelle="Modèle">{analyse.modele ?? "—"}</Donnee>
        <Donnee libelle="Contextes fournis">{contextes.length}</Donnee>
      </dl>
      {contextes.length > 0 && (
        <CardBody className="border-t border-line">
          <ContextesDeja contextes={contextes} />
        </CardBody>
      )}
    </Card>
  );
}
