"""Photo d'un membre servie à Google pendant une génération (GEN-19, `generation/photos.py`).

**Route publique** : l'API Slides télécharge l'image d'un `replaceImage` à l'adresse donnée,
sans session ni en-tête. Son seul secret est le **jeton** de l'adresse : l'identifiant du membre
et une échéance de quelques minutes, chiffrés et authentifiés (AES-GCM, clé dérivée
d'`ENCRYPTION_KEY`). Un jeton illisible, altéré ou échu, un membre sans photo : `404`, sans dire
lequel. La photo est relue dans ETIC Members à chaque appel, réencodée en JPEG, servie
`no-store` et jamais conservée (NFR-05). Débit limité par
`core/limitation_debit.py::REGLES_DEBIT`.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Path
from fastapi.responses import Response

from app.core.errors import not_found
from app.services.generation import photos

router = APIRouter(prefix="/photos", tags=["generation"])

#: Jeton d'une photo (`photos.jeton_photo`) : préfixe, puis base64 URL avec son remplissage.
JetonPhoto = Annotated[str, Path(min_length=16, max_length=256, pattern=r"^[A-Za-z0-9_.=-]+$")]


@router.get(
    "/{jeton}",
    summary="Photo d'un membre lue par Google pendant une génération (GEN-19)",
    response_class=Response,
    responses={200: {"content": {"image/jpeg": {}}}},
)
async def photo(jeton: JetonPhoto) -> Response:
    """La photo du membre du jeton, en JPEG ; `404` si le jeton ne vaut rien ou s'il n'a pas de
    photo."""
    membre_id = photos.membre_du_jeton(jeton)
    jpeg = None if membre_id is None else await photos.photo_jpeg(membre_id)
    if jpeg is None:
        raise not_found("Photo introuvable.")
    return Response(content=jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})
