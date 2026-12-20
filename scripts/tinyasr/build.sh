#!/usr/bin/env bash
# tinyasr — mahalliy (serverdagi) ovoz tanishni tayyorlaydi: kutubxona + model fayllari.
#
# Natija: $OUT/libtinyasr_ffi.so|dylib, $OUT/<model>.tzf, $OUT/silero_vad.onnx, $OUT/LICENSE, $OUT/NOTICE
# Ilova shu fayllarni ko'rsa — ovozli savol bulutsiz ishlaydi (`apps/ai_chat/tinyasr.py`).
#
# MUHIM: deploy bu skript tufayli BUZILMAYDI — biror qadam yiqilsa (tarmoq, cargo, model) skript baribir 0 bilan
# chiqadi, fayllar yozilmaydi va ilova avvalgidek bulutli provayderga murojaat qiladi. Shu qoidani yumshatma.
#
# Foydalanish (Dockerfile shu bilan chaqiradi):
#   OUT=/opt/tinyasr REF=<commit> MODEL=uz bash scripts/tinyasr/build.sh
set -u

OUT="${OUT:-/opt/tinyasr}"
REF="${REF:-main}"                      # aniq commit/tag — takrorlanuvchi build uchun
MODEL="${MODEL:-uz}"                    # model nomi: models/<MODEL>.tzf.gz
SRC="${SRC:-/tmp/tinyasr-src}"
REPO="${REPO:-https://github.com/dkaraush/tinyasr.git}"
RAW="${RAW:-https://raw.githubusercontent.com/dkaraush/tinyasr/main}"
MARKER="${MARKER:-/tmp/tinyasr-build.log}"   # batafsil jurnal (obrazga kirmaydi)

log() { echo "tinyasr: $*" >&2; }
mkdir -p "$OUT"
: > "$MARKER"

# 1) Rust
if ! command -v cargo >/dev/null 2>&1; then
    log "cargo topilmadi — mahalliy ovoz o'tkazib yuborildi (bulutli provayder ishlaydi)"
    echo "SKIPPED: cargo yo'q" >> "$MARKER"
    exit 0
fi

# 2) Manba (faqat kerakli qismlar: modellar git'dan tortilmaydi — ular alohida yuklanadi)
if [ ! -d "$SRC/src" ]; then
    log "manba yuklanmoqda: $REF"
    rm -rf "$SRC"
    if ! git clone --depth 1 --filter=blob:none --sparse "$REPO" "$SRC" >> "$MARKER" 2>&1; then
        log "git clone yiqildi — o'tkazildi"
        exit 0
    fi
    # REF — commit SHA yoki branch/tag. GitHub SHA bo'yicha ham beradi; bermasa — main (logda ko'rinadi).
    ( cd "$SRC" && { git fetch --depth 1 origin "$REF" >> "$MARKER" 2>&1 || git fetch --depth 1 origin main >> "$MARKER" 2>&1; } \
        && git checkout -q FETCH_HEAD ) || { log "commit topilmadi ($REF) — o'tkazildi"; exit 0; }
    # Cone rejimida `sparse-checkout set` faqat PAPKALARNI oladi — ildizdagi fayllar (Cargo.toml, LICENSE)
    # o'zi keladi. Fayl nomini qo'shsangiz buyruq xato beradi va `src/` umuman tushmaydi (2026-12-11 da
    # aynan shu sabab build yiqilgan) — bu qatorni o'zgartirma.
    ( cd "$SRC" && git sparse-checkout set src include >> "$MARKER" 2>&1 )
fi
if [ ! -f "$SRC/Cargo.toml" ] || [ ! -d "$SRC/src" ]; then
    log "manba to'liq emas (Cargo.toml / src yo'q) — o'tkazildi"
    exit 0
fi

# 3) Statik kutubxona
log "cargo build (bu bir necha daqiqa)"
# `-C relocation-model=pic` — statik`.a` umumiy kutubxonaga bog'lanadi; ba'zi muhitlarda relokatsiya
# xatosi bermasin (Rust standart kutubxonasi allaqachon PIC).
if ! ( cd "$SRC" && RUSTFLAGS="${RUSTFLAGS:-} -C relocation-model=pic" \
        cargo build --release --features c-api >> "$MARKER" 2>&1 ); then
    log "cargo build yiqildi — o'tkazildi (batafsil: $MARKER)"
    tail -n 5 "$MARKER" >&2 || true                  # CI logida sabab ko'rinsin
    exit 0
fi
if [ ! -f "$SRC/target/release/libtinyasr.a" ]; then
    log "libtinyasr.a yo'q — o'tkazildi"
    exit 0
fi

# 4) Umumiy kutubxona (Python ctypes shu faylni yuklaydi)
case "$(uname -s)" in
    Darwin) SHARED="-dynamiclib"; EXT="dylib" ;;
    *)      SHARED="-shared";     EXT="so" ;;
esac
log "shim yig'ilmoqda (libtinyasr_ffi.$EXT)"
if ! cc -O2 "$SHARED" -fPIC -I "$SRC/include" "$(dirname "$0")/shim.c" \
        "$SRC/target/release/libtinyasr.a" -o "$OUT/libtinyasr_ffi.$EXT" -lpthread -lm >> "$MARKER" 2>&1; then
    log "shim yig'ilmadi — o'tkazildi"
    tail -n 5 "$MARKER" >&2 || true
    rm -f "$OUT/libtinyasr_ffi.$EXT"
    exit 0
fi

# 5) Modellar (gzip — repo'da shunday saqlanadi)
fetch() {  # $1 — manzil qismi, $2 — natija fayli
    local url="$RAW/$1" tmp="$2.gz"
    log "yuklanmoqda: $1"
    if ! curl -fsSL --retry 3 --retry-delay 2 -o "$tmp" "$url" >> "$MARKER" 2>&1; then
        log "yuklab bo'lmadi: $1"
        return 1
    fi
    if ! gzip -dc "$tmp" > "$2" 2>> "$MARKER"; then
        log "ochib bo'lmadi: $1"
        return 1
    fi
    rm -f "$tmp"
    return 0
}
fetch "models/${MODEL}.tzf.gz" "$OUT/${MODEL}.tzf" || { rm -f "$OUT/libtinyasr_ffi.$EXT"; exit 0; }
fetch "models/silero_vad.onnx.gz" "$OUT/silero_vad.onnx" || { rm -f "$OUT/libtinyasr_ffi.$EXT"; exit 0; }

# 6) Litsenziya (GPLv3 — model va kutubxona bilan birga tarqatiladi) va qisqa izoh
cp -f "$SRC/LICENSE" "$OUT/LICENSE" 2>/dev/null || true
cat > "$OUT/NOTICE" <<'TEXT'
Bu papkada tinyasr (https://github.com/dkaraush/tinyasr) kutubxonasi va modeli bor.
tinyasr, shu jumladan model fayllari, GNU General Public License v3.0 yoki undan keyingi
versiya ostida tarqatiladi (LICENSE fayli). Manba kodi: https://github.com/dkaraush/tinyasr
Model fayllari O'zbek (lotin/kirill) tili uchun; ovoz faqat server ichida qayta ishlanadi.
TEXT

log "tayyor: $OUT (model: $MODEL, kutubxona: libtinyasr_ffi.$EXT)"
echo "OK: model=$MODEL" >> "$MARKER"
exit 0
