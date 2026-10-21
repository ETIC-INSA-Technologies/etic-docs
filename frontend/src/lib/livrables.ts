/**
 * Livrables d'une étude, tels qu'un document de livrable (le PVFR) les désigne (MET-20).
 *
 * Un livrable se désigne par l'identifiant qu'ETIC Docs lui attribue dans le JSON d'étude ; cet
 * identifiant ne s'affiche jamais. Ce qui s'affiche, c'est son numéro — sa position, L1, L2… —
 * et son nom.
 */
import type { EtudeJsonPayload, LivrableDesigne } from "../types/api";

/** Un livrable proposable : identifiant (envoyé, jamais affiché), numéro et nom. */
export interface OptionLivrable {
  id: string;
  numero: number;
  nom: string;
}

/** Les livrables identifiés du JSON d'étude, dans leur ordre : ceux qu'un PVFR peut désigner. */
export function livrablesDuJson(payload: EtudeJsonPayload | null | undefined): OptionLivrable[] {
  return (payload?.livrables ?? []).flatMap((livrable, rang) =>
    livrable.id ? [{ id: livrable.id, numero: rang + 1, nom: livrable.nom }] : [],
  );
}

/** « L2 · Site », ou « L2 » sans nom. */
export function libelleOptionLivrable(livrable: { numero: number; nom?: string | null }): string {
  return livrable.nom ? `L${livrable.numero} · ${livrable.nom}` : `L${livrable.numero}`;
}

/** Libellé d'une option de demande : le serveur y envoie le numéro sous la forme « L2 ». */
export function libelleOptionDemande(option: { numero: string; nom: string }): string {
  return libelleOptionLivrable({ numero: Number(option.numero.replace(/^L/, "")), nom: option.nom });
}

/** Le livrable d'un document : « L2 · Site », ou « Livrable retiré » quand il a quitté le JSON. */
export function libelleLivrableDesigne(livrable: LivrableDesigne): string {
  return livrable.numero === null || livrable.numero === undefined
    ? "Livrable retiré"
    : libelleOptionLivrable({ numero: livrable.numero, nom: livrable.nom });
}
