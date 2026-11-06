import {
  Alert,
  AlertDescription,
  AlertTitle,
  ErrorBanner,
  FormDialog,
  FormField,
  InputGroup,
  InputGroupAddon,
  InputGroupInput,
  InputGroupText,
  Loading,
} from "@etic-insa/ui";
import { useState } from "react";
import {
  useConfirmerRetribution,
  useLectureAOuverture,
  useLireRetribution,
} from "../../hooks/useActionsEtude";
import { formaterNombre } from "../../lib/format";
import type { FenetreRetribution } from "../../types/api";

/** Hors de l'intervalle usuel servi par le serveur : averti, jamais bloqué. */
function inhabituel(taux: number | null, fenetre: FenetreRetribution) {
  return (
    taux !== null &&
    (taux < fenetre.seuil_usuel_min_pourcent || taux > fenetre.seuil_usuel_max_pourcent)
  );
}

/**
 * HUB-12 depuis l'admin (ADM-06) — le taux de rétribution de chaque intervenant, en % entier du
 * prix du JEH. Relus à chaque ouverture (la lecture resynchronise : la liste des intervenants a
 * pu changer dans HubSpot) ; seuls les taux modifiés partent. Un taux inhabituel est accepté,
 * et signalé avant l'enregistrement par la phrase du serveur.
 */
export function DialogueRetribution({
  etudeId,
  nomContact,
  ouvert,
  onOuvertChange,
  onReussite,
}: {
  etudeId: string;
  nomContact: (hubspotContactId: string) => string;
  ouvert: boolean;
  onOuvertChange: (ouvert: boolean) => void;
  onReussite: (message: string) => void;
}) {
  const lecture = useLireRetribution(etudeId);
  const confirmation = useConfirmerRetribution(etudeId);
  const relire = useLectureAOuverture(lecture, ouvert);
  // Taux saisis, par contact ; un champ vidé retire la saisie (le taux enregistré reste).
  const [saisies, setSaisies] = useState<Record<string, string>>({});
  const fenetre = lecture.data;

  const lignes = (fenetre?.taux ?? []).map((ligne) => {
    const saisie = saisies[ligne.hubspot_contact_id];
    const valeur = saisie === undefined || saisie === "" ? ligne.taux_pourcent : Number(saisie);
    const modifie = valeur !== ligne.taux_pourcent && Number.isFinite(valeur);
    return {
      ...ligne,
      saisie: saisie ?? (ligne.taux_pourcent === null ? "" : String(ligne.taux_pourcent)),
      valeur,
      modifie,
      // Le verdict du serveur porte sur le taux enregistré ; une saisie se juge aux mêmes seuils.
      inhabituel: modifie && fenetre ? inhabituel(valeur, fenetre) : ligne.inhabituel,
    };
  });
  const modifies = lignes.filter((ligne) => ligne.modifie && ligne.valeur !== null);
  const inhabituels = lignes.filter((ligne) => ligne.inhabituel);
  // Le contrat n'admet qu'un pourcentage entier de 0 à 100 : refusé ici, sans aller-retour.
  const horsBornes = modifies.some(({ valeur }) => {
    const taux = valeur as number;
    return !Number.isInteger(taux) || taux < 0 || taux > 100;
  });

  let verrou: string | undefined;
  if (!fenetre) verrou = "Lecture des taux…";
  else if (modifies.length === 0) verrou = "Aucun taux modifié.";
  else if (horsBornes) verrou = "Un taux est un pourcentage entier, de 0 à 100.";

  async function envoyer() {
    const servie = await confirmation.mutateAsync(
      modifies.map((ligne) => ({
        hubspot_contact_id: ligne.hubspot_contact_id,
        taux_pourcent: ligne.valeur as number,
      })),
    );
    const signales = servie.taux
      .filter((ligne) => ligne.inhabituel)
      .map((ligne) => nomContact(ligne.hubspot_contact_id));
    onReussite(
      signales.length > 0
        ? `Taux enregistrés. Taux inhabituel\xa0: ${signales.join(", ")}.`
        : "Taux enregistrés.",
    );
  }

  return (
    <FormDialog
      ouvert={ouvert}
      onOuvertChange={onOuvertChange}
      modifie={modifies.length > 0}
      titre="Fixer les taux"
      description="Taux de rétribution&nbsp;: part du prix du JEH qui revient à chaque intervenant."
      libelleEnvoyer="Enregistrer les taux"
      verrouEnvoi={verrou}
      onEnvoyer={envoyer}
    >
      {lecture.isError ? (
        <ErrorBanner erreur={lecture.error} onReessayer={relire} />
      ) : !fenetre ? (
        <Loading libelle="Lecture des taux…" />
      ) : lignes.length === 0 ? (
        <p className="text-sm text-muted-foreground">L'étude n'a aucun intervenant.</p>
      ) : (
        <>
          {lignes.map((ligne) => (
            <FormField
              key={ligne.hubspot_contact_id}
              libelle={nomContact(ligne.hubspot_contact_id)}
              description={ligne.nb_jeh === null ? undefined : `${formaterNombre(ligne.nb_jeh)} JEH`}
            >
              <InputGroup className="max-w-32">
                <InputGroupInput
                  type="number"
                  inputMode="numeric"
                  min={0}
                  max={100}
                  step={1}
                  className="tabular-nums"
                  value={ligne.saisie}
                  onChange={(e) =>
                    setSaisies({ ...saisies, [ligne.hubspot_contact_id]: e.target.value })
                  }
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupText>%</InputGroupText>
                </InputGroupAddon>
              </InputGroup>
            </FormField>
          ))}
          {inhabituels.length > 0 && (
            <Alert variant="warning">
              <AlertTitle>
                Taux inhabituel :{" "}
                {inhabituels.map((ligne) => nomContact(ligne.hubspot_contact_id)).join(", ")}
              </AlertTitle>
              <AlertDescription>{fenetre.message_inhabituel}</AlertDescription>
            </Alert>
          )}
        </>
      )}
    </FormDialog>
  );
}
