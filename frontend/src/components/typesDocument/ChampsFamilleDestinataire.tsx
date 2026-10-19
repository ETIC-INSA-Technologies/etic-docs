import {
  FAMILLES_DOCUMENT,
  ROLES_DESTINATAIRE,
  libelleFamille,
  libelleRole,
} from "../../lib/libelles";
import type { FamilleDocument, RoleDestinataire } from "../../types/api";
import { Field, Select } from "../Field";

/** Famille et destinataire par défaut d'un type, côte à côte — à la création comme sur la page
 *  du type. Le destinataire est un rôle MÉTIER : le nom interne HubSpot ne sort jamais ici. */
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
    <div className="grid gap-3 sm:grid-cols-2">
      <Field libelle="Famille" erreur={erreurFamille}>
        {(id) => (
          <Select
            id={id}
            value={famille}
            disabled={familleFigee}
            onChange={(e) => onFamille(e.target.value as FamilleDocument)}
          >
            {FAMILLES_DOCUMENT.map((valeur) => (
              <option key={valeur} value={valeur}>
                {libelleFamille(valeur)}
              </option>
            ))}
          </Select>
        )}
      </Field>
      <Field libelle="Destinataire par défaut">
        {(id) => (
          <Select
            id={id}
            value={role}
            onChange={(e) => onRole(e.target.value as RoleDestinataire)}
          >
            {ROLES_DESTINATAIRE.map((valeur) => (
              <option key={valeur} value={valeur}>
                {libelleRole(valeur)}
              </option>
            ))}
          </Select>
        )}
      </Field>
    </div>
  );
}
