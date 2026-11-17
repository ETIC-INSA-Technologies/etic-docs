/**
 * Ajoute (`present`) ou retire `element` d'un ensemble tenu dans un état React, sans le modifier :
 * rend un nouvel ensemble, ou le même quand rien ne change (le composant ne se redessine pas).
 */
export function basculer<T>(ensemble: ReadonlySet<T>, element: T, present: boolean): ReadonlySet<T> {
  if (ensemble.has(element) === present) return ensemble;
  const suivant = new Set(ensemble);
  if (present) suivant.add(element);
  else suivant.delete(element);
  return suivant;
}
