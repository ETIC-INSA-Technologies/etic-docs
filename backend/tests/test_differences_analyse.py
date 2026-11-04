"""Ce qui change d'une liste du JSON (PHA-09) : rapprochement des éléments homonymes."""

from __future__ import annotations

from types import SimpleNamespace

from app.services import differences_analyse


def _livrable(nom: str, format_: str) -> SimpleNamespace:
    return SimpleNamespace(nom=nom, format=format_)


def _comparer(avant: list[SimpleNamespace], apres: list[SimpleNamespace]):
    return differences_analyse._liste(
        "livrables",
        avant,
        apres,
        cle=lambda livrable: livrable.nom,
        valeurs=lambda livrable: {"format": livrable.format},
        nom=lambda livrable: livrable.nom,
        champs=("format",),
    )


def test_pha09_le_retrait_d_un_livrable_homonyme_se_voit():
    """Deux livrables « Rapport » restent deux éléments : en retirer un est un retrait, pas une
    liste inchangée."""
    bloc = _comparer(
        [_livrable("Rapport", "PDF"), _livrable("Rapport", "Word")],
        [_livrable("Rapport", "PDF")],
    )

    assert bloc.inchanges == 1
    assert [element.libelle for element in bloc.retires] == ["Rapport"]
    assert bloc.ajoutes == ()
    assert bloc.modifies == ()


def test_pha09_deux_homonymes_se_rapprochent_dans_leur_ordre():
    bloc = _comparer(
        [_livrable("Rapport", "PDF"), _livrable("Rapport", "Word")],
        [_livrable("Rapport", "PDF"), _livrable("Rapport", "Excel")],
    )

    assert bloc.inchanges == 1
    (modifie,) = bloc.modifies
    assert [(champ.avant, champ.apres) for champ in modifie.champs] == [("Word", "Excel")]
