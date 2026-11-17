/**
 * Valeur absente d'une cellule : un tiret « - » en gris, que les lecteurs d'écran entendent
 * « non renseigné ». `EmptyValue` d'@etic-insa/ui fait de même avec un tiret cadratin « — »,
 * que l'admin n'affiche nulle part.
 */
export function ValeurAbsente() {
  return (
    <span className="text-muted-foreground">
      <span aria-hidden="true">-</span>
      <span className="sr-only">non renseigné</span>
    </span>
  );
}
