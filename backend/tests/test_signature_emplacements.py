"""Emplacements des signatures dans le PDF exporté (`services/signature/emplacements.py`).

Les PDF sont fabriqués ici, avec pypdf seul : une page par flux de contenu écrit à la main, en
Helvetica (police standard, aucune police embarquée). Les flux imitent ce que fait l'export de
Google : texte découpé en plusieurs opérations, matrice courante qui retourne l'axe des y.
"""

from __future__ import annotations

import io

import pytest
from pypdf import PdfWriter
from pypdf.generic import ContentStream, DictionaryObject, NameObject

from app.services.rendus.marqueurs import forme_directive
from app.services.signature.emplacements import (
    LARGEUR_MOYENNE_EM,
    EmplacementSignature,
    EmplacementSignatureError,
    trouver_emplacements,
)

PRESIDENT = "{{#signature president}}"
RECIPIENT = "{{#signature recipient}}"


def _texte(x: float, y: float, contenu: str, taille: float = 10) -> str:
    """Un texte à la position (x, y), en Helvetica de `taille` points."""
    echappe = contenu.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    return f"BT /F1 {taille} Tf 1 1 1 rg {x} {y} Td ({echappe}) Tj ET\n"


def _pdf(*pages: str) -> bytes:
    """Un PDF A4 d'une page par flux de contenu."""
    ecrivain = PdfWriter()
    for flux in pages:
        page = ecrivain.add_blank_page(width=595, height=842)
        police = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
                NameObject("/Encoding"): NameObject("/WinAnsiEncoding"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): police})}
        )
        contenu = ContentStream(None, ecrivain)
        contenu.set_data(flux.encode("latin-1"))
        page.replace_contents(contenu)
    sortie = io.BytesIO()
    ecrivain.write(sortie)
    return sortie.getvalue()


def test_sig_chaque_directive_donne_sa_page_et_sa_position():
    pdf = _pdf(
        _texte(72, 760, "Convention d'étude") + _texte(100, 200, PRESIDENT),
        _texte(72, 760, "Page 2") + _texte(320, 150.5, RECIPIENT),
    )

    assert trouver_emplacements(pdf) == {
        "president": EmplacementSignature(page=1, x=100, y=200),
        "recipient": EmplacementSignature(page=2, x=320, y=150.5),
    }


def test_sig_une_directive_decoupee_en_fragments_se_retrouve():
    """L'export de Google découpe le texte : opérations `Tj` successives, `TJ` à crénage, et
    blancs que pypdf insère entre les morceaux. La directive se recolle sans eux."""
    flux = (
        "BT /F1 9 Tf 1 1 1 rg 90 300 Td ({{#sig) Tj (nature) Tj [( pres) -40 (ident}}) ] TJ ET\n"
        "BT /F1 9 Tf 1 1 1 rg 300 300 Td ({{#signature ) Tj ET\n"
        "BT /F1 9 Tf 1 1 1 rg 300 288 Td (recipient}}) Tj ET\n"
    )

    emplacements = trouver_emplacements(_pdf(flux))

    assert emplacements["president"] == EmplacementSignature(page=1, x=90, y=300)
    assert emplacements["recipient"] == EmplacementSignature(page=1, x=300, y=300)


def test_sig_la_matrice_courante_de_l_export_est_appliquee():
    """Google retourne l'axe des y (`1 0 0 -1 0 842 cm`, origine en haut) : la position rendue
    est celle de la page, origine en bas à gauche."""
    flux = (
        "q 1 0 0 -1 0 842 cm "
        "BT /F1 10 Tf 1 0 0 -1 120 700 Tm (" + PRESIDENT + ") Tj ET "
        "BT /F1 10 Tf 1 0 0 -1 360 700 Tm (" + RECIPIENT + ") Tj ET Q\n"
    )

    emplacements = trouver_emplacements(_pdf(flux))

    assert emplacements["president"] == EmplacementSignature(page=1, x=120, y=142)
    assert emplacements["recipient"] == EmplacementSignature(page=1, x=360, y=142)


def test_sig_une_directive_precedee_de_texte_est_estimee_dans_son_fragment():
    flux = _texte(100, 400, "Pour ETIC : " + PRESIDENT, taille=12) + _texte(100, 300, RECIPIENT)

    emplacements = trouver_emplacements(_pdf(flux))

    avance = len("Pour ETIC : ") * LARGEUR_MOYENNE_EM * 12
    assert emplacements["president"] == EmplacementSignature(page=1, x=100 + avance, y=400)


def test_sig_une_directive_absente_est_nommee():
    pdf = _pdf(_texte(100, 200, PRESIDENT))

    with pytest.raises(EmplacementSignatureError) as erreur:
        trouver_emplacements(pdf)

    assert erreur.value.role == "recipient"
    assert erreur.value.occurrences == 0
    assert forme_directive("recipient") in str(erreur.value)


def test_sig_une_directive_en_double_est_refusee_meme_sur_deux_pages():
    pdf = _pdf(
        _texte(100, 200, PRESIDENT) + _texte(100, 100, RECIPIENT),
        _texte(100, 200, PRESIDENT),
    )

    with pytest.raises(EmplacementSignatureError) as erreur:
        trouver_emplacements(pdf)

    assert erreur.value.role == "president"
    assert erreur.value.occurrences == 2
    assert "2 fois" in str(erreur.value)


def test_sig_une_directive_a_l_argument_inconnu_ne_compte_pas():
    pdf = _pdf(_texte(100, 200, "{{#signature presidente}}") + _texte(100, 100, RECIPIENT))

    with pytest.raises(EmplacementSignatureError) as erreur:
        trouver_emplacements(pdf)

    assert (erreur.value.role, erreur.value.occurrences) == ("president", 0)


def test_sig_seuls_les_signataires_demandes_sont_cherches():
    pdf = _pdf(_texte(50, 60, RECIPIENT))

    assert trouver_emplacements(pdf, roles=("recipient",)) == {
        "recipient": EmplacementSignature(page=1, x=50, y=60)
    }
