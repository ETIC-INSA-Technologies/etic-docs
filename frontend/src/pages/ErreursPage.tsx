import { Fragment, useState } from "react";
import type { MouseEvent } from "react";
import { Badge, type TonBadge } from "../components/Badge";
import { Button } from "../components/Button";
import { Card } from "../components/Card";
import { ChampRecherche } from "../components/ChampRecherche";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { ErrorState } from "../components/ErrorState";
import { EtatRequete } from "../components/EtatRequete";
import { Field, Select } from "../components/Field";
import { IconeChevron } from "../components/Icones";
import { ModaleConfirmation } from "../components/ModaleConfirmation";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { Table, Td, Th, Tr, TrDetail } from "../components/Table";
import { useErreurs, useMarquerErreursTraitees } from "../hooks/useErreurs";
import { useParametresListe, useRecadrerPage } from "../hooks/useParametresListe";
import { formaterDateHeure } from "../lib/format";
import {
  DOMAINES_ERREUR,
  NIVEAUX_ERREUR,
  SERVICES_ERREUR,
  libelleDomaineErreur,
  libelleNiveauErreur,
  libelleServiceErreur,
} from "../lib/libelles";
import { estActivationLigne } from "../lib/ligne";
import type {
  DomaineErreur,
  ErreurJournal,
  NiveauErreur,
  ParamsErreurs,
  ServiceErreur,
  TriErreurs,
} from "../types/api";

const CLES_TRI: readonly TriErreurs[] = [
  "derniere_occurrence",
  "premiere_occurrence",
  "occurrences",
  "niveau",
  "domaine",
  "service",
];

/** État affiché, tel qu'il vit dans l'URL (`?etat=`) : les ouvertes par défaut. */
type Etat = "" | "traitees" | "toutes";
const TRAITEE_PAR_ETAT: Record<Etat, boolean | undefined> = {
  "": false,
  traitees: true,
  toutes: undefined,
};

const TONS_NIVEAU: Record<NiveauErreur, TonBadge> = {
  warning: "warn",
  error: "accent",
  critical: "accent",
};

/**
 * Journal des erreurs : tout avertissement ou erreur du serveur, regroupé tant qu'il
 * n'est pas traité, avec deux étiquettes — le domaine qui l'a émis et le service externe
 * en cause — qui servent de filtres. Distinct du journal d'audit, réservé aux actions.
 *
 * Un clic sur une ligne déplie le détail (contexte et trace de la dernière occurrence).
 */
export function ErreursPage() {
  const liste = useParametresListe(CLES_TRI, {
    tri: "derniere_occurrence",
    sens: "desc",
    limit: 50,
  });
  const { params } = liste;
  const [depliee, setDepliee] = useState<number | null>(null);
  const [toutMarquer, setToutMarquer] = useState(false);

  const etatLu = params.get("etat");
  const etat: Etat = etatLu === "traitees" || etatLu === "toutes" ? etatLu : "";
  const saisie = {
    niveau: (params.get("niveau") ?? "") as NiveauErreur | "",
    domaine: (params.get("domaine") ?? "") as DomaineErreur | "",
    service: (params.get("service") ?? "") as ServiceErreur | "",
    recherche: params.get("recherche") ?? "",
  };
  const filtresActifs =
    etat !== "" ||
    saisie.niveau !== "" ||
    saisie.domaine !== "" ||
    saisie.service !== "" ||
    saisie.recherche !== "";

  const filtres: ParamsErreurs = {
    traitee: TRAITEE_PAR_ETAT[etat],
    niveau: saisie.niveau || undefined,
    domaine: saisie.domaine || undefined,
    service: saisie.service || undefined,
    recherche: saisie.recherche || undefined,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };

  const erreurs = useErreurs(filtres);
  useRecadrerPage(liste, erreurs.isPlaceholderData ? undefined : erreurs.data);
  const marquer = useMarquerErreursTraitees();

  // « Tout marquer traité » vaut pour les erreurs ouvertes des filtres affichés.
  const ouvertesAffichees = etat === "" ? (erreurs.data?.total ?? 0) : 0;

  function basculerLigne(evenement: MouseEvent, id: number) {
    if (!estActivationLigne(evenement)) return;
    setDepliee((actuelle) => (actuelle === id ? null : id));
  }

  function marquerTout() {
    marquer.mutate(
      {
        niveau: saisie.niveau || null,
        domaine: saisie.domaine || null,
        service: saisie.service || null,
        recherche: saisie.recherche || null,
      },
      { onSuccess: () => setToutMarquer(false) },
    );
  }

  return (
    <>
      <PageHeader
        titre="Journal des erreurs"
        description="Avertissements et erreurs du serveur, regroupés tant qu'ils ne sont pas traités. Purgés 90 jours après leur dernière occurrence."
        actions={
          ouvertesAffichees > 0 && (
            <Button
              variante="secondaire"
              onClick={() => {
                marquer.reset();
                setToutMarquer(true);
              }}
            >
              Tout marquer traité
            </Button>
          )
        }
      />

      <OutilsListe
        total={erreurs.data?.total}
        offset={liste.offset}
        nombre={erreurs.data?.items.length ?? 0}
        limit={liste.limit}
        onChangerLimit={liste.definirLimit}
        filtres={
          <ChampRecherche
            liste={liste}
            placeholder="Rechercher un message…"
            filtresActifs={filtresActifs}
          >
            <FiltreListe
              libelle="État"
              largeur="w-36"
              valeur={etat}
              onChanger={(valeur) => liste.definirFiltre("etat", valeur)}
              options={[
                ["", "Ouvertes"],
                ["traitees", "Traitées"],
                ["toutes", "Toutes"],
              ]}
            />
            <FiltreListe
              libelle="Gravité"
              largeur="w-40"
              valeur={saisie.niveau}
              onChanger={(valeur) => liste.definirFiltre("niveau", valeur)}
              options={[
                ["", "Toutes gravités"],
                ...NIVEAUX_ERREUR.map((n) => [n, libelleNiveauErreur(n)] as const),
              ]}
            />
            <FiltreListe
              libelle="Domaine"
              largeur="w-52"
              valeur={saisie.domaine}
              onChanger={(valeur) => liste.definirFiltre("domaine", valeur)}
              options={[
                ["", "Tous les domaines"],
                ...DOMAINES_ERREUR.map((d) => [d, libelleDomaineErreur(d)] as const),
              ]}
            />
            <FiltreListe
              libelle="Service"
              largeur="w-48"
              valeur={saisie.service}
              onChanger={(valeur) => liste.definirFiltre("service", valeur)}
              options={[
                ["", "Tous les services"],
                ...SERVICES_ERREUR.map((s) => [s, libelleServiceErreur(s)] as const),
              ]}
            />
          </ChampRecherche>
        }
      />

      {marquer.isError && !toutMarquer && (
        <div className="mb-3">
          <ErrorState erreur={marquer.error} compact />
        </div>
      )}

      <Card>
        <EtatRequete
          chargement={erreurs.isPending}
          erreur={erreurs.error}
          vide={(erreurs.data?.items.length ?? 0) === 0}
          onReessayer={() => void erreurs.refetch()}
          titreVide={etat === "" && !filtresActifs ? "Aucune erreur ouverte" : "Aucune erreur"}
          descriptionVide={
            filtresActifs ? "Aucune erreur ne correspond à ces filtres." : "Tout fonctionne."
          }
          lignesSquelette={8}
        >
          <Table dense>
            <thead>
              <tr>
                <EnTeteTriable
                  libelle="Dernière"
                  cle="derniere_occurrence"
                  etat={liste}
                  onTrier={liste.trierPar}
                />
                <EnTeteTriable
                  libelle="Gravité"
                  cle="niveau"
                  etat={liste}
                  onTrier={liste.trierPar}
                />
                <EnTeteTriable
                  libelle="Domaine"
                  cle="domaine"
                  etat={liste}
                  onTrier={liste.trierPar}
                />
                <Th className="text-left">Message</Th>
                <EnTeteTriable
                  libelle="Occurrences"
                  cle="occurrences"
                  etat={liste}
                  onTrier={liste.trierPar}
                  className="text-right"
                />
                <Th aria-label="Traitement" />
              </tr>
            </thead>
            <tbody>
              {(erreurs.data?.items ?? []).map((erreur) => {
                const ouverte = depliee === erreur.id;
                return (
                  <Fragment key={erreur.id}>
                    <Tr
                      depliee={ouverte}
                      onClick={(e) => basculerLigne(e, erreur.id)}
                      title={ouverte ? "Replier le détail" : "Déplier le détail"}
                    >
                      <Td className="whitespace-nowrap text-muted">
                        <span className="inline-flex items-center gap-2">
                          <IconeChevron
                            taille={14}
                            className={`shrink-0 transition-transform ${
                              ouverte ? "rotate-90 text-accent-fort" : "text-muted"
                            }`}
                          />
                          {formaterDateHeure(erreur.derniere_occurrence)}
                        </span>
                      </Td>
                      <Td>
                        <Badge ton={TONS_NIVEAU[erreur.niveau]}>{erreur.niveau_libelle}</Badge>
                      </Td>
                      <Td>
                        <span className="inline-flex flex-wrap gap-1">
                          <Badge ton="info">{erreur.domaine_libelle}</Badge>
                          {erreur.service_libelle && (
                            <Badge ton="neutre">{erreur.service_libelle}</Badge>
                          )}
                        </span>
                      </Td>
                      <Td className="max-w-md">
                        <span className="line-clamp-2 break-words text-ink">{erreur.message}</span>
                      </Td>
                      <Td className="text-right tabular-nums">{erreur.occurrences}</Td>
                      <Td className="whitespace-nowrap text-right">
                        {erreur.traitee_le ? (
                          <span className="text-xs text-muted">Traitée</span>
                        ) : (
                          <Button
                            variante="discret"
                            taille="sm"
                            occupe={
                              marquer.isPending && marquer.variables?.ids?.includes(erreur.id)
                            }
                            onClick={() => marquer.mutate({ ids: [erreur.id] })}
                          >
                            Marquer traitée
                          </Button>
                        )}
                      </Td>
                    </Tr>
                    {ouverte && (
                      <TrDetail colonnes={6}>
                        <DetailErreur erreur={erreur} />
                      </TrDetail>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </Table>

          <Pagination
            total={erreurs.data?.total ?? 0}
            limit={liste.limit}
            offset={liste.offset}
            onChangerOffset={liste.definirOffset}
          />
        </EtatRequete>
      </Card>

      {toutMarquer && (
        <ModaleConfirmation
          titre="Tout marquer traité"
          message={
            ouvertesAffichees === 1
              ? "Marquer traitée l'erreur ouverte de la liste ?"
              : `Marquer traitées les ${ouvertesAffichees} erreurs ouvertes de la liste ?`
          }
          details="Une erreur qui se reproduit reviendra comme une nouvelle erreur."
          libelleConfirmer="Marquer traité"
          occupe={marquer.isPending}
          erreur={marquer.error}
          onConfirmer={marquerTout}
          onAnnuler={() => setToutMarquer(false)}
        />
      )}
    </>
  );
}

function FiltreListe({
  libelle,
  largeur,
  valeur,
  options,
  onChanger,
}: {
  libelle: string;
  largeur: string;
  valeur: string;
  options: readonly (readonly [string, string])[];
  onChanger: (valeur: string) => void;
}) {
  return (
    <div className={largeur}>
      <Field libelle={libelle} invisible>
        {(id) => (
          <Select id={id} value={valeur} onChange={(e) => onChanger(e.target.value)}>
            {options.map(([cle, texte]) => (
              <option key={cle} value={cle}>
                {texte}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </div>
  );
}

/** Panneau déplié : où et quand, puis contexte et trace de la dernière occurrence,
 *  déjà masqués par le serveur. */
function DetailErreur({ erreur }: { erreur: ErreurJournal }) {
  return (
    <div className="grid gap-3 text-sm lg:grid-cols-[minmax(0,1fr)_minmax(0,2fr)]">
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] content-start gap-x-3 gap-y-1 text-xs">
        <dt className="text-muted">Message</dt>
        <dd className="break-words">{erreur.message}</dd>
        <dt className="text-muted">Origine</dt>
        <dd className="font-mono break-all">
          {erreur.logger}
          {erreur.source ? ` · ${erreur.source}` : ""}
        </dd>
        <dt className="text-muted">Code</dt>
        <dd className="font-mono">{erreur.code ?? "—"}</dd>
        <dt className="text-muted">Première</dt>
        <dd>{formaterDateHeure(erreur.premiere_occurrence)}</dd>
        <dt className="text-muted">Corrélation</dt>
        <dd className="font-mono break-all">{erreur.correlation_id ?? "—"}</dd>
        {erreur.traitee_le && (
          <>
            <dt className="text-muted">Traitée</dt>
            <dd>
              {formaterDateHeure(erreur.traitee_le)}
              {erreur.traitee_par ? (
                <span className="font-mono"> · {erreur.traitee_par}</span>
              ) : null}
            </dd>
          </>
        )}
      </dl>
      <div className="grid min-w-0 gap-3">
        <div>
          <p className="mb-1 text-xs font-medium text-muted">Contexte</p>
          {erreur.details ? (
            <pre className="max-h-60 overflow-auto rounded-md border border-line bg-surface p-3 font-mono text-xs">
              {JSON.stringify(erreur.details, null, 2)}
            </pre>
          ) : (
            <p className="text-xs text-muted">Aucun contexte.</p>
          )}
        </div>
        {erreur.trace && (
          <div>
            <p className="mb-1 text-xs font-medium text-muted">Trace</p>
            <pre className="max-h-80 overflow-auto rounded-md border border-line bg-surface p-3 font-mono text-xs whitespace-pre">
              {erreur.trace}
            </pre>
          </div>
        )}
      </div>
    </div>
  );
}
