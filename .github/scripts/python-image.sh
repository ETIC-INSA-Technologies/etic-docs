#!/usr/bin/env bash
# Vérifie que chaque `FROM python:` de `backend/Dockerfile` part de `python:<v>-slim`, où <v> est
# `backend/.python-version` — le Python sur lequel la CI et le poste testent. Une PR Dependabot
# qui monte l'image seule ferait sinon partir en production un Python jamais testé. Lu par le
# job 6 de la CI, `scripts/tester-images.sh` et `scripts/verifier.sh` (cible `images`).
# À lancer depuis la racine du dépôt.
set -euo pipefail
attendu="$(cat backend/.python-version)-slim"
images=$(sed -n 's|^FROM python:\([^ ]*\).*|\1|p' backend/Dockerfile)
[[ -n "$images" ]] || { echo "::error::backend/Dockerfile : aucun FROM python:" >&2; exit 1; }
while read -r image; do
  [[ "$image" == "$attendu" ]] || {
    echo "::error::backend/Dockerfile part de python:$image, backend/.python-version" \
      "demande python:$attendu : aligner les deux" >&2
    exit 1
  }
done <<< "$images"
echo "python $attendu"
