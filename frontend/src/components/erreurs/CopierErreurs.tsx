import { Button } from "@etic-insa/ui";
import { CheckIcon, CopyIcon, XIcon } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { listerToutesErreurs } from "../../api/erreurs";
import { copierTexteDiffere, texteBrutErreurs } from "../../lib/journalErreurs";
import type { ParamsErreurs } from "../../types/api";

type Etat = "copie" | "echec" | null;

/**
 * Copie en brut toutes les erreurs des filtres affichés, pas seulement la page : relues au
 * serveur au clic, dans l'ordre de la liste. Après la copie, « Copié » deux secondes ; si le
 * chargement ou le navigateur la refuse, « Copie impossible » quatre secondes.
 */
export function CopierErreurs({ filtres }: { filtres: Omit<ParamsErreurs, "limit" | "offset"> }) {
  const [enCours, setEnCours] = useState(false);
  const [etat, setEtat] = useState<Etat>(null);
  const minuterie = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(minuterie.current), []);

  const copier = async () => {
    setEnCours(true);
    let reussi = true;
    try {
      await copierTexteDiffere(listerToutesErreurs(filtres).then(texteBrutErreurs));
    } catch {
      reussi = false;
    }
    setEnCours(false);
    setEtat(reussi ? "copie" : "echec");
    clearTimeout(minuterie.current);
    minuterie.current = setTimeout(() => setEtat(null), reussi ? 2000 : 4000);
  };

  return (
    <>
      <Button variant="outline" enCours={enCours} onClick={copier}>
        {etat === "copie" ? <CheckIcon /> : etat === "echec" ? <XIcon /> : <CopyIcon />}
        {etat === "copie" ? "Copié" : etat === "echec" ? "Copie impossible" : "Tout copier"}
      </Button>
      <span className="sr-only" role="status">
        {etat === "copie" ? "Erreurs copiées" : etat === "echec" ? "Copie impossible" : ""}
      </span>
    </>
  );
}
