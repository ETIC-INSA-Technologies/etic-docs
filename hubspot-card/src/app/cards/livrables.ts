/**
 * Libellés d'un livrable, partagés par la section « Livrables » et les fenêtres de génération.
 *
 * Un livrable s'affiche par son numéro — sa position, L1, L2… — et son nom.
 */

import type { LivrableCarte } from './api/types.ts';

/** « L2 · Site », ou « L2 » sans nom. */
export function libelleOptionLivrable(livrable: {
  numero: number;
  nom?: string | null;
}): string {
  return livrable.nom
    ? `L${livrable.numero} · ${livrable.nom}`
    : `L${livrable.numero}`;
}

/** « L2 · Site » ; un livrable retiré du JSON n'a plus ni numéro ni nom. */
export function titreLivrable(livrable: LivrableCarte): string {
  if (livrable.numero === null) {
    return 'Livrable retiré du phasage';
  }
  return libelleOptionLivrable({ numero: livrable.numero, nom: livrable.nom });
}

/** Libellé d'une option de demande : le serveur y envoie le numéro sous la forme « L2 ». */
export function libelleOptionDemande(option: {
  numero: string;
  nom: string;
}): string {
  return libelleOptionLivrable({
    numero: Number(option.numero.replace(/^L/, '')),
    nom: option.nom,
  });
}
