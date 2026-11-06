import type { ReactNode } from "react";
import { useIntervenants } from "../../hooks/useEtudes";
import { intervenantDesigne, nomsIndisponibles } from "../../lib/intervenants";
import type { IntervenantConnu } from "../../types/api";
import { ChampIntervenant } from "./ChampIntervenant";

/**
 * Filtre d'une liste par intervenant, dans le panneau « Filtres » : l'identifiant de contact
 * HubSpot de l'URL, CHOISI parmi les intervenants connus. Les intervenants (une lecture de
 * HubSpot) ne sont lus qu'une fois le panneau ouvert. Un intervenant de l'URL absent de la
 * liste (lien ancien, liste pas encore lue) reste affiché : le filtre ne doit pas sembler
 * retiré pendant qu'il filtre.
 */
export function FiltreIntervenant({
  valeur,
  onValeurChange,
  aide,
  rendreOption,
}: {
  /** Identifiant de contact HubSpot, `""` sans filtre. */
  valeur: string;
  onValeurChange: (valeur: string) => void;
  /** Infobulle du champ, quand HubSpot a répondu. */
  aide?: string;
  rendreOption?: (intervenant: IntervenantConnu) => ReactNode;
}) {
  const intervenants = useIntervenants();
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-medium">Intervenant</legend>
      <ChampIntervenant
        aria-label="Intervenant"
        placeholder="Nom de l'intervenant…"
        className="w-full"
        title={
          nomsIndisponibles(intervenants.data)
            ? "HubSpot n'a pas répondu\xa0: les intervenants sont listés sans leur nom."
            : aide
        }
        valeur={intervenantDesigne(valeur, intervenants.data?.items)}
        onValeurChange={(choisi) => onValeurChange(choisi?.hubspot_contact_id ?? "")}
        rendreOption={rendreOption}
      />
    </fieldset>
  );
}
