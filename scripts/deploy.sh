#!/usr/bin/env bash
# Déploie une version de l'API sur le serveur de production, avec retour arrière
# automatique (docs/ci-cd.md). Lancé par .github/workflows/deploy.yml, ou à la main :
#
#   APP_IMAGE=ghcr.io/aym3ric/tp-industrialisation-ia APP_TAG=sha-0123456789ab \
#     bash scripts/deploy.sh
#
# Étapes : pull des images → redémarrage de l'API sur la nouvelle image → attente du
# healthcheck (/health/ready) → succès : mémorise la version ; échec : relance la
# version précédente et sort en erreur (la CI passe au rouge).
set -euo pipefail

: "${APP_IMAGE:?APP_IMAGE requis (ex. ghcr.io/owner/repo)}"
: "${APP_TAG:?APP_TAG requis (ex. sha-0123456789ab)}"
TRAIN_IMAGE="${TRAIN_IMAGE:-$APP_IMAGE-train}"
STATE_FILE=".deployed_tag"
HEALTH_TIMEOUT="${HEALTH_TIMEOUT:-150}"

compose() {
  APP_IMAGE="$APP_IMAGE" TRAIN_IMAGE="$TRAIN_IMAGE" APP_TAG="$1" \
    docker compose --env-file .env.prod -f docker-compose.prod.yml "${@:2}"
}

wait_healthy() {
  local tag="$1" container status elapsed=0
  container="$(compose "$tag" ps -q api)"
  while (( elapsed < HEALTH_TIMEOUT )); do
    status="$(docker inspect -f '{{.State.Health.Status}}' "$container" 2>/dev/null || echo absent)"
    [[ "$status" == healthy ]] && return 0
    sleep 5; (( elapsed += 5 ))
  done
  echo "API non saine après ${HEALTH_TIMEOUT}s (état : $status)" >&2
  return 1
}

previous="$(cat "$STATE_FILE" 2>/dev/null || true)"
echo "Déploiement de $APP_IMAGE:$APP_TAG (version précédente : ${previous:-aucune})"

# DEPLOY_SKIP_PULL=1 : images déjà présentes localement (répétition du déploiement et
# du rollback sur un poste, sans registre).
if [[ "${DEPLOY_SKIP_PULL:-0}" != 1 ]]; then
  compose "$APP_TAG" pull api train
fi

# Premier déploiement : toute la pile (MongoDB, entraînement initial, API).
# Ensuite : seule l'API redémarre, le modèle du volume `models` est conservé
# (le réentraînement relève d'Airflow, pas du déploiement).
if [[ -z "$previous" ]]; then
  compose "$APP_TAG" up -d --no-build
else
  compose "$APP_TAG" up -d --no-build --no-deps api
fi

if wait_healthy "$APP_TAG"; then
  echo "$APP_TAG" > "$STATE_FILE"
  # Conteneur du job `train` recréé sur la nouvelle image, sans le lancer : le
  # prochain réentraînement Airflow (qui démarre ce conteneur) utilisera cette version.
  compose "$APP_TAG" up --no-start --no-build --no-deps train
  echo "Déploiement réussi : $APP_TAG"
  exit 0
fi

if [[ -n "$previous" ]]; then
  echo "Retour à la version précédente : $previous" >&2
  compose "$previous" up -d --no-build --no-deps api
  wait_healthy "$previous" || echo "ATTENTION : la version précédente n'est pas saine non plus" >&2
fi
exit 1
