"""Photos des membres dans un document généré (GEN-19) — « Vos contacts ».

Un template Slides désigne l'image à remplacer par une balise de photo dans son **texte
alternatif** (`{{contacts.chef_projet.photo}}`, guide des marqueurs §3.7). Après le remplacement
des balises, la génération relit la copie, retrouve ces images (`marqueurs.balises_des_images`)
et remplace chacune par la photo du membre (`replaceImage`, recadrée au centre) : l'image garde
sa place, sa taille et son texte alternatif.

**Google lit l'image par une URL.** L'API Slides n'accepte pas d'octets : elle télécharge l'image
à l'adresse donnée, sans en-tête d'authentification. La photo d'un membre n'étant servie par ETIC
Members qu'à ETIC Docs (scope `directory.photo`), ETIC Docs la sert à Google sous un **lien
signé** de courte durée (`api/v1/photos.py`) : le jeton chiffre l'identifiant du membre et son
échéance (AES-GCM, clé dérivée d'`ENCRYPTION_KEY`), sans rien en base. La photo est relue dans
l'annuaire à chaque appel, réencodée en JPEG (Slides refuse le WebP qu'ETIC Members accepte ; les
métadonnées tombent) et jamais conservée (NFR-05). Le lien reste inscrit dans l'image du document
(`sourceUrl`), où il ne sert plus une fois échu.

Une photo que Google n'a pas pu lire (`400` du `batchUpdate`) n'interrompt pas la génération :
l'image du template reste, et un avertissement nomme la photo à reprendre (comme GEN-12).
"""

from __future__ import annotations

import io
import logging
import time
import uuid
from typing import Final

from PIL import Image, ImageOps, UnidentifiedImageError
from starlette.concurrency import run_in_threadpool

from app.core.chiffrement import Chiffreur
from app.core.config import get_settings
from app.integrations.annuaire import AnnuaireClient
from app.integrations.base import IntegrationError
from app.integrations.docs_slides import DocsSlidesClient
from app.integrations.docs_slides_structure import StructurePresentation
from app.integrations.drive import MIME_PRESENTATION, FichierDrive
from app.services.generation.preparation import Preparation
from app.services.rendus.executeur_slides import Avertissement
from app.services.rendus.marqueurs import balises_des_images

logger = logging.getLogger(__name__)

#: Chemin du lien signé, jeton exclu (`api/v1/photos.py`).
CHEMIN_PHOTOS: Final[str] = "/api/v1/photos"

#: Durée de vie d'un lien : Google lit l'image pendant le `batchUpdate`, en quelques secondes.
#: La marge couvre ses rejeux, pas davantage.
DUREE_LIEN_SECONDES: Final[int] = 10 * 60

#: Côté le plus long de la photo servie, en pixels : bien au-delà de sa taille sur une
#: diapositive, et un fichier léger pour Google.
COTE_MAX_PIXELS: Final[int] = 1200

#: Au-delà (environ 7 000 × 5 000), la photo n'est pas décodée : une image très compressée
#: occuperait des centaines de mégaoctets en mémoire, sur une route publique.
PIXELS_MAX: Final[int] = 36_000_000

#: Contexte HKDF et préfixe du jeton : le contrat du format (`core/chiffrement.Chiffreur`).
_CHIFFREUR: Final[Chiffreur] = Chiffreur(contexte=b"eticdocs.photo-membre.v1", prefixe="p1.")
_LIE_A: Final[str] = "photo-membre"

#: `code` de l'avertissement d'une photo que Google n'a pas pu poser.
AVERTISSEMENT_PHOTO_NON_POSEE: Final[str] = "photo_non_posee"


# --------------------------------------------------------------------------------------
# Lien signé
# --------------------------------------------------------------------------------------


def jeton_photo(membre_id: str, *, maintenant: float | None = None) -> str:
    """Jeton du lien d'une photo : l'identifiant du membre et l'échéance, chiffrés."""
    echeance = int(time.time() if maintenant is None else maintenant) + DUREE_LIEN_SECONDES
    return _CHIFFREUR.chiffrer(f"{membre_id}|{echeance}", lie_a=_LIE_A)


def membre_du_jeton(jeton: str, *, maintenant: float | None = None) -> str | None:
    """L'identifiant du membre d'un jeton valide, `None` s'il est illisible ou échu."""
    clair = _CHIFFREUR.dechiffrer(jeton, lie_a=_LIE_A)
    if clair is None:
        return None
    membre_id, _, echeance = clair.partition("|")
    if not echeance.isdigit():
        return None
    if int(echeance) < (time.time() if maintenant is None else maintenant):
        return None
    try:
        return str(uuid.UUID(membre_id))
    except ValueError:
        return None


def url_photo(membre_id: str) -> str:
    """Le lien signé que Google lit pour poser la photo du membre."""
    return f"{get_settings().ADMIN_BASE_URL}{CHEMIN_PHOTOS}/{jeton_photo(membre_id)}"


# --------------------------------------------------------------------------------------
# Photo servie à Google
# --------------------------------------------------------------------------------------


def en_jpeg(contenu: bytes) -> bytes | None:
    """La photo réencodée en JPEG — orientée, bornée à `COTE_MAX_PIXELS`, sans métadonnées —,
    ou `None` si ce n'est pas une image lisible."""
    try:
        with Image.open(io.BytesIO(contenu)) as ouverte:
            # `open` ne lit que l'en-tête : refusée avant d'être décodée en mémoire.
            largeur, hauteur = ouverte.size
            if largeur * hauteur > PIXELS_MAX:
                return None
            image = ImageOps.exif_transpose(ouverte)
            image.thumbnail((COTE_MAX_PIXELS, COTE_MAX_PIXELS))
            if image.mode in ("RGBA", "LA", "P"):
                image = image.convert("RGBA")
                fond = Image.new("RGB", image.size, "white")
                fond.paste(image, mask=image.getchannel("A"))
                image = fond
            elif image.mode != "RGB":
                image = image.convert("RGB")
            sortie = io.BytesIO()
            image.save(sortie, "JPEG", quality=88)
            return sortie.getvalue()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        return None


async def photo_jpeg(membre_id: str, *, annuaire: AnnuaireClient | None = None) -> bytes | None:
    """La photo du membre lue dans l'annuaire, en JPEG ; `None` s'il n'en a pas ou si elle
    n'est pas lisible. Ni identifiant ni contenu au journal (NFR-05)."""
    lue = await (annuaire or AnnuaireClient()).photo(membre_id)
    if lue is None:
        return None
    jpeg = await run_in_threadpool(en_jpeg, lue[0])
    if jpeg is None:
        logger.warning("photo de membre illisible", extra={"type_mime": lue[1]})
    return jpeg


# --------------------------------------------------------------------------------------
# Pose dans la copie
# --------------------------------------------------------------------------------------


async def poser_photos(
    preparation: Preparation, copie: FichierDrive, *, docs_slides: DocsSlidesClient
) -> tuple[Avertissement, ...]:
    """Remplace, dans la copie, chaque image qui porte une balise de photo résolue par la photo
    du membre. Rien à faire sans photo résolue, ni hors d'un Google Slides.

    Toutes les images en un lot ; refusé (`400`, le lot est atomique), un lot par photo, pour
    qu'une photo que Google ne lit pas n'empêche pas les autres : elle devient un
    avertissement, l'image du template reste. Toute autre panne est levée — la génération la
    compense (NFR-06).
    """
    mime_type = str(copie.mime_type or preparation.template.mime_type)
    if not preparation.photos or mime_type != MIME_PRESENTATION:
        return ()
    structure = await docs_slides.lire_structure(file_id=copie.id, mime_type=mime_type)
    if not isinstance(structure, StructurePresentation):
        return ()
    images = await run_in_threadpool(balises_des_images, structure)
    lots = {
        cle: [
            {
                "replaceImage": {
                    "imageObjectId": image_id,
                    "url": url_photo(photo.membre_id),
                    "imageReplaceMethod": "CENTER_CROP",
                }
            }
            for image_id in images.get(cle, ())
        ]
        for cle, photo in preparation.photos.items()
    }
    lots = {cle: lot for cle, lot in lots.items() if lot}

    async def appliquer(requetes: list[dict[str, object]]) -> bool:
        """Vrai si Google a posé le lot ; faux sur un `400` (image illisible)."""
        try:
            await docs_slides.appliquer(file_id=copie.id, mime_type=mime_type, requetes=requetes)
        except IntegrationError as erreur:
            if erreur.status != 400:
                raise
            # Le motif de Google dit si c'est bien l'image qu'il n'a pas lue.
            logger.warning(
                "photo non posée : Google a refusé le lot",
                extra=erreur.contexte_journal,
            )
            return False
        return True

    # Un seul lot d'abord ; refusé (atomique), un lot par photo isole celle qui ne se lit pas.
    if not lots or await appliquer([r for lot in lots.values() for r in lot]):
        return ()
    if len(lots) == 1:
        refusees = list(lots)
    else:
        refusees = [cle for cle, lot in lots.items() if not await appliquer(lot)]
    return tuple(
        Avertissement(
            code=AVERTISSEMENT_PHOTO_NON_POSEE,
            message=(
                f"La photo du {preparation.photos[cle].titulaire} n'a pas pu être posée : "
                "l'image du template est restée, remplacez-la à la main."
            ),
        )
        for cle in refusees
    )
