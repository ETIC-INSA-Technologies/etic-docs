"""Typographie française des valeurs affichées ou imprimées — une seule écriture par forme.

Montants, nombres, pourcentages, durées et dates : chaque forme s'écrit ici une fois, et les
services qui rédigent un document (`services/resolution_balises.py`, GEN-02) ou un écran
(`services/redaction_incoherences.py`, `differences_analyse.py`, `montants_hubspot.py`) la
lisent sans import croisé — `core` ne dépend d'aucun service.

Un montant a deux écritures, et deux seulement :

- **document** (`montant_document`) : tout ce qui part dans Google Docs ou Slides garde ses
  centimes, même nuls (`1 800,00 €`) — valeur contractuelle ;
- **écran** (`montant_ecran`) : un message, une comparaison, un libellé servi par l'API ;
  un montant rond s'y écrit sans centimes (`1 800 €`), un autre les garde (`1 234,50 €`),
  la règle de `formaterMontant` (`@etic-insa/ui`) qu'appliquent l'admin et la carte.

Les deux arrondissent au même centime (`au_centime`) : un écran et le document qu'il compare ne
disent jamais deux prix différents.

Il fixe aussi le guillemet des textes générés (`entre_guillemets`) : droit, jamais français.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date
from decimal import ROUND_HALF_UP, Context, Decimal, InvalidOperation
from typing import Any, Final

#: Séparateur des milliers : espace fine insécable (U+202F), comme l'usage typographique français.
FINE_INSECABLE: Final[str] = " "

#: Espace insécable (U+00A0) avant un symbole ou une unité : `1 800,00 €` et `4 JEH` ne se
#: coupent pas en fin de ligne.
INSECABLE: Final[str] = " "

#: Symbole monétaire de l'euro, précédé de son insécable : la forme française met le symbole
#: **après** le montant, contrairement à l'anglaise.
SYMBOLE_EURO: Final[str] = "€"

#: Le guillemet de tout texte que la génération écrit dans un document : droit, celui que tape
#: un commercial qui retouche le document (2026-10-20). Jamais de guillemets français.
GUILLEMET: Final[str] = '"'


def entre_guillemets(texte: str) -> str:
    """`Rapport` → `"Rapport"` : la seule façon dont la génération cite un nom dans un document.

    Les écrans de l'admin et de la carte, eux, gardent leurs propres conventions."""
    return f"{GUILLEMET}{texte}{GUILLEMET}"


def minuscule_initiale(libelle: str) -> str:
    """Un libellé cité dans une phrase : « Montant total » → « montant total »."""
    return libelle[:1].lower() + libelle[1:]


def nom_de_famille(nom: Any) -> Any:
    """`Busillet` → `BUSILLET` : un nom de famille s'imprime en majuscules dans un document,
    accents compris (« BÉRARD »). Lettre à lettre : une lettre sans majuscule d'une seule lettre
    reste telle quelle (« WEIß », pas « WEISS » : l'orthographe du nom ne change pas). Un
    non-texte ou un texte vide passe tel quel : son absence reste une absence."""
    if isinstance(nom, str) and (net := nom.strip()):
        return "".join(c.upper() if len(c.upper()) == 1 else c for c in net)
    return nom


def enumeration(termes: Sequence[str]) -> str:
    """« A », « A et B », « A, B et C » : la liste d'une phrase française ; vide sans terme."""
    if len(termes) < 2:
        return "".join(termes)
    return f"{', '.join(termes[:-1])} et {termes[-1]}"


def _ecriture_decimale(valeur: Decimal | float) -> Decimal:
    """Le nombre tel qu'il s'écrit : un flottant ramené à 9 décimales, assez pour tout montant et
    trop peu pour le bruit d'un calcul binaire (250,005 calculé vaut 250.00499999999997) ; un
    `Decimal` tel quel."""
    return valeur if isinstance(valeur, Decimal) else Decimal(f"{valeur:.9f}")


#: Contexte des arrondis : assez de chiffres pour le plus grand flottant (environ 309 avant la
#: virgule), là où les 28 par défaut lèveraient `InvalidOperation` dès 10²⁶ au centime.
_CONTEXTE_ARRONDI: Final[Context] = Context(prec=400)


def _arrondi(valeur: Decimal | float, pas: Decimal) -> Decimal:
    """Demi vers le haut au `pas`, sur l'écriture décimale ; une valeur non finie reste telle."""
    exacte = _ecriture_decimale(valeur)
    if not exacte.is_finite():
        return exacte
    return exacte.quantize(pas, rounding=ROUND_HALF_UP, context=_CONTEXTE_ARRONDI)


def nombre_francais(valeur: float, *, decimales: int) -> str:
    """`1800.0` → `1 800,00` : virgule décimale, milliers séparés d'une fine insécable.

    Arrondi au plus proche, la moitié vers le haut, sur l'écriture décimale du nombre — la règle
    d'`au_centime` et de `montant_en_lettres` : un même montant s'écrit au même centime en
    chiffres, en lettres et dans le JSON (`0.125` → `0,13`, et non `0,12` comme le ferait
    l'arrondi binaire de `float`).
    """
    arrondi = _arrondi(valeur, Decimal(1).scaleb(-decimales))
    brut = f"{arrondi:,.{decimales}f}"
    return brut.replace(",", FINE_INSECABLE).replace(".", ",")


#: Un centime : le pas de `au_centime`.
_CENTIME: Final[Decimal] = Decimal("0.01")


def au_centime(valeur: Decimal | float) -> Decimal:
    """Un montant arrondi au centime, **demi vers le haut**, sur son écriture décimale : 1 234,125 €
    donne 1 234,13 €, comme l'impression de tout montant (`nombre_francais`), et non l'arrondi au
    pair de `round`. Recopié par l'admin (`arrondiAuCentieme`) et la carte (`arrondirCentime`) ;
    `backend/tests/parite_frais.json` vérifie les trois."""
    return _arrondi(valeur, _CENTIME)


def decimal_court(valeur: float) -> str:
    """`30` → `30`, `12.5` → `12,5` : virgule décimale, sans zéro inutile — un taux, une durée,
    jamais un montant (`nombre_francais`)."""
    return f"{valeur:g}".replace(".", ",")


def pourcentage_francais(valeur: float) -> str:
    """`30` → `30 %`, `12.5` → `12,5 %` : virgule décimale, sans zéro inutile, et l'insécable
    avant le signe. `valeur` est déjà un pourcentage (`core/taux.en_pourcent` pour un taux)."""
    return f"{decimal_court(valeur)}{INSECABLE}%"


def duree_en_mois(valeur: float) -> str:
    """`3` → `3 mois`, `1.5` → `1,5 mois` : une durée en mois — celle d'une garantie, en mois
    entiers ; une valeur non entière, que seul HubSpot peut porter, garde sa décimale. Même
    écriture à l'aperçu d'une analyse et dans un écran d'incohérence."""
    return f"{decimal_court(float(valeur))} mois"


def nombre_ecran(valeur: float) -> str:
    """`4` → `4`, `2.5` → `2,50`, `1234` → `1 234` : un nombre d'écran, au centime, sans
    décimales s'il est rond une fois arrondi."""
    arrondi = au_centime(valeur)
    entier = arrondi.is_finite() and arrondi == arrondi.to_integral_value()
    return nombre_francais(float(valeur), decimales=0 if entier else 2)


def montant_document(valeur: float) -> str:
    """Montant d'un document généré : `1 800,00 €` — deux décimales, toujours.

    Les centimes sont écrits même nuls (`4,00 €`) : un prix contractuel s'écrit au centime, et
    un montant tronqué à l'euro dans une convention se lirait comme un arrondi consenti. Un
    écran, et le tableau de budget d'un document (format `montant_court`), prennent
    `montant_ecran`.
    """
    return f"{nombre_francais(float(valeur), decimales=2)}{INSECABLE}{SYMBOLE_EURO}"


def montant_ecran(valeur: float) -> str:
    """Montant d'un écran (message, comparaison, libellé servi par l'API) : `1 800 €` s'il est
    rond au centime, `1 234,50 €` sinon — la règle de `formaterMontant` (`@etic-insa/ui`).

    Dans un document généré, seulement au format `montant_court`, que choisit une balise (le
    tableau de budget) : rien n'y est arrondi, un montant non entier garde ses centimes.
    Ailleurs, `montant_document` les écrit toujours.
    """
    return f"{nombre_ecran(valeur)}{INSECABLE}{SYMBOLE_EURO}"


#: Mois en toutes lettres — un document contractuel écrit « 15 décembre 2026 ».
_MOIS: Final[tuple[str, ...]] = (
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
)


def jeh_avec_unite(nombre: int) -> str:
    """« 12 JEH », « 1 JEH » : « JEH » invariable, séparé par une espace insécable."""
    return f"{nombre}{INSECABLE}JEH"


def date_courte(jour: date) -> str:
    """`2026-09-01` → `01/09/2026` : la date d'un écran ou d'un message."""
    return jour.strftime("%d/%m/%Y")


def date_longue(jour: date) -> str:
    """`2026-09-01` → `1er septembre 2026` : la date d'un document généré."""
    quantieme = "1er" if jour.day == 1 else str(jour.day)
    return f"{quantieme} {_MOIS[jour.month - 1]} {jour.year}"


_UNITES: Final[tuple[str, ...]] = (
    "zéro",
    "un",
    "deux",
    "trois",
    "quatre",
    "cinq",
    "six",
    "sept",
    "huit",
    "neuf",
    "dix",
    "onze",
    "douze",
    "treize",
    "quatorze",
    "quinze",
    "seize",
    "dix-sept",
    "dix-huit",
    "dix-neuf",
)

_DIZAINES: Final[tuple[str, ...]] = (
    "",
    "",
    "vingt",
    "trente",
    "quarante",
    "cinquante",
    "soixante",
)

#: Plafond du montant en lettres : mille milliards exclus, au-delà d'un contrat d'étude.
_PLAFOND_LETTRES: Final[int] = 10**12


def _dizaines_en_lettres(n: int, *, final: bool) -> str:
    """De 1 à 99 ; `final` : le nombre termine le groupe (« quatre-vingts », sinon « -vingt »)."""
    if n < 20:
        return _UNITES[n]
    dizaine, unite = divmod(n, 10)
    if dizaine in (7, 9):  # soixante-dix, quatre-vingt-dix : la base est 60 ou 80 + 10 à 19
        base = "soixante" if dizaine == 7 else "quatre-vingt"
        reste = 10 + unite
        if dizaine == 7 and unite == 1:
            return "soixante et onze"
        return f"{base}-{_UNITES[reste]}"
    if dizaine == 8:
        if unite == 0:
            return "quatre-vingts" if final else "quatre-vingt"
        return f"quatre-vingt-{_UNITES[unite]}"
    nom = _DIZAINES[dizaine]
    if unite == 0:
        return nom
    return f"{nom} et un" if unite == 1 else f"{nom}-{_UNITES[unite]}"


def _groupe_en_lettres(n: int, *, final: bool) -> str:
    """De 1 à 999. `final` : le groupe peut prendre le pluriel de « cent » et « vingt »."""
    centaines, reste = divmod(n, 100)
    morceaux: list[str] = []
    if centaines:
        mot = "cent" if centaines == 1 else f"{_UNITES[centaines]} cent"
        morceaux.append(mot + ("s" if centaines > 1 and reste == 0 and final else ""))
    if reste:
        morceaux.append(_dizaines_en_lettres(reste, final=final))
    return " ".join(morceaux)


def _entier_en_lettres(n: int) -> str:
    """Un entier de 0 à 999 999 999 999 en toutes lettres (orthographe traditionnelle)."""
    if n == 0:
        return _UNITES[0]
    milliards, reste = divmod(n, 10**9)
    millions, reste = divmod(reste, 10**6)
    milliers, unites = divmod(reste, 1000)
    morceaux: list[str] = []
    for valeur, nom in ((milliards, "milliard"), (millions, "million")):
        if valeur:
            # Milliard et million sont des noms : « deux cents millions », « quatre-vingts
            # millions » prennent leur s même suivis d'autre chose.
            pluriel = "s" if valeur > 1 else ""
            morceaux.append(f"{_groupe_en_lettres(valeur, final=True)} {nom}{pluriel}")
    if milliers:
        # « mille » est invariable : « deux cent mille », « quatre-vingt mille » sans s.
        tete = "" if milliers == 1 else f"{_groupe_en_lettres(milliers, final=False)} "
        morceaux.append(f"{tete}mille")
    if unites:
        morceaux.append(_groupe_en_lettres(unites, final=True))
    return " ".join(morceaux)


def montant_en_lettres(montant: Decimal | float | int) -> str:
    """Montant en euros en toutes lettres : `3900` → `trois mille neuf cents euros`.

    Usage des contrats français, orthographe traditionnelle :

    - trait d'union seulement sous cent (`quatre-vingt-un`, `dix-sept`), jamais entre les
      centaines et le reste (`deux cent un`, `mille deux cents`) ; « et » devant un, sauf
      quatre-vingt-un (`vingt et un`, `soixante et onze`, `cent un`) ;
    - « vingt » (dans quatre-vingts) et « cent » prennent le s quand ils terminent le nombre et
      sont multipliés : `quatre-vingts`, `deux cents`, mais `quatre-vingt-un`, `deux cent un`,
      `deux cent mille` ;
    - « mille » est invariable et ne prend pas de « un » (`mille`, `deux mille`) ; « million » et
      « milliard » s'accordent, et leur multiplicande garde son s (`deux cents millions`) ;
    - « euro » est singulier jusqu'à 1 inclus (`zéro euro`, `un euro`, `deux euros`), et
      s'écrit « d'euros » après un million ou un milliard entier (`deux millions d'euros`) ;
    - les centimes suivent : `douze euros et trente centimes`, `un centime` ; sans euros, le
      montant se réduit aux centimes (`cinquante centimes`) ;
    - le montant est arrondi au centime (demi vers le haut).

    Raises:
        ValueError: montant négatif, non fini, ou supérieur ou égal à mille milliards.
    """
    try:
        valeur = _ecriture_decimale(montant)
    except (InvalidOperation, TypeError, ValueError) as exc:
        raise ValueError(f"Montant illisible : {montant!r}.") from exc
    if not valeur.is_finite():
        raise ValueError(f"Montant non fini : {montant!r}.")
    if valeur < 0:
        raise ValueError(f"Montant négatif : {montant!r}.")
    centimes_totaux = int(au_centime(valeur) * 100)
    euros, centimes = divmod(centimes_totaux, 100)
    if euros >= _PLAFOND_LETTRES:
        raise ValueError(f"Montant trop grand pour être écrit en lettres : {montant!r}.")
    morceaux: list[str] = []
    if euros or not centimes:
        nom = "euro" if euros < 2 else "euros"
        if euros and euros % 10**6 == 0:
            nom = "d'euros"
        morceaux.append(f"{_entier_en_lettres(euros)} {nom}")
    if centimes:
        nom = "centime" if centimes == 1 else "centimes"
        morceaux.append(f"{_entier_en_lettres(centimes)} {nom}")
    return " et ".join(morceaux)
