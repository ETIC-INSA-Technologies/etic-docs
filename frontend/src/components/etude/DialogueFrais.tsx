import {
  DetailItem,
  DetailList,
  ErrorBanner,
  FormDialog,
  FormField,
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
  InputGroupText,
  Loading,
  SegmentedControl,
} from "@etic-insa/ui";
import { useState } from "react";
import { useFixerFrais, useLectureAOuverture, useLireFrais } from "../../hooks/useActionsEtude";
import {
  type CleFrais,
  type SaisiesFrais,
  CLES_FRAIS,
  LIBELLES_FRAIS,
  POURCENTAGE_MAX,
  apercuFrais,
  changerMode,
  saisiesInitiales,
  verrouFrais,
} from "../../lib/frais";
import { formaterEuros } from "../../lib/format";
import { nombreAuCentieme } from "../../lib/parametres";
import type { FraisEtude, ModeFrais } from "../../types/api";

const OPTIONS_MODE = [
  { valeur: "pourcentage" as const, libelle: "%", infobulle: "En % du montant total" },
  { valeur: "montant" as const, libelle: "€", infobulle: "En euros" },
];

const pourcent = (valeur: number) => `${nombreAuCentieme(valeur)} %`;

/**
 * HUB-11 depuis l'admin (ADM-06) — fixer la règle de chaque frais, en % du montant total ou en
 * euros (§15.39), et écrire dans HubSpot les montants qu'elle donne. Le dialogue relit les frais
 * à chaque ouverture (la lecture resynchronise), part de la règle effective, et montre ce qui
 * sera écrit avant le geste. La règle s'applique ensuite d'elle-même à chaque import du phasage.
 */
export function DialogueFrais({
  etudeId,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  etudeId: string;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const lecture = useLireFrais(etudeId);
  const ecriture = useFixerFrais(etudeId);
  // Relus à chaque ouverture : le prix a pu changer dans HubSpot.
  const relire = useLectureAOuverture(lecture, ouvert);
  const frais = lecture.data;
  // Ce que l'utilisateur a changé, par-dessus la règle effective ; `null` tant qu'il n'a rien
  // saisi.
  const [modifiees, setModifiees] = useState<SaisiesFrais | null>(null);
  const initiales = frais ? saisiesInitiales(frais) : null;
  const saisies = modifiees ?? initiales;

  const apercu = frais && saisies ? apercuFrais(frais.prix_sans_frais, saisies) : null;
  const modifie =
    modifiees !== null &&
    initiales !== null &&
    CLES_FRAIS.some(
      (cle) =>
        modifiees[cle].mode !== initiales[cle].mode ||
        modifiees[cle].valeur !== initiales[cle].valeur,
    );
  const verrou =
    frais && saisies && apercu ? verrouFrais(frais, saisies, apercu) : "Lecture des frais…";

  async function envoyer() {
    if (!saisies) return false;
    // Un frais vide est verrouillé avant l'envoi : `?? 0` ne sert qu'au typage.
    const envoi = ({ mode, valeur }: SaisiesFrais[CleFrais]) => ({ mode, valeur: valeur ?? 0 });
    const ecrits = await ecriture.mutateAsync({
      frais_gestion: envoi(saisies.frais_gestion),
      eco_participation: envoi(saisies.eco_participation),
    });
    onReussite(
      `Frais écrits dans HubSpot. Montant total\xa0: ${formaterEuros(ecrits.montant_transaction)}.`,
    );
  }

  return (
    <FormDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={modifie}
      titre="Fixer les frais"
      description="Les frais fixés ici s'appliquent aussi aux prochains imports du phasage."
      libelleEnvoyer="Écrire dans HubSpot"
      verrouEnvoi={verrou}
      onEnvoyer={envoyer}
    >
      {lecture.isError ? (
        <ErrorBanner erreur={lecture.error} onReessayer={relire} />
      ) : !frais || !saisies || !apercu ? (
        <Loading libelle="Lecture des frais…" />
      ) : (
        <>
          <p className="text-sm">
            {frais.prix_sans_frais === null
              ? "Montant total sans frais inconnu\xa0: importez le phasage, ou saisissez les frais en euros."
              : `Montant total sans frais\xa0: ${formaterEuros(frais.prix_sans_frais)} (${
                  frais.source_prix_sans_frais === "phasage" ? "tiré du phasage" : "saisi dans HubSpot"
                }).`}
          </p>
          {CLES_FRAIS.map((cle) => (
            <ChampFrais
              key={cle}
              cle={cle}
              frais={frais}
              saisies={saisies}
              montant={apercu.montants[cle]}
              montantTotal={apercu.montantTotal}
              onChange={(saisie) => setModifiees({ ...saisies, [cle]: saisie })}
            />
          ))}
          <section aria-label="Ce qui sera écrit dans HubSpot" className="rounded-lg bg-muted/50 p-3">
            <DetailList disposition="pile" className="gap-y-2">
              {CLES_FRAIS.map((cle) => (
                <Montant key={cle} libelle={LIBELLES_FRAIS[cle]} valeur={apercu.montants[cle]} />
              ))}
              <Montant libelle="Montant total" valeur={apercu.montantTotal} />
            </DetailList>
            <p className="mt-2 text-xs text-muted-foreground">
              Aujourd'hui dans HubSpot&nbsp;:{" "}
              {frais.montant_transaction === null
                ? "non renseigné"
                : formaterEuros(frais.montant_transaction)}
            </p>
          </section>
        </>
      )}
    </FormDialog>
  );
}

function Montant({ libelle, valeur }: { libelle: string; valeur: number | null }) {
  return (
    <DetailItem libelle={libelle} className="flex items-baseline justify-between gap-4">
      <span className="tabular-nums">{formaterEuros(valeur)}</span>
    </DetailItem>
  );
}

/** Un frais : sa valeur, son unité, ce qu'il vaut dans l'autre, et d'où vient la règle tant
 *  qu'aucune n'est enregistrée. */
function ChampFrais({
  cle,
  frais,
  saisies,
  montant,
  montantTotal,
  onChange,
}: {
  cle: CleFrais;
  frais: FraisEtude;
  saisies: SaisiesFrais;
  montant: number | null;
  montantTotal: number | null;
  onChange: (saisie: SaisiesFrais[CleFrais]) => void;
}) {
  const saisie = saisies[cle];
  const enPourcentage = saisie.mode === "pourcentage";
  const servi = frais[cle];

  let equivalent: string | null = null;
  if (enPourcentage && montant !== null) equivalent = `Soit ${formaterEuros(montant)}`;
  if (!enPourcentage && montant !== null && montantTotal) {
    equivalent = `Soit ${pourcent((montant / montantTotal) * 100)} du montant total`;
  }
  let origine: string | null = null;
  if (servi.regle.provenance === "hubspot") origine = "Montant saisi dans HubSpot, gardé tel quel.";
  if (servi.regle.provenance === "defaut") {
    origine = `Défaut des Paramètres (${pourcent(servi.pourcentage_defaut)}).`;
  }
  const description = [equivalent, origine].filter(Boolean).join(" · ") || undefined;

  return (
    <div className="flex items-start gap-2">
      <FormField libelle={LIBELLES_FRAIS[cle]} description={description} className="flex-1">
        <InputGroup>
          <InputGroupInput
            type="number"
            inputMode="decimal"
            min={0}
            max={enPourcentage ? POURCENTAGE_MAX : undefined}
            // « any » : un pas de 0,01 refuse 15 au calcul flottant (15 / 0,01 ≠ 1 500).
            step="any"
            className="tabular-nums"
            value={saisie.valeur ?? ""}
            onChange={(e) => {
              const valeur = e.target.value === "" ? null : Number(e.target.value);
              onChange({ ...saisie, valeur: Number.isFinite(valeur) ? valeur : null });
            }}
          />
          <InputGroupAddon align="inline-end">
            <InputGroupText>{enPourcentage ? "%" : "€"}</InputGroupText>
          </InputGroupAddon>
        </InputGroup>
      </FormField>
      <SegmentedControl<ModeFrais>
        aria-label={`Unité\xa0: ${LIBELLES_FRAIS[cle].toLowerCase()}`}
        className="mt-6"
        valeur={saisie.mode}
        onValeurChange={(mode) => onChange(changerMode(saisie, mode, montant, montantTotal))}
        options={OPTIONS_MODE}
      />
    </div>
  );
}
