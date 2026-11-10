import { useState } from "react";
import {
  Button,
  ErrorBanner,
  FieldLegend,
  FieldSet,
  FormField,
  SectionCard,
  Textarea,
} from "@etic-insa/ui";
import { PencilIcon } from "lucide-react";
import { useCorrigerPhasage } from "../../hooks/usePhasage";
import { useSaisieSignalee } from "../../hooks/useSaisies";
import {
  LONGUEUR_MAX_DESCRIPTION_CC,
  objectifsDuJson,
  objectifsSaisis,
} from "../../lib/conventionCadre";
import type { CibleCorrection } from "../../lib/corrections";
import type { ParcoursAnalyse } from "../../lib/phasage";
import type { AnalysePhasage, TypeClient } from "../../types/api";
import { ChampsObjectifs, ChoixTypeClient } from "../ChampsConventionCadre";
import { EditeurCorrections } from "../corrections/EditeurCorrections";

/**
 * PHA-06 corrigeable (GEN-17) — le résultat d'une analyse prête se corrige AVANT sa
 * confirmation, avec l'éditeur de la page de génération : phases (et la répartition de leurs
 * JEH quand plusieurs intervenants se les partagent), livrables, éléments client. Ici, les
 * phases s'ajoutent et se retirent aussi : le phasage n'est pas encore appliqué.
 *
 * La correction porte sur le RÉSULTAT de l'analyse, pas sur le JSON d'étude : le résultat
 * servi en retour est recalculé, et la confirmation applique ce qu'il montre. Une répartition
 * qui ne tombe pas juste n'est pas envoyée, et une correction que la transaction contredit est
 * refusée par le serveur, qui nomme l'écart : l'analyse reste prête.
 *
 * `ouverte` : la page passe le résultat en édition à sa place (le résultat lu est masqué).
 */
export function CorrectionApercu({
  etudeId,
  analyse,
  parcours,
  ouverte,
  onOuverteChange,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  /** Une CC se corrige par sa synthèse et son type de client, qu'elle a seuls (§5.6). */
  parcours: ParcoursAnalyse;
  ouverte: boolean;
  onOuverteChange: (ouverte: boolean) => void;
}) {
  if (!ouverte) {
    return (
      <div>
        <Button variant="outline" onClick={() => onOuverteChange(true)}>
          <PencilIcon data-icon="inline-start" />
          {parcours.corriger}
        </Button>
      </div>
    );
  }

  if (parcours.conventionCadre) {
    return (
      <CorrectionConventionCadre
        etudeId={etudeId}
        analyse={analyse}
        titre="Corriger le résultat"
        onFermer={() => onOuverteChange(false)}
      />
    );
  }

  return (
    <FormulaireCorrection
      etudeId={etudeId}
      analyse={analyse}
      titre="Corriger le résultat"
      onFermer={() => onOuverteChange(false)}
    />
  );
}

/**
 * PHA-10 — la correction d'UN élément, ouverte par sa ligne « À compléter » : la phase 2, ce
 * livrable, cet élément client, jamais le formulaire entier. Sur une analyse incomplète, le
 * résultat que le document a donné, trous compris, pré-remplit l'éditeur.
 */
export function FormulaireCorrection({
  etudeId,
  analyse,
  titre,
  cible,
  onFermer,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  titre: string;
  cible?: CibleCorrection;
  onFermer: () => void;
}) {
  const correction = useCorrigerPhasage(etudeId);
  // Ouverte, la correction retient la confirmation : la saisie serait perdue sans un mot.
  useSaisieSignalee("correction", true);
  // Prête : le payload que l'application écrirait ; incomplète : le résultat, sans aperçu.
  const source = analyse.apercu?.json_etude ?? analyse.resultat;
  const phases = source?.phases ?? [];
  // Intervenants entre qui répartir les JEH : ceux de la répartition (PHA-05), servie à
  // plusieurs seulement — seul, l'intervenant reçoit du serveur tous les JEH, sans saisie.
  const intervenants = analyse.repartition?.intervenants ?? [];
  // Une cible n'envoie que sa liste : les autres ne sont ni lues ni réécrites.
  const type = cible?.type;

  return (
    <SectionCard titre={titre}>
      <EditeurCorrections
        phases={type === undefined || type === "phase" ? phases : null}
        livrables={type === undefined || type === "livrable" ? (source?.livrables ?? []) : null}
        elementsClient={
          type === undefined || type === "element_client" ? (source?.elements_client ?? []) : null
        }
        optionsPhases={
          type === undefined || type === "phase"
            ? []
            : phases.map(({ numero, titre: nom }) => ({ numero, titre: nom }))
        }
        intervenants={intervenants}
        repartitionStricte
        phasesModulables
        // Le prix du JEH se corrige ici seulement (PHA-04) : vide, le prix par défaut.
        prixJeh={{
          defaut: analyse.prix_jeh_defaut?.prix_jeh ?? null,
          phases: analyse.prix_jeh_defaut?.phases ?? [],
        }}
        cible={cible}
        avertissement="Rien n'est écrit au JSON d'étude avant la confirmation."
        libelleEnregistrer={cible ? "Enregistrer" : "Enregistrer la correction"}
        occupe={correction.isPending}
        erreur={correction.error}
        onAnnuler={onFermer}
        onEnregistrer={(corps) => correction.mutate(corps, { onSuccess: onFermer })}
      />
    </SectionCard>
  );
}

/**
 * §5.6 — la correction du résultat d'une convention cadre, envoyée entière : la description,
 * les objectifs — un champ par objectif, sur une ligne, qu'on ajoute ou retire, aucun compris —
 * et le type de client. Une description vidée part absente. Pré-remplie du résultat. Ouverte
 * par « Corriger » comme par une ligne « À compléter » de sa synthèse.
 */
export function CorrectionConventionCadre({
  etudeId,
  analyse,
  titre,
  onFermer,
}: {
  etudeId: string;
  analyse: AnalysePhasage;
  titre: string;
  onFermer: () => void;
}) {
  const correction = useCorrigerPhasage(etudeId);
  // Ouverte, la correction retient la confirmation, comme celle des phases.
  useSaisieSignalee("correction", true);
  const payload = analyse.apercu?.json_etude;
  const [description, setDescription] = useState(payload?.synthese?.description ?? "");
  const [objectifs, setObjectifs] = useState(() =>
    objectifsSaisis(objectifsDuJson(payload?.synthese?.objectifs)),
  );
  const [typeClient, setTypeClient] = useState<TypeClient | null>(payload?.type_client ?? null);
  const textes = objectifs.map((objectif) => objectif.texte.trim());
  const valide = textes.every((texte) => texte !== "");
  const occupe = correction.isPending;

  function enregistrer() {
    const texte = description.trim();
    correction.mutate(
      {
        convention_cadre: {
          description: texte === "" ? null : texte,
          objectifs: textes,
          type_client: typeClient,
        },
      },
      { onSuccess: onFermer },
    );
  }

  return (
    <SectionCard titre={titre}>
      <div className="flex flex-col gap-4">
        <FormField libelle="Description">
          <Textarea
            rows={3}
            value={description}
            maxLength={LONGUEUR_MAX_DESCRIPTION_CC}
            disabled={occupe}
            onChange={(e) => setDescription(e.target.value)}
          />
        </FormField>
        <FieldSet className="gap-2">
          <FieldLegend variant="label">Objectifs</FieldLegend>
          <ChampsObjectifs objectifs={objectifs} onChange={setObjectifs} desactive={occupe} />
        </FieldSet>
        <ChoixTypeClient
          valeur={typeClient}
          onChange={setTypeClient}
          nonPrecise
          desactive={occupe}
        />
        {correction.error ? <ErrorBanner erreur={correction.error} /> : null}
        <p className="text-sm text-muted-foreground">
          Rien n'est écrit au JSON d'étude avant la confirmation.
        </p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" disabled={!valide} enCours={occupe} onClick={enregistrer}>
            Enregistrer la correction
          </Button>
          <Button size="sm" variant="ghost" disabled={occupe} onClick={onFermer}>
            Annuler
          </Button>
        </div>
      </div>
    </SectionCard>
  );
}
