import { useState } from "react";
import {
  Button,
  ErrorBanner,
  Input,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@etic-insa/ui";
import { useNomContact } from "../../hooks/useEtudes";
import { useRepartirPhasage } from "../../hooks/usePhasage";
import { entierSaisi, sommeJeh } from "../../lib/corrections";
import { formaterNombre } from "../../lib/format";
import type { RepartitionEcriture, RepartitionPhasage } from "../../types/api";
import { NUMERIQUE } from "../ContenuEtude";

/**
 * PHA-05 — répartition des JEH de chaque phase entre les intervenants de la transaction,
 * quand elle en compte plusieurs.
 *
 * Une ligne par phase, une colonne par intervenant (nommé depuis HubSpot, MET-18). La somme
 * de chaque ligne est contrôlée à la frappe, avec la même règle que le serveur : l'envoi
 * reste fermé tant qu'une phase ne tombe pas juste. Un refus du serveur (422, qui nomme la
 * phase) s'affiche sous le tableau.
 *
 * La saisie part pré-remplie de ce que le serveur connaît déjà (saisie précédente, ou
 * répartition établie au contrôle) ; un contact qui n'est plus intervenant de la transaction
 * n'a pas de colonne, et sa part reste à redistribuer.
 */
export function FormulaireRepartition({
  etudeId,
  repartition,
  onEnregistree,
  principale = true,
}: {
  etudeId: string;
  repartition: RepartitionPhasage;
  onEnregistree?: () => void;
  /** Faux quand une autre issue lève l'attente : son bouton n'est alors pas mis en avant. */
  principale?: boolean;
}) {
  const envoi = useRepartirPhasage(etudeId);
  const nomContact = useNomContact();
  const [saisie, setSaisie] = useState(() => saisieInitiale(repartition));
  const { intervenants, phases } = repartition;

  const sommes = saisie.map(sommeJeh);
  const toutJuste = phases.every((phase, rang) => sommes[rang] === phase.nb_jeh);

  function modifier(rang: number, colonne: number, valeur: string) {
    setSaisie((avant) =>
      avant.map((ligne, r) =>
        r === rang ? ligne.map((v, c) => (c === colonne ? valeur : v)) : ligne,
      ),
    );
  }

  function envoyer() {
    const corps: RepartitionEcriture["phases"] = saisie.map((ligne) =>
      intervenants.map((id, colonne) => ({
        hubspot_contact_id: id,
        nb_jeh: entierSaisi(ligne[colonne] ?? "") ?? 0,
      })),
    );
    envoi.mutate(corps, { onSuccess: () => onEnregistree?.() });
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="overflow-x-auto rounded-lg border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Phase</TableHead>
              {intervenants.map((id) => (
                <TableHead key={id}>{nomContact(id)}</TableHead>
              ))}
              <TableHead className={NUMERIQUE}>Réparti</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {phases.map((phase, rang) => {
              const somme = sommes[rang];
              const juste = somme === phase.nb_jeh;
              return (
                <TableRow key={phase.numero}>
                  <TableCell>
                    <p className="font-medium">
                      {phase.numero} · {phase.titre || "—"}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {formaterNombre(phase.nb_jeh)} JEH
                    </p>
                  </TableCell>
                  {intervenants.map((id, colonne) => (
                    <TableCell key={id}>
                      <Input
                        type="number"
                        inputMode="numeric"
                        min={0}
                        step={1}
                        placeholder="0"
                        aria-label={`${nomContact(id)} · Phase ${phase.numero}`}
                        className="w-20 text-right tabular-nums"
                        value={saisie[rang]?.[colonne] ?? ""}
                        disabled={envoi.isPending}
                        onChange={(e) => modifier(rang, colonne, e.target.value)}
                      />
                    </TableCell>
                  ))}
                  <TableCell
                    className={`${NUMERIQUE} ${juste ? "text-muted-foreground" : "font-medium text-warning"}`}
                  >
                    {somme === null ? "—" : formaterNombre(somme)} / {formaterNombre(phase.nb_jeh)}
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>
      <div>
        <Button
          variant={principale ? "default" : "outline"}
          disabled={!toutJuste}
          enCours={envoi.isPending}
          onClick={envoyer}
        >
          Enregistrer la répartition
        </Button>
      </div>
      {envoi.error ? <ErrorBanner erreur={envoi.error} /> : null}
    </div>
  );
}

/** Saisie de départ : une ligne par phase, une case par intervenant — le serveur sert une
 *  valeur par colonne, dans l'ordre. Un zéro reste une case vide, qui se lit 0. */
function saisieInitiale({ phases }: RepartitionPhasage): string[][] {
  return phases.map((phase) =>
    phase.intervenants.map((jeh) => (jeh.nb_jeh ? String(jeh.nb_jeh) : "")),
  );
}
