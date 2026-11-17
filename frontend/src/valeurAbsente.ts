/** Une valeur absente s'écrit « - » partout (formateurs, `EmptyValue`, `DetailItem`
 *  d'@etic-insa/ui). Importé en premier par `main.tsx` et par la mise en place des tests, avant
 *  tout module qui pourrait formater une valeur absente à son chargement. */
import { setEmptyValue } from "@etic-insa/ui";

setEmptyValue("-");
