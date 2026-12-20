#!/usr/bin/env bash
# PostgreSQL mijoz asboblarini (pg_dump, pg_restore, psql) o'z kutubxonalari
# bilan bitta papkaga yig'adi: $DEST/bin va $DEST/lib. Ilova ularni
# LD_LIBRARY_PATH=$DEST/lib bilan ishga tushiradi, shuning uchun runtime
# image'da qaysi kutubxona bor-yo'qligi ahamiyatsiz.
#
# HOZIRCHA AVTOMATIK CHAQIRILMAYDI (2026-09-08): pg_dump/postgresql-client
# o'rnatish shart emas, tarmoq sekin. Skript keyinroq yoqish uchun saqlangan:
#   - build paytida: railpack.json qo'shiladi (namuna docs/DEPLOY.md da);
#   - runtime'da fonda: PG_TOOLS_AUTO_INSTALL=1 (apps/database_backup/pg_tools.py);
#   - qo'lda: bash scripts/pg_tools.sh /app/pgtools
# Hech qachon build'ni ham, ilovani ham yiqitmaydi: har doim 0 bilan
# chiqadi, natija $DEST/bin/pg_dump bor-yo'qligi bilan tekshiriladi.
# Umumiy vaqt PG_TOOLS_MAX_SECONDS (standart 600 s) bilan chegaralangan —
# sekin mirror deploy'ni cheksiz ushlab turolmaydi.
#
# Foydalanish: pg_tools.sh [DEST]     (standart: $PG_TOOLS_DIR yoki /app/pgtools)
#              PG_CLIENT_VERSION=18   (serverdagi PostgreSQL major versiyasi)
set -u
DEST="${1:-${PG_TOOLS_DIR:-/app/pgtools}}"
VER="${PG_CLIENT_VERSION:-18}"
LOG="[pg_tools]"
DEADLINE=$((SECONDS + ${PG_TOOLS_MAX_SECONDS:-600}))

if [ -x "$DEST/bin/pg_dump" ]; then
  echo "$LOG already present: $DEST/bin/pg_dump"
  exit 0
fi
if [ "$(id -u)" != "0" ]; then
  echo "$LOG not root — skipping (install postgresql-client-$VER by hand)"
  exit 0
fi
if ! command -v apt-get >/dev/null 2>&1; then
  echo "$LOG apt-get not found — skipping"
  exit 0
fi
fail() { echo "$LOG FAILED: $*"; exit 0; }

export DEBIAN_FRONTEND=noninteractive
APT="apt-get -qq -o Acquire::http::Timeout=30 -o Acquire::https::Timeout=30 -o Acquire::Retries=3 -o Dpkg::Use-Pty=0"
# Har buyruq 3 martagacha, har urinish 180 s, umumiy muddat DEADLINE
retry() {
  local n
  for n in 1 2 3; do
    if [ "$SECONDS" -ge "$DEADLINE" ]; then
      echo "$LOG time budget exhausted before: $*"
      return 1
    fi
    if command -v timeout >/dev/null 2>&1; then
      timeout 180 "$@" && return 0
    else
      "$@" && return 0
    fi
    echo "$LOG attempt $n failed: $*"
    sleep 5
  done
  return 1
}

. /etc/os-release
CODENAME="${VERSION_CODENAME:-}"
[ -n "$CODENAME" ] || fail "cannot detect distro codename"

echo "$LOG fetching postgresql-client-$VER for $CODENAME into $DEST"
retry $APT update || fail "apt update"
retry $APT install -y --no-install-recommends ca-certificates curl gnupg || fail "apt install curl/gnupg"
retry sh -c 'curl --retry 3 --max-time 60 -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc | gpg --batch --yes --dearmor -o /usr/share/keyrings/postgresql.gpg' || fail "pgdg key"
echo "deb [signed-by=/usr/share/keyrings/postgresql.gpg] https://apt.postgresql.org/pub/repos/apt ${CODENAME}-pgdg main" \
  > /etc/apt/sources.list.d/pgdg.list
retry $APT update || fail "apt update (pgdg)"
retry $APT install -y --no-install-recommends "postgresql-client-$VER" || fail "apt install postgresql-client-$VER"

BIN="/usr/lib/postgresql/$VER/bin"
mkdir -p "$DEST/bin" "$DEST/lib"
for t in pg_dump pg_restore psql; do
  cp -f "$BIN/$t" "$DEST/bin/$t"
done
# Asboblar tayangan barcha kutubxonalar — glibc'ning o'zidan tashqari
# (u har doim tizimniki bo'lishi shart, aks holda loader bilan mos kelmaydi).
for t in pg_dump pg_restore psql; do ldd "$DEST/bin/$t"; done \
  | awk '/=> \//{print $3}' | sort -u \
  | grep -Ev '/(libc|libm|libpthread|libdl|librt|libresolv|libutil|libnss_[a-z]+|libanl|ld-linux)[.-]' \
  | while read -r lib; do cp -Lf "$lib" "$DEST/lib/"; done
echo "$LOG bundled libs: $(ls "$DEST/lib" | tr '\n' ' ')"
LD_LIBRARY_PATH="$DEST/lib" "$DEST/bin/pg_dump" --version || { rm -rf "$DEST/bin"; fail "bundled pg_dump does not run"; }
echo "$LOG done: $DEST"
