"""Ce qui change si une analyse est appliquée (PHA-09) : rapprochement des éléments homonymes
d'une liste du JSON, et propriétés de la transaction que le document écrit."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from app.schemas.extraction_phasage import ExtractionPhasage
from app.services import differences_analyse
from tests.phasage_exemples import extraction_complete


def _extraction(**champs) -> ExtractionPhasage:
    return ExtractionPhasage.model_validate({**extraction_complete(), **champs})


def test_pha09_le_document_donne_les_dates_et_la_garantie_qu_il_ecrit():
    extraction = _extraction(dates={"signature": None, "fin_etude": "2027-03-31"}, garantie_mois=3)

    assert differences_analyse.proprietes_du_document(extraction) == {
        "date_de_fin": "2027-03-31",
        "garantie": 3,
    }


def test_pha09_sans_garantie_ni_date_le_document_laisse_hubspot():
    assert differences_analyse.proprietes_du_document(_extraction()) == {}


def test_pha09_une_garantie_absente_n_est_jamais_un_manque():
    """Le fournisseur la déclare manquante : le filet retire ce manque, comme celui des dates."""
    extraction = _extraction(
        manques=[{"champ": "garantie_mois", "raison": "Le document ne dit pas la garantie."}]
    )

    assert extraction.garantie_mois is None
    assert extraction.manques == []


@pytest.mark.parametrize("mois", [0, -1, 1_201, 120_000])
def test_pha09_une_garantie_nulle_ou_hors_bornes_se_lit_absente_sans_rejeter_l_analyse(mois):
    extraction = _extraction(garantie_mois=mois)

    assert extraction.garantie_mois is None
    assert differences_analyse.proprietes_du_document(extraction) == {}


def test_pha09_une_garantie_se_compte_en_mois_entiers():
    with pytest.raises(ValidationError):
        _extraction(garantie_mois=2.5)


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


def test_pha09_les_limites_d_un_livrable_ne_se_nomment_pas_comme_celles_de_l_etude():
    """Les limites propres à un livrable sont comparées comme ses autres champs, sous leur nom."""
    bloc = differences_analyse._liste(
        "livrables",
        [SimpleNamespace(nom="Site", limites=None)],
        [SimpleNamespace(nom="Site", limites="Hébergement")],
        cle=lambda livrable: livrable.nom,
        valeurs=lambda livrable: {"limites": livrable.limites},
        nom=lambda livrable: livrable.nom,
        champs=differences_analyse._CHAMPS_LIVRABLE,
    )

    (modifie,) = bloc.modifies
    assert [(c.libelle, c.avant, c.apres) for c in modifie.champs] == [
        ("Limites du livrable", None, "Hébergement")
    ]
