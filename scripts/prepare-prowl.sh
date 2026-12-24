#!/usr/bin/env bash
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

read_dotenv() {
  local key="$1"
  local line
  local value

  [[ -f "$repo_root/.env" ]] || return 1
  while IFS= read -r line; do
    if [[ "$line" == "$key="* ]]; then
      value="${line#*=}"
      value="${value%$'\r'}"
      value="${value#\"}"
      value="${value%\"}"
      printf '%s' "$value"
      return 0
    fi
  done < "$repo_root/.env"
  return 1
}

if [[ ! -v PROWL_IMAGE ]] && dotenv_value="$(read_dotenv PROWL_IMAGE)"; then
  PROWL_IMAGE="$dotenv_value"
fi
if [[ ! -v PROWL_BUILD_CONTEXT ]] && dotenv_value="$(read_dotenv PROWL_BUILD_CONTEXT)"; then
  PROWL_BUILD_CONTEXT="$dotenv_value"
fi
if [[ ! -v PROWL_GHCR_TOKEN ]]; then
  if dotenv_value="$(read_dotenv PROWL_GHCR_TOKEN)"; then
    PROWL_GHCR_TOKEN="$dotenv_value"
  elif dotenv_value="$(read_dotenv GITHUB_PAT)"; then
    PROWL_GHCR_TOKEN="$dotenv_value"
  fi
fi

# The pinned Prowl ref lives in one file so a version bump is a one-line change.
# PROWL_REF overrides the ref for a one-off run, and PROWL_BUILD_CONTEXT
# overrides the whole source location, which also covers a local checkout.
pinned_ref="$(head -n1 "$repo_root/.prowl-version" 2>/dev/null || true)"
if [[ -z "$pinned_ref" ]]; then
  echo "Missing Prowl ref in .prowl-version." >&2
  exit 1
fi
prowl_ref="${PROWL_REF:-$pinned_ref}"
image_tag="$prowl_ref"
if [[ "$prowl_ref" == v[0-9]* ]]; then
  image_tag="${prowl_ref#v}"
fi

source_image="${PROWL_IMAGE:-ghcr.io/imxeren/prowl:$image_tag}"
build_context="${PROWL_BUILD_CONTEXT:-https://github.com/IMXEren/prowl.git#$prowl_ref}"
target_image="prowl:local"

if [[ -n "${PROWL_GHCR_TOKEN:-}" ]]; then
  if ! printf '%s' "$PROWL_GHCR_TOKEN" | docker login ghcr.io \
    --username "${PROWL_GHCR_USERNAME:-IMXEren}" --password-stdin; then
    echo "Prowl registry login failed; continuing with the public source fallback." >&2
  fi
fi

if docker pull "$source_image"; then
  docker tag "$source_image" "$target_image"
  exit 0
fi

echo "Unable to pull $source_image; building $target_image from $build_context." >&2
cd "$repo_root"

docker build --progress plain --tag "$target_image" "$build_context"
