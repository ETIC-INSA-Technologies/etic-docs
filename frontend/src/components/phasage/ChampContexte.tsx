import { FormField, Textarea } from "@etic-insa/ui";
import { TAILLE_MAX_CONTEXTE } from "../../api/phasage";

/**
 * Un contexte en langage naturel pour l'analyse du phasage, avec son compteur : celui de
 * « compléter » (PHA-05) comme celui, facultatif, du dépôt (PHA-01). La borne est celle du
 * serveur ; la saisie s'y arrête.
 */
export function ChampContexte({
  libelle,
  valeur,
  onChange,
  exemple,
  desactive = false,
}: {
  libelle: string;
  valeur: string;
  onChange: (texte: string) => void;
  exemple: string;
  desactive?: boolean;
}) {
  return (
    <FormField libelle={libelle} description={`${valeur.length} / ${TAILLE_MAX_CONTEXTE} caractères`}>
      <Textarea
        rows={4}
        value={valeur}
        maxLength={TAILLE_MAX_CONTEXTE}
        disabled={desactive}
        placeholder={exemple}
        onChange={(e) => onChange(e.target.value)}
      />
    </FormField>
  );
}
