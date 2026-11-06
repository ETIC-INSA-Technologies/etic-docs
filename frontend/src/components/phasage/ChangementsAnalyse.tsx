import { Alert, AlertDescription, SectionCard, compte } from "@etic-insa/ui";
import { CircleAlertIcon } from "lucide-react";
import type { ChangementsPhasage, DifferencesBloc, ProprieteMiseAJour } from "../../types/api";
import { BlocTitre } from "../BlocTitre";

/**
 * PHA-09 — ce que l'application de l'analyse changera, dans l'ordre du résultat : « Ce qui
 * change » dans le JSON d'étude (ajouts, modifications, retraits, ancienne valeur → nouvelle),
 * « Mis à jour dans HubSpot » (une ligne par propriété de la transaction, marquée), puis
 * l'avertissement sur le montant, qui n'empêche rien. Valeurs et libellés sont rédigés par le
 * serveur : rien n'est reformaté ici.
 */
export function ChangementsAnalyse({ changements }: { changements: ChangementsPhasage }) {
  const blocs = changements.differences.filter(
    (bloc) => bloc.ajoutes.length + bloc.modifies.length + bloc.retires.length > 0,
  );
  const inchanges = changements.differences.filter((bloc) => bloc.inchanges > 0);

  return (
    <div className="flex flex-col gap-4">
      <SectionCard titre="Ce qui change">
        <div className="flex flex-col gap-4">
          {blocs.length === 0 && (
            <p className="text-sm text-muted-foreground">Aucun changement dans le JSON d'étude.</p>
          )}
          {blocs.map((bloc) => (
            <Bloc key={bloc.bloc} bloc={bloc} />
          ))}
          {inchanges.length > 0 && (
            <ul className="flex flex-col gap-1 border-t pt-3 text-sm text-muted-foreground">
              {inchanges.map((bloc) => (
                <li key={bloc.bloc}>
                  {bloc.libelle} : {compte(bloc.inchanges, "inchangé")}
                </li>
              ))}
            </ul>
          )}
        </div>
      </SectionCard>

      {changements.proprietes_hubspot.length > 0 && (
        <MisAJourHubSpot proprietes={changements.proprietes_hubspot} />
      )}

      {changements.avertissement_montant && (
        <Alert variant="warning" role="status">
          <AlertDescription>{changements.avertissement_montant}</AlertDescription>
        </Alert>
      )}
    </div>
  );
}

function Bloc({ bloc }: { bloc: DifferencesBloc }) {
  return (
    <BlocTitre titre={bloc.libelle}>
      <ul className="flex flex-col gap-2">
        {bloc.ajoutes.map((element) => (
          <Element key={`ajout-${element.libelle}`} nature="Ajout" element={element} />
        ))}
        {bloc.modifies.map((element) => (
          <Element key={`modif-${element.libelle}`} nature="Modification" element={element} />
        ))}
        {bloc.retires.map((element) => (
          <Element key={`retrait-${element.libelle}`} nature="Retrait" element={element} />
        ))}
      </ul>
    </BlocTitre>
  );
}

function Element({
  nature,
  element,
}: {
  nature: "Ajout" | "Modification" | "Retrait";
  element: DifferencesBloc["ajoutes"][number];
}) {
  return (
    <li className="rounded-lg border px-3 py-2">
      <p className="text-sm">
        <span className="mr-2 text-xs font-medium text-muted-foreground">{nature}</span>
        <span className="font-medium">{element.libelle}</span>
      </p>
      {element.champs.length > 0 && (
        <ul className="mt-1 flex flex-col gap-0.5 text-sm">
          {element.champs.map((champ) => (
            <li key={champ.champ} className="text-muted-foreground">
              <span className="text-foreground">{champ.libelle}</span> :{" "}
              {/* Ajouté ou retiré, l'élément porte ses valeurs seules (`avant` nul). */}
              {nature === "Modification" && (
                <>
                  <span className="line-through">{champ.avant ?? "vide"}</span>
                  {" → "}
                </>
              )}
              <span className="text-foreground">{champ.apres ?? "vide"}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** Les propriétés de la transaction que l'application met à jour, montants puis dates :
 *  chacune marquée, sa valeur actuelle (reflet de la dernière synchronisation) puis la
 *  nouvelle. */
function MisAJourHubSpot({ proprietes }: { proprietes: ProprieteMiseAJour[] }) {
  return (
    <SectionCard titre="Mis à jour dans HubSpot">
      <ul className="flex flex-col divide-y">
        {proprietes.map((propriete) => (
          <li
            key={propriete.propriete}
            className="flex items-start gap-3 py-2 text-sm first:pt-0 last:pb-0"
          >
            <CircleAlertIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
            <span className="min-w-0">
              <span className="font-medium">{propriete.libelle}</span>
              <span className="text-muted-foreground">
                {"\xa0: "}
                {propriete.actuelle ?? "vide"}
                {" → "}
              </span>
              <span>{propriete.nouvelle}</span>
            </span>
          </li>
        ))}
      </ul>
    </SectionCard>
  );
}
