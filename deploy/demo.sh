#!/bin/sh
# Hosted demo on one fresh Ubuntu 24.04 server, with simulated data only. Run as root from the project folder.
#
#   sh deploy/demo.sh up demo.example.com            start or update; needs a DNS name pointing at this server
#   sh deploy/demo.sh add-user EMAIL "FULL NAME" ROLE   give one visitor their own sign-in
#   sh deploy/demo.sh reset --yes                    erase everything, visitors included, and seed fresh data
#   sh deploy/demo.sh password                       show the demo password again
#
# The demo password opens every built-in account, admin included. Keep it to yourself and use add-user for others.
set -eu
cd "$(dirname "$0")/.."

setting() { sed -n "s/^$1=//p" .env; }

seed() {
  docker compose run --rm -T admin python scripts/seed_demo.py
}

up() {
  if ! docker compose version >/dev/null 2>&1; then
    apt-get update -q && apt-get install -yq docker.io docker-compose-v2 openssl curl
  fi
  if [ ! -f .env ]; then
    site=${1:?"give the DNS name, for example: sh deploy/demo.sh up demo.example.com"}
    case $site in *[!A-Za-z0-9.-]*) echo "Give only the name, without https:// or a path" >&2; exit 1 ;; esac
    umask 077
    {
      echo "FS_SITE_ADDRESS=$site"
      for name in POSTGRES_PASSWORD FS_OWNER_PASSWORD FS_APP_PASSWORD FS_REDIS_PASSWORD FS_JWT_SECRET FS_ENCRYPTION_KEY; do
        echo "$name=$(openssl rand -hex 32)"
      done
      echo "FS_SEED_DEMO_PASSWORD=Demo-$(openssl rand -hex 10)"
      echo "FS_ALLOW_REGISTRATION=false"
    } > .env.new
    mv .env.new .env
  elif [ -n "${1:-}" ] && [ "$1" != "$(setting FS_SITE_ADDRESS)" ]; then
    echo "This server is already set up as $(setting FS_SITE_ADDRESS). To change it, edit FS_SITE_ADDRESS in .env" >&2
    exit 1
  fi
  if [ -z "$(setting FS_SEED_DEMO_PASSWORD)" ]; then
    echo "The .env here was not made by this script, so this may be a real installation. Nothing was changed" >&2
    exit 1
  fi
  docker compose up --build -d --wait --wait-timeout 600
  seed
  echo "Ready: https://$(setting FS_SITE_ADDRESS)"
  echo "To see the password for admin@meridian.example: sh deploy/demo.sh password"
}

case ${1:-} in
  up) shift; up "$@" ;;
  add-user)
    [ $# -eq 4 ] || { echo 'usage: demo.sh add-user EMAIL "FULL NAME" ROLE' >&2; exit 1; }
    docker compose run --rm admin python scripts/manage.py add-user --slug meridian \
      --admin-email admin@meridian.example --email "$2" --full-name "$3" --role "$4" ;;
  reset)
    [ "${2:-}" = --yes ] || { echo "This erases all data on this demo. Run: demo.sh reset --yes" >&2; exit 1; }
    [ -n "$(setting FS_SEED_DEMO_PASSWORD)" ] || { echo "This is not a demo installation" >&2; exit 1; }
    # The certificate volume stays: certificate authorities limit how often one is issued.
    docker compose --profile tools down
    docker volume rm fraudshield_db fraudshield_redis fraudshield_data
    up ;;
  password) setting FS_SEED_DEMO_PASSWORD ;;
  *) sed -n '2,9s/^# \{0,1\}//p' "$0"; exit 1 ;;
esac
