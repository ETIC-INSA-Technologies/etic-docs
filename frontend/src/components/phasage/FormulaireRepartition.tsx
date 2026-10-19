import { useState } from "react";
import { useIntervenants } from "../../hooks/useEtudes";
import { useRepartirPhasage } from "../../hooks/usePhasage";
import { formaterNombre } from "../../lib/format";
import { libelleContact } from "../../lib/intervenants";
import type { RepartitionEcriture, RepartitionPhasage } from "../../types/api";
import { Button } from "../Button";
import { ErrorState } from "../ErrorState";
import { Input } from "../Field";
import { NUMERIQUE } from "../ContenuEtude";
import { Table, Td, Th, Tr } from "../Table";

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
  const connus = useIntervenants();
  const [saisie, setSaisie] = useState(() => saisieInitiale(repartition));
  const { intervenants, phases } = repartition;

  const sommes = saisie.map((ligne) =>
    ligne.reduce<number | null>((total, valeur) => {
      const jeh = jehSaisi(valeur);
      return total === null || jeh === null ? null : total + jeh;
    }, 0),
  );
  const toutJuste = phases.every((phase, rang) => sommes[rang] === phase.nb_jeh);

  function modifier(rang: number, colonne: number, valeur: string) {
    setSaisie((avant) =>
      avant.map((ligne, r) => (r === rang ? ligne.map((v, c) => (c === colonne ? valeur : v)) : ligne)),
    );
  }

  function envoyer() {
    const corps: RepartitionEcriture["phases"] = saisie.map((ligne) =>
      intervenants.map((id, colonne) => ({
        hubspot_contact_id: id,
        nb_jeh: jehSaisi(ligne[colonne] ?? "") ?? 0,
      })),
    );
    envoi.mutate(corps, { onSuccess: () => onEnregistree?.() });
  }

  return (
    <div className="space-y-3">
      <Table>
        <thead>
          <tr>
            <Th>Phase</Th>
            {intervenants.map((id) => (
              <Th key={id}>{libelleContact(id, connus.data?.items)}</Th>
            ))}
            <Th className={NUMERIQUE}>Réparti</Th>
          </tr>
        </thead>
        <tbody>
          {phases.map((phase, rang) => {
            const somme = sommes[rang];
            const juste = somme === phase.nb_jeh;
            return (
              <Tr key={phase.numero}>
                <Td>
                  <p className="font-medium text-ink">
                    {phase.numero} · {phase.titre || "—"}
                  </p>
                  <p className="text-xs text-muted">{formaterNombre(phase.nb_jeh)} JEH</p>
                </Td>
                {intervenants.map((id, colonne) => (
                  <Td key={id}>
                    <Input
                      type="number"
                      inputMode="numeric"
                      min={0}
                      step={1}
                      placeholder="0"
                      aria-label={`${libelleContact(id, connus.data?.items)} · Phase ${phase.numero}`}
                      className="w-20 text-right tabular-nums"
                      value={saisie[rang]?.[colonne] ?? ""}
                      disabled={envoi.isPending}
                      onChange={(e) => modifier(rang, colonne, e.target.value)}
                    />
                  </Td>
                ))}
                <Td className={`${NUMERIQUE} ${juste ? "text-muted" : "font-medium text-warn"}`}>
                  {somme === null ? "—" : formaterNombre(somme)} / {formaterNombre(phase.nb_jeh)}
                </Td>
              </Tr>
            );
          })}
        </tbody>
      </Table>
      <Button
        variante={principale ? "primaire" : "secondaire"}
        taille="sm"
        disabled={!toutJuste}
        occupe={envoi.isPending}
        onClick={envoyer}
      >
        Enregistrer la répartition
      </Button>
      {envoi.error ? <ErrorState erreur={envoi.error} compact /> : null}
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

/** Nombre de JEH d'une case : entier positif ou nul, 0 si vide, `null` si illisible. */
function jehSaisi(valeur: string): number | null {
  if (valeur.trim() === "") return 0;
  const jeh = Number(valeur);
  return Number.isInteger(jeh) && jeh >= 0 ? jeh : null;
}
