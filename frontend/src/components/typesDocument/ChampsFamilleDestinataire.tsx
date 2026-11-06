import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleRole,
} from "../../lib/libelles";
import type { FamilleDocument, RoleDestinataire } from "../../types/api";
import { ChampChoix } from "../ChampChoix";

const OPTIONS_FAMILLE = FAMILLES_DOCUMENT.map((valeur) => ({
  valeur,
  libelle: libelleFamille(valeur),
}));
const OPTIONS_ROLE = ROLES_DESTINATAIRE.map((valeur) => ({
  valeur,
  libelle: libelleRole(valeur),
}));

/** Famille et destinataire par défaut d'un type, à la création comme sur la page du type ; la
 *  grille qui les place est celle de l'écran. Le destinataire est un rôle MÉTIER : le nom
 *  interne HubSpot ne sort jamais ici. */
export function ChampsFamilleDestinataire({
  famille,
  role,
  onFamille,
  onRole,
  erreurFamille,
  familleFigee = false,
}: {
  famille: FamilleDocument;
  role: RoleDestinataire;
  onFamille: (famille: FamilleDocument) => void;
  onRole: (role: RoleDestinataire) => void;
  erreurFamille?: string | null;
  /** Famille d'un type de référence : celle de sa nature, en lecture seule. */
  familleFigee?: boolean;
}) {
  return (
    <>
      <ChampChoix
        libelle="Famille"
        erreur={erreurFamille}
        description={familleFigee ? "Fixée par la nature du type de référence." : undefined}
        options={OPTIONS_FAMILLE}
        valeur={famille}
        desactive={familleFigee}
        onChange={onFamille}
      />
      <ChampChoix
        libelle="Destinataire par défaut"
        options={OPTIONS_ROLE}
        valeur={role}
        onChange={onRole}
      />
    </>
  );
}
