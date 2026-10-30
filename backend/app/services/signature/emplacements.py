"""Emplacements des signatures dans le PDF exporté d'un document (signature électronique).

Le template pose, en texte blanc, une directive par signataire : `{{#signature president}}` et
`{{#signature recipient}}` (`rendus.marqueurs.ROLES_SIGNATURE`). La génération les laisse en
place ; ce module les retrouve dans le PDF exporté et rend, pour chacune, la page et la position
où le prestataire apposera la signature.

**Lecture.** Le texte de chaque page est lu par pypdf (`PageObject.extract_text`, visiteur de
texte) : chaque fragment arrive avec sa matrice de texte et la matrice courante. L'export de
Google découpe le texte en fragments à sa guise — une couleur, une police, un crénage suffisent
—, et pypdf y insère des espaces et des retours à la ligne de son cru : les fragments d'une page
sont recollés **sans aucun blanc**, et la directive y est cherchée sous la même forme
(`{{#signaturepresident}}`). Une directive ne s'étend jamais sur deux pages.

**Coordonnées.** En points PDF, dans l'espace de la page : origine **en bas à gauche**, x vers la
droite, y vers le haut — l'espace utilisateur du PDF, matrice courante (`cm`) appliquée. Le point
rendu est l'**origine de la ligne de base** du premier caractère de la directive. Quand la
directive ne commence pas son fragment (du texte la précède sur la même ligne), son abscisse est
estimée : `LARGEUR_MOYENNE_EM` par caractère qui la précède, à la taille de sa police. Une
directive seule dans son paragraphe ou sa cellule est placée exactement.

**Hypothèse à confirmer avec le prestataire** (`coordinates_type=pdf`) : même origine, même unité,
et le point donné est le coin bas-gauche de la signature. Si le prestataire attend le coin
haut-gauche, ou une autre unité, la conversion se fait chez l'appelant, pas ici.

Du calcul pur sur des octets, sans appel ni état. Il peut coûter sur un long PDF : l'appelant le
fait tourner hors de la boucle d'événements (`run_in_threadpool`).
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from pypdf import PdfReader

from app.integrations.signature.base import EmplacementSignature
from app.services.rendus.marqueurs import ROLES_SIGNATURE, forme_directive

#: Largeur moyenne d'un caractère, en fraction de la taille de la police : l'estimation de
#: l'abscisse d'une directive précédée de texte dans son fragment.
LARGEUR_MOYENNE_EM: Final[float] = 0.5

_Matrice = tuple[float, float, float, float, float, float]


class EmplacementSignatureError(LookupError):
    """La directive d'un signataire n'est pas, une fois et une seule, dans le PDF :
    `occurrences` vaut 0 (absente — le template ne la porte pas, ou un bloc retiré l'a
    emportée) ou plus de 1 (en double — posée deux fois, ou dans un rendu répété)."""

    def __init__(self, role: str, occurrences: int) -> None:
        directive = forme_directive(role)
        if occurrences == 0:
            message = (
                f"Le PDF ne porte pas « {directive} » : l'emplacement de cette signature est "
                "inconnu. Posez la directive dans le template, en texte blanc, à l'endroit de "
                "la signature, puis régénérez le document."
            )
        else:
            message = (
                f"Le PDF porte {occurrences} fois « {directive} » : l'emplacement de cette "
                "signature est ambigu. Le template ne doit la porter qu'une fois, hors d'un "
                "rendu répété."
            )
        super().__init__(message)
        self.role = role
        self.occurrences = occurrences


@dataclass(frozen=True, slots=True)
class _Caractere:
    """Un caractère visible d'une page, avec le fragment qui le porte."""

    matrice: _Matrice
    taille: float
    rang: int


def _produit(m1: Sequence[float], m2: Sequence[float]) -> _Matrice:
    """`m1 × m2`, matrices PDF `[a b c d e f]` (convention du vecteur ligne)."""
    a1, b1, c1, d1, e1, f1 = (float(v) for v in m1[:6])
    a2, b2, c2, d2, e2, f2 = (float(v) for v in m2[:6])
    return (
        a1 * a2 + b1 * c2,
        a1 * b2 + b1 * d2,
        c1 * a2 + d1 * c2,
        c1 * b2 + d1 * d2,
        e1 * a2 + f1 * c2 + e2,
        e1 * b2 + f1 * d2 + f2,
    )


def _caracteres(page: Any) -> tuple[str, list[_Caractere]]:
    """Le texte visible d'une page, sans aucun blanc, et pour chaque caractère son fragment."""
    texte: list[str] = []
    caracteres: list[_Caractere] = []

    def visiter(
        contenu: str, cm: Sequence[float], tm: Sequence[float], _police: Any, taille: float
    ) -> None:
        if not contenu:
            return
        matrice = _produit(tm, cm)
        # Les blancs de tête sont ceux que pypdf insère pour un écart avec le fragment
        # précédent : le fragment, lui, commence à sa matrice.
        tete = len(contenu) - len(contenu.lstrip())
        for rang, caractere in enumerate(contenu):
            if caractere.isspace():
                continue
            texte.append(caractere)
            caracteres.append(_Caractere(matrice, float(taille or 0.0), rang - tete))

    page.extract_text(visitor_text=visiter)
    return "".join(texte), caracteres


def _position(caractere: _Caractere) -> tuple[float, float]:
    """Origine de la ligne de base du caractère : celle de son fragment, avancée de
    `LARGEUR_MOYENNE_EM` par caractère qui le précède dans le fragment."""
    a, b, _c, _d, e, f = caractere.matrice
    avance = caractere.rang * LARGEUR_MOYENNE_EM * caractere.taille
    return e + avance * a, f + avance * b


def trouver_emplacements(
    pdf: bytes, roles: Sequence[str] = ROLES_SIGNATURE
) -> dict[str, EmplacementSignature]:
    """L'emplacement de chaque signataire de `roles` dans le PDF : sa directive, trouvée une fois
    et une seule (`EmplacementSignatureError` sinon, pour le premier signataire en défaut, dans
    l'ordre de `roles`). Les erreurs de lecture de pypdf (`PdfReadError`) passent telles
    quelles : un PDF illisible n'est pas une directive absente."""
    lecteur = PdfReader(io.BytesIO(pdf))
    cherchees = {role: "".join(forme_directive(role).split()) for role in roles}
    trouves: dict[str, list[EmplacementSignature]] = {role: [] for role in roles}
    for numero, page in enumerate(lecteur.pages, start=1):
        texte, caracteres = _caracteres(page)
        for role, compacte in cherchees.items():
            debut = texte.find(compacte)
            while debut >= 0:
                x, y = _position(caracteres[debut])
                trouves[role].append(
                    EmplacementSignature(page=numero, x=round(x, 2), y=round(y, 2))
                )
                debut = texte.find(compacte, debut + len(compacte))
    for role in roles:
        if len(trouves[role]) != 1:
            raise EmplacementSignatureError(role, len(trouves[role]))
    return {role: trouves[role][0] for role in roles}
