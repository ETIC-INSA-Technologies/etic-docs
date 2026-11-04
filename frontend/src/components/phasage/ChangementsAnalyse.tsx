import type {
  ChangementsPhasage,
  DifferencesBloc,
  ProprieteMiseAJour,
} from "../../types/api";
import { Card, CardBody, CardHeader } from "../Card";

/**
 * PHA-09 — ce que l'application de l'analyse changera, dans l'ordre de l'aperçu : « Ce qui
 * change » dans le JSON d'étude (ajouts, modifications, retraits, ancienne valeur → nouvelle),
 * « Mis à jour dans HubSpot » (une ligne par propriété de la transaction, marquée d'un « ! »
 * jaune), puis l'avertissement sur le montant, qui n'empêche rien. Valeurs et libellés sont
 * rédigés par le serveur : rien n'est reformaté ici.
 */
export function ChangementsAnalyse({ changements }: { changements: ChangementsPhasage }) {
  const blocs = changements.differences.filter(
    (bloc) => bloc.ajoutes.length + bloc.modifies.length + bloc.retires.length > 0,
  );
  const inchanges = changements.differences.filter((bloc) => bloc.inchanges > 0);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader titre="Ce qui change" />
        <CardBody className="space-y-4">
          {blocs.length === 0 && (
            <p className="text-sm text-muted">Aucun changement dans le JSON d'étude.</p>
          )}
          {blocs.map((bloc) => (
            <Bloc key={bloc.bloc} bloc={bloc} />
          ))}
          {inchanges.length > 0 && (
            <ul className="space-y-1 border-t border-line pt-3 text-sm text-muted">
              {inchanges.map((bloc) => (
                <li key={bloc.bloc}>
                  {bloc.libelle} : {bloc.inchanges === 1 ? "1 inchangé" : `${bloc.inchanges} inchangés`}
                </li>
              ))}
            </ul>
          )}
        </CardBody>
      </Card>

      {changements.proprietes_hubspot.length > 0 && (
        <MisAJourHubSpot proprietes={changements.proprietes_hubspot} />
      )}

      {changements.avertissement_montant && (
        <div role="status" className="rounded-md border border-warn/30 bg-warn/5 px-3 py-2">
          <p className="max-w-prose text-sm text-ink">{changements.avertissement_montant}</p>
        </div>
      )}
    </div>
  );
}

function Bloc({ bloc }: { bloc: DifferencesBloc }) {
  return (
    <section>
      <h3 className="mb-2 text-xs font-semibold tracking-wide text-muted uppercase">
        {bloc.libelle}
      </h3>
      <ul className="space-y-2">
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
    </section>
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
    <li className="rounded-md border border-line px-3 py-2">
      <p className="text-sm text-ink">
        <span className="mr-2 text-xs font-medium text-muted">{nature}</span>
        <span className="font-medium">{element.libelle}</span>
      </p>
      {element.champs.length > 0 && (
        <ul className="mt-1 space-y-0.5 text-sm">
          {element.champs.map((champ) => (
            <li key={champ.champ} className="text-muted">
              <span className="text-ink">{champ.libelle}</span> :{" "}
              {/* Ajouté ou retiré, l'élément porte ses valeurs seules (`avant` nul). */}
              {nature === "Modification" && (
                <>
                  <span className="line-through">{champ.avant ?? "vide"}</span>
                  {" → "}
                </>
              )}
              <span className="text-ink">{champ.apres ?? "vide"}</span>
            </li>
          ))}
        </ul>
      )}
    </li>
  );
}

/** Les propriétés de la transaction que l'application met à jour, montants puis dates :
 *  chacune marquée d'un « ! » jaune, sa valeur actuelle (reflet de la dernière synchronisation)
 *  puis la nouvelle. */
function MisAJourHubSpot({ proprietes }: { proprietes: ProprieteMiseAJour[] }) {
  return (
    <Card>
      <CardHeader titre="Mis à jour dans HubSpot" />
      <ul className="divide-y divide-line">
        {proprietes.map((propriete) => (
          <li key={propriete.propriete} className="flex items-start gap-3 px-4 py-2 text-sm">
            <span
              aria-hidden="true"
              className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-warn/15 text-xs font-bold text-warn"
            >
              !
            </span>
            <span className="min-w-0">
              <span className="font-medium text-ink">{propriete.libelle}</span>
              <span className="text-muted">
                {" : "}
                {propriete.actuelle ?? "vide"}
                {" → "}
              </span>
              <span className="text-ink">{propriete.nouvelle}</span>
            </span>
          </li>
        ))}
      </ul>
    </Card>
  );
}
