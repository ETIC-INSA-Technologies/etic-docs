import {
  DataTableRowActions,
  DropdownMenuAction,
  DropdownMenuItem,
  DropdownMenuSeparator,
} from "@etic-insa/ui";
import { Fragment } from "react";
import { useNavigate } from "react-router-dom";
import type { Document } from "../../types/api";
import { EntreeMenuExterne } from "../LienExterne";
import type { GestesActions } from "./actionsDocument";
import { gestesDocument, type GesteDocument } from "./gestesDocument";

/**
 * Entrées de menu d'une liste de gestes, un trait entre deux groupes : un geste impossible
 * reste visible, grisé, sa raison sous son libellé (comme « Plus d'actions » de
 * `DetailHeader`) ; un lien s'ouvre dans un nouvel onglet.
 */
export function EntreesGestes({ gestes }: { gestes: readonly GesteDocument[] }) {
  return gestes.map((geste, rang) => (
    <Fragment key={geste.cle}>
      {rang > 0 && gestes[rang - 1]?.groupe !== geste.groupe && <DropdownMenuSeparator />}
      {geste.href ? (
        <EntreeMenuExterne href={geste.href}>{geste.libelle}</EntreeMenuExterne>
      ) : (
        <DropdownMenuAction
          libelle={geste.libelle}
          destructif={geste.destructif}
          verrou={geste.verrou}
          description={geste.aide}
          onChoisir={geste.onChoisir}
        />
      )}
    </Fragment>
  ));
}

/** Les gestes d'un document, calculés seulement quand son menu s'ouvre. */
function GestesLigne({ document, actions }: { document: Document; actions: GestesActions }) {
  const naviguer = useNavigate();
  return (
    <EntreesGestes gestes={gestesDocument(document, actions, (adresse) => void naviguer(adresse))} />
  );
}

/**
 * Menu « … » d'une ligne de document (R3) : le détail, puis tous les gestes possibles sur le
 * document. Seul contenu de la fin de ligne.
 */
export function MenuLigneDocument({
  document,
  actions,
  onVoirDetail,
}: {
  document: Document;
  /** Les gestes de la page (`useActionsDocument`). */
  actions: GestesActions;
  /** Ouvre le tiroir du document : le chemin du clavier vers le détail. */
  onVoirDetail?: (document: Document) => void;
}) {
  return (
    <DataTableRowActions libelle={`Actions pour ${document.nom_fichier}`}>
      {onVoirDetail && (
        <>
          <DropdownMenuItem onClick={() => onVoirDetail(document)}>Voir le détail</DropdownMenuItem>
          <DropdownMenuSeparator />
        </>
      )}
      <GestesLigne document={document} actions={actions} />
    </DataTableRowActions>
  );
}
