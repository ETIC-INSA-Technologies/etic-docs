import type { MouseEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Badge } from "../components/Badge";
import { Card } from "../components/Card";
import { CellulesColonnes, EnTetesColonnes } from "../components/Colonnes";
import { EnTeteTriable } from "../components/EnTeteTriable";
import { EtatRequete } from "../components/EtatRequete";
import { OutilsListe } from "../components/OutilsListe";
import { PageHeader } from "../components/PageHeader";
import { Pagination } from "../components/Pagination";
import { SelecteurColonnes } from "../components/SelecteurColonnes";
import { Table, Td, Tr } from "../components/Table";
import { useColonnes, type Colonne } from "../hooks/useColonnes";
import { useIncoherences } from "../hooks/useIncoherences";
import { useParametresListe, useRecadrerPage } from "../hooks/useParametresListe";
import { libelleEtude } from "../lib/etudes";
import { estActivationLigne } from "../lib/ligne";
import { formaterDateHeure } from "../lib/format";
import type { Incoherence, ParamsIncoherences, TriIncoherences } from "../types/api";

/** Colonnes triables, telles que le contrat les accepte (`?tri=`). */
const CLES_TRI: readonly TriIncoherences[] = [
  "detectee_at",
  "nature",
  "etude_numero",
  "hubspot_deal_id",
  "levee_at",
];

/** Colonnes facultatives — la nature, elle, est toujours là. */
const COLONNES: Colonne<Incoherence, TriIncoherences>[] = [
  {
    cle: "etude",
    libelle: "Étude",
    tri: "etude_numero",
    rendu: (incoherence) =>
      incoherence.etude_id ? (
        <Link to={`/etudes/${incoherence.etude_id}`}>
          {libelleEtude(incoherence.etude_numero, incoherence.etude_id)}
        </Link>
      ) : (
        <span className="text-muted">—</span>
      ),
  },
  {
    cle: "hubspot_deal_id",
    libelle: "Transaction HubSpot",
    tri: "hubspot_deal_id",
    rendu: (incoherence) => incoherence.hubspot_deal_id,
    classe: "font-mono text-xs text-muted",
  },
  {
    cle: "message",
    libelle: "À corriger dans HubSpot",
    // Rédigé par le serveur à la lecture : rien à trier.
    rendu: (incoherence) => incoherence.message,
    classe: "max-w-md text-sm",
  },
  {
    cle: "detectee_at",
    libelle: "Détectée le",
    tri: "detectee_at",
    rendu: (incoherence) => formaterDateHeure(incoherence.detectee_at),
    classe: "whitespace-nowrap text-muted",
  },
  {
    cle: "verifiee_at",
    libelle: "Vérifiée le",
    rendu: (incoherence) => formaterDateHeure(incoherence.verifiee_at),
    classe: "whitespace-nowrap text-muted",
  },
  {
    cle: "etat",
    libelle: "État",
    tri: "levee_at",
    rendu: (incoherence) =>
      incoherence.levee_at ? (
        <Badge ton="ok" title={`Levée le ${formaterDateHeure(incoherence.levee_at)}`}>
          Levée
        </Badge>
      ) : (
        <Badge ton="warn">Ouverte</Badge>
      ),
  },
];

const VISIBLES_PAR_DEFAUT = ["etude", "hubspot_deal_id", "message", "detectee_at", "etat"];

/**
 * Incohérences entre les études et leurs transactions HubSpot (cahier §5.1.1).
 *
 * Écran en LECTURE SEULE : chaque ligne dit quoi corriger DANS HUBSPOT, ou, si
 * HubSpot est juste, que l'étude peut le suivre — correction proposée sur la
 * carte HubSpot de la transaction. L'incohérence disparaît d'elle-même à la
 * vérification suivante — ouverture de la carte ou resynchronisation.
 *
 * Un clic sur une ligne ouvre l'étude concernée, quand il y en a une.
 */
export function IncoherencesPage() {
  const liste = useParametresListe(CLES_TRI, { tri: "detectee_at", sens: "desc", limit: 25 });
  const naviguer = useNavigate();
  const toutes = liste.params.get("toutes") === "1";

  const filtres: ParamsIncoherences = {
    ouvertes_seulement: !toutes,
    tri: liste.tri,
    sens: liste.sens,
    limit: liste.limit,
    offset: liste.offset,
  };
  const incoherences = useIncoherences(filtres);
  useRecadrerPage(liste, incoherences.isPlaceholderData ? undefined : incoherences.data);

  const { colonnesActives, selecteur } = useColonnes("incoherences", COLONNES, VISIBLES_PAR_DEFAUT);

  function ouvrir(evenement: MouseEvent<HTMLTableRowElement>, incoherence: Incoherence) {
    if (!incoherence.etude_id || !estActivationLigne(evenement)) return;
    naviguer(`/etudes/${incoherence.etude_id}`);
  }

  return (
    <>
      <PageHeader
        titre="Incohérences"
        description="Écarts entre une étude et sa transaction HubSpot : identifiant en double, transaction renommée, type de contrat contradictoire. Ils se corrigent dans HubSpot et disparaissent d'eux-mêmes à la vérification suivante."
      />

      <OutilsListe
        total={incoherences.data?.total}
        offset={liste.offset}
        nombre={incoherences.data?.items.length ?? 0}
        limit={liste.limit}
        onChangerLimit={liste.definirLimit}
        filtres={
          <label className="flex h-9 items-center gap-2 px-1 text-sm text-ink select-none">
            <input
              type="checkbox"
              checked={toutes}
              onChange={(e) => liste.definirFiltre("toutes", e.target.checked ? "1" : "")}
            />
            Afficher aussi les incohérences levées
          </label>
        }
      >
        <SelecteurColonnes {...selecteur} />
      </OutilsListe>

      <Card>
        <EtatRequete
          chargement={incoherences.isPending}
          erreur={incoherences.error}
          vide={(incoherences.data?.items.length ?? 0) === 0}
          onReessayer={() => void incoherences.refetch()}
          titreVide={toutes ? "Aucune incohérence enregistrée" : "Aucune incohérence ouverte"}
          descriptionVide="Toutes les études vérifiées concordent avec leur transaction HubSpot."
          lignesSquelette={4}
        >
          <Table>
            <thead>
              <tr>
                <EnTeteTriable libelle="Nature" cle="nature" etat={liste} onTrier={liste.trierPar} />
                <EnTetesColonnes colonnes={colonnesActives} etat={liste} onTrier={liste.trierPar} />
              </tr>
            </thead>
            <tbody>
              {(incoherences.data?.items ?? []).map((incoherence) => (
                <Tr
                  key={incoherence.id}
                  onClick={
                    incoherence.etude_id
                      ? (evenement) => ouvrir(evenement, incoherence)
                      : undefined
                  }
                >
                  <Td className="font-medium text-ink">
                    {incoherence.nature_libelle}
                  </Td>
                  <CellulesColonnes colonnes={colonnesActives} ligne={incoherence} />
                </Tr>
              ))}
            </tbody>
          </Table>

          <Pagination
            total={incoherences.data?.total ?? 0}
            limit={liste.limit}
            offset={liste.offset}
            onChangerOffset={liste.definirOffset}
          />
        </EtatRequete>
      </Card>
    </>
  );
}
