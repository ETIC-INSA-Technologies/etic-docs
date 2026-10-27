/**
 * Aiguillage d'états d'une carte (NFR-06) : chaque état a son rendu explicite, aucun chemin ne
 * mène à un écran vide ou à une erreur brute. Dans cet ordre :
 *
 * 1. **chargement** : le contexte n'est pas arrivé ;
 * 2. **liage requis** (AUTH-05) : aucun compte ETIC Members associé. Traité avant les autres
 *    erreurs : ce n'est pas une panne, c'est une action à faire ;
 * 3. **erreur bloquante** : rien d'autre ne s'affiche, « Réessayer » recharge ;
 * 4. **sans étude** (HUB-06) : `sansEtude`, que chaque carte compose (la création n'y est
 *    offerte que par une carte qui écrit) ;
 * 5. **nominal** : `children`, rendu-enfant qui reçoit le contexte, étude connue.
 *
 * Sans hook : la carte garde les siens au-dessus (lecture, écritures, phasage), l'aiguillage ne
 * fait que choisir l'écran.
 */

import { LoadingSpinner } from '@hubspot/ui-extensions';
import type { ReactNode } from 'react';

import type { ContexteCarte, EtudeCarte } from '../api/types.ts';
import type { EtatLecture, LectureCarte } from '../hooks/useLectureCarte.ts';
import { EtatErreurCarte } from './erreurs.tsx';
import { EtatLiageRequis } from './EtatLiageRequis.tsx';

/** Lecture d'une transaction rattachée à une étude : ce que reçoit l'état nominal. */
export type ContexteAvecEtude<TLecture extends LectureCarte = ContexteCarte> =
  TLecture & { etude: EtudeCarte };

interface ProprietesAiguillageCarte<TLecture extends LectureCarte> {
  /** L'état de lecture de la carte (`useLectureCarte`), quelle que soit la réponse lue. */
  etat: EtatLecture<TLecture>;
  /** HUB-06 — la transaction n'est associée à aucune étude ETIC Docs. */
  sansEtude: ReactNode;
  /** L'étude, une fois le contexte chargé. */
  children: (contexte: ContexteAvecEtude<TLecture>) => ReactNode;
}

function aUneEtude<TLecture extends LectureCarte>(
  contexte: TLecture | null,
): contexte is ContexteAvecEtude<TLecture> {
  return Boolean(contexte?.etude);
}

export function AiguillageCarte<TLecture extends LectureCarte = ContexteCarte>({
  etat,
  sansEtude,
  children,
}: ProprietesAiguillageCarte<TLecture>) {
  const { statut, contexte, erreur, liageRequis } = etat;

  if (statut === 'chargement') {
    return <LoadingSpinner label="Chargement des documents ETIC Docs…" />;
  }

  if (liageRequis) {
    /*
     * Au retour déclaré du SSO, la carte relit. Rien ici ne suppose que le liage a abouti :
     * l'onglet SSO ne rend pas la main à l'extension, et c'est le backend, réinterrogé, qui fait
     * foi. La liaison a été écrite au retour du SSO, là où le membre et l'identité HubSpot sont
     * enfin connus ensemble (`backend/app/auth/liage_carte.py`). Tant que le liage n'a pas pris,
     * la carte reste sur cet écran (décision §15.4, §4.3).
     */
    return (
      <EtatLiageRequis
        urlLiage={etat.urlLiage}
        onRetourLiage={etat.recharger}
      />
    );
  }

  if (statut === 'erreur' && erreur) {
    return <EtatErreurCarte erreur={erreur} onReessayer={etat.recharger} />;
  }

  if (!aUneEtude(contexte)) {
    return <>{sansEtude}</>;
  }

  return <>{children(contexte)}</>;
}
