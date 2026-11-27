/**
 * Lecture du contexte d'étude de la carte d'étude (documents compris), sa relecture et ce qui
 * s'en dérive.
 *
 * Le **contexte** est le seul état métier : chaque écriture rend le contexte complet, appliqué tel
 * quel (`appliquerContexte`), et tout ce que la carte affiche en est dérivé ici. La lecture et le
 * liage (AUTH-05) sont ceux de `useLectureCarte` ; les écritures, celles de `useEcrituresCarte`.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from 'react';

import {
  ErreurApi,
  chargerContexte,
  chargerContexteEnBase,
  normaliserErreur,
} from '../api/client.ts';
import type {
  ContexteCarte,
  CorrectionCarte,
  DocumentCarte,
  Incoherence,
  IntervenantCarte,
  TypeGenerable,
} from '../api/types.ts';
import { drapeauxEcriture, type DrapeauxEcriture } from '../drapeaux.ts';
import { useLectureCarte, type EtatLecture } from './useLectureCarte.ts';

export interface EtatContexteCarte
  extends EtatLecture<ContexteCarte>, DrapeauxEcriture {
  /** HUB-01 — documents commerciaux, contractuels et autres, deja classes par le serveur. */
  documentsEtude: DocumentCarte[];
  /** HUB-02 — documents de tresorerie, meme source de classement (referentiel des types). */
  documentsTresorerie: DocumentCarte[];
  /**
   * Le serveur n'a rendu qu'une partie des documents (les plus recents) : combien sont affiches,
   * sur combien. `null` quand la liste est complete.
   */
  documentsTronques: { affiches: number; total: number } | null;
  /** HUB-03 — intervenants de l'etude, avec leurs JEH et leurs documents (MET-16). */
  intervenants: IntervenantCarte[];
  /**
   * HUB-03 — nom de chaque intervenant que HubSpot a su nommer, par identifiant de contact. Sert
   * aux vues qui ne recoivent que l'identifiant : retribution, apercu du phasage.
   */
  nomsIntervenants: ReadonlyMap<string, string>;
  /**
   * HUB-08, HUB-09 — types de documents generables (non archives, dotes d'un template), servis
   * avec le contexte. Leur `cible` decide de la section qui les propose. Vide sans etude.
   */
  typesGenerables: TypeGenerable[];
  /** Échec de la dernière relecture du contexte (`rafraichirContexte`), signalé sans masquer. */
  erreurRafraichissement: ErreurApi | null;
  /** §5.1.1 — incohérences ouvertes entre l'étude et sa transaction. */
  incoherences: Incoherence[];
  /**
   * §5.1.1 — correction proposée par le serveur (aligner l'étude sur HubSpot, ou la rattacher à
   * cette transaction). Servie aux seuls comptes `eticdocs.write` : `null` sinon, ou si aucune.
   */
  corrections: CorrectionCarte[];
  /**
   * Relit le contexte **sans masquer la carte**, contrairement à `recharger` : une écriture
   * faite ailleurs dans la carte (l'application d'un phasage, qui réécrit le JSON d'étude et
   * donc les JEH de HUB-03), ou un refus pour incohérence, doit rafraîchir ce qui est affiché,
   * pas le faire disparaître. Un échec garde le contexte affiché et se signale à part.
   */
  rafraichirContexte: () => void;
  /**
   * Applique le contexte rendu par une écriture menée ailleurs dans la carte — la génération d'un
   * document (HUB-08, HUB-09) rend le contexte complet, comme les écritures de `useEcrituresCarte`.
   * Aucune relecture : l'état rendu est celui d'après l'écriture, qu'une relecture encore en vol
   * n'écrase plus. Liée à la transaction affichée (`useLectureCarte`).
   */
  appliquerContexte: (contexte: ContexteCarte) => void;
}

export function useContexteCarte(hubspotDealId: string): EtatContexteCarte {
  // Le contexte lu en base seule s'affiche en attendant la vérification de cohérence.
  const lecture = useLectureCarte(
    hubspotDealId,
    chargerContexte,
    chargerContexteEnBase,
  );
  const { contexte, appliquer, recharger: relire } = lecture;
  const [erreurRafraichissement, setErreurRafraichissement] =
    useState<ErreurApi | null>(null);
  /**
   * Génération du contexte affiché, avancée par chaque relecture lancée, chaque écriture
   * appliquée, chaque rechargement et chaque changement de transaction : une relecture n'applique
   * sa réponse — ou son échec — que si rien ne l'a devancée depuis son départ.
   */
  const generation = useRef(0);
  useEffect(() => {
    generation.current += 1;
  }, [hubspotDealId]);

  // Recharger efface aussi l'échec d'une relecture : il ne survit pas au rechargement.
  const recharger = useCallback(() => {
    generation.current += 1;
    setErreurRafraichissement(null);
    relire();
  }, [relire]);

  const appliquerContexte = useCallback(
    (servi: ContexteCarte) => {
      generation.current += 1;
      appliquer(servi);
    },
    [appliquer],
  );

  /**
   * Relecture du contexte **hors** de l'effet de lecture : celui-ci remplace la carte par un
   * écran d'erreur s'il échoue, ce qu'une relecture faite après un succès ne doit jamais
   * provoquer — le plafond de débit, partagé par tout le trafic de la carte, peut la refuser.
   */
  const rafraichirContexte = useCallback(() => {
    generation.current += 1;
    const relecture = generation.current;
    void (async () => {
      try {
        const relu = await chargerContexte(hubspotDealId);
        if (relecture === generation.current) {
          appliquer(relu);
          setErreurRafraichissement(null);
        }
      } catch (cause) {
        if (relecture === generation.current) {
          setErreurRafraichissement(normaliserErreur(cause));
        }
      }
    })();
  }, [hubspotDealId, appliquer]);

  const corrections = useMemo(() => contexte?.corrections ?? [], [contexte]);

  const drapeaux = useMemo(() => drapeauxEcriture(contexte), [contexte]);

  const incoherences = useMemo(() => contexte?.incoherences ?? [], [contexte]);

  /**
   * HUB-03 — intervenants de l'étude, servis assemblés : la personne, ses JEH et ses documents
   * (MET-16). Aucun ⇒ section vide explicite, pas d'erreur.
   */
  const intervenants = useMemo(() => contexte?.intervenants ?? [], [contexte]);

  const nomsIntervenants = useMemo(() => {
    const noms = new Map<string, string>();
    for (const intervenant of intervenants) {
      if (intervenant.nom !== null) {
        noms.set(intervenant.hubspot_contact_id, intervenant.nom);
      }
    }
    return noms;
  }, [intervenants]);

  /**
   * HUB-08, HUB-09 — types générables servis avec le contexte : la carte n'a pas accès au
   * référentiel des types (ADM-03). Vide sans étude, ou tant qu'aucun type non archivé ne porte de
   * template — les sections ne proposent alors aucune création.
   */
  const typesGenerables = useMemo(
    () => contexte?.types_generables ?? [],
    [contexte],
  );

  /**
   * HUB-01 = commerciaux + contractuels + autres, HUB-02 = trésorerie, HUB-03 = les documents
   * portés par chaque intervenant. Le classement vient du référentiel des types, côté serveur :
   * la carte ne le refait pas. Une liste bornée par le serveur se dit incomplète plutôt que de
   * passer pour complète — le compte affiché inclut donc les documents des intervenants.
   */
  const documents = useMemo(() => {
    const servis = contexte?.documents;
    if (!servis) {
      return { etude: [], tresorerie: [], tronques: null };
    }
    const etude = [
      ...servis.commerciaux,
      ...servis.contractuels,
      ...servis.autres,
    ];
    const affiches =
      etude.length +
      servis.tresorerie.length +
      intervenants.reduce(
        (total, intervenant) => total + intervenant.documents.length,
        0,
      );
    return {
      etude,
      tresorerie: servis.tresorerie,
      tronques: servis.tronque ? { affiches, total: servis.total } : null,
    };
  }, [contexte, intervenants]);

  // Un objet par état, pas par rendu : la carte réunit cet état et celui des écritures
  // (`CarteEtude`) sans défaire la mémoïsation de ce qui le lit.
  const { statut, erreur, liageRequis, urlLiage } = lecture;
  return useMemo(
    () => ({
      statut,
      contexte,
      erreur,
      liageRequis,
      urlLiage,
      recharger,
      documentsEtude: documents.etude,
      documentsTresorerie: documents.tresorerie,
      documentsTronques: documents.tronques,
      intervenants,
      nomsIntervenants,
      typesGenerables,
      erreurRafraichissement,
      incoherences,
      corrections,
      ...drapeaux,
      rafraichirContexte,
      appliquerContexte,
    }),
    [
      statut,
      contexte,
      erreur,
      liageRequis,
      urlLiage,
      recharger,
      documents,
      intervenants,
      nomsIntervenants,
      typesGenerables,
      erreurRafraichissement,
      incoherences,
      corrections,
      drapeaux,
      rafraichirContexte,
      appliquerContexte,
    ],
  );
}
