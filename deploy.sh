#!/bin/bash
set -e

# ── Edit this once ────────────────────────────────────────────────────────────
DOCKER_USERNAME="feenstra32"
IMAGE_NAME="flockt-agent"
# ─────────────────────────────────────────────────────────────────────────────

IMAGE="$DOCKER_USERNAME/$IMAGE_NAME"
TAG=$(git rev-parse --short HEAD)

echo "Building $IMAGE:$TAG for linux/amd64..."
docker build --platform linux/amd64 -t "$IMAGE:$TAG" -t "$IMAGE:latest" .

echo "Pushing to Docker Hub..."
docker push "$IMAGE:$TAG"
docker push "$IMAGE:latest"

# Update docker-compose.nas.yml with the new tag so the NAS sees a new image
sed -i '' "s|image: $IMAGE:.*|image: $IMAGE:$TAG|" docker-compose.nas.yml

echo ""
echo "Done! Image pushed as: $IMAGE:$TAG"
echo ""
echo "docker-compose.nas.yml has been updated with the new tag."
echo "Copy docker-compose.nas.yml to the NAS, then SSH in and run:"
echo "  cd /volume2/docker/flockt-agent"
echo "  sudo docker compose -f docker-compose.nas.yml pull && sudo docker compose -f docker-compose.nas.yml up -d"
