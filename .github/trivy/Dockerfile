# Version de Trivy, le scanner des images (job 6 de la CI, `scripts/tester-images.sh`) : jamais
# construit, seulement lu par `.github/scripts/scanner-images.sh`. Une ligne FROM pour que
# Dependabot (écosystème `docker`) en propose les montées, étiquette ET digest.
#
# Digest obligatoire : en mars 2026, des étiquettes de l'image Trivy sur Docker Hub ont été
# remplacées par un voleur d'identifiants (GHSA de aquasecurity/trivy, « supply chain
# temporarily compromised ») ; une image référencée par digest n'était pas touchée.
FROM aquasec/trivy:0.76.1@sha256:790fd66d1697395d8693d1acaa1ea702406a20f109b6fc7bac8db623eca6c06c
