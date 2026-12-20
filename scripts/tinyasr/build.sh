#!/usr/bin/env bash
# tinyasr (https://github.com/dkaraush/tinyasr, GPL-3.0-or-later) ni ctypes uchun umumiy
# kutubxona qilib yig'adi va modelni $OUT ga qo'yadi. Dockerfile'ning `asr` bosqichi chaqiradi.
#
# Kirish: OUT (chiqish papkasi), REF (aniq commit), MODEL (models/<nom>.tzf.gz, standart: uz).
# Chiqish: libtinyasr_ffi.so (API: include/tinyasr.h), <MODEL>.tzf, silero_vad.onnx, LICENSE, NOTICE.
# Shartnoma: xato bo'lsa ham 0 bilan chiqadi va $OUT bo'sh qoladi — deploy buzilmaydi.
set -uo pipefail
: "${OUT:?}" "${REF:?}"
MODEL="${MODEL:-uz}"
mkdir -p "$OUT"

(
  set -e
  cd "$(mktemp -d)"
  git init -q
  git remote add origin https://github.com/dkaraush/tinyasr.git
  # Repo'da 25 ta model (~850 MB) bor — faqat manba va kerakli ikki model yuklansin.
  git sparse-checkout set --no-cone '/*' '!/models/*' '!/web/*' \
    "/models/$MODEL.tzf.gz" /models/silero_vad.onnx.gz
  git fetch -q --depth 1 --filter=blob:none origin "$REF"
  git checkout -q FETCH_HEAD

  # Upstream faqat statik .a beradi; cdylib qilib yig'ilsa C o'rami (shim) kerak bo'lmaydi.
  cargo rustc --release --features c-api --crate-type cdylib
  cp target/release/libtinyasr.so "$OUT/libtinyasr_ffi.so"
  gunzip -c "models/$MODEL.tzf.gz" > "$OUT/$MODEL.tzf"
  gunzip -c models/silero_vad.onnx.gz > "$OUT/silero_vad.onnx"
  cp LICENSE "$OUT/LICENSE"
  echo "tinyasr $REF + '$MODEL' modeli — GPL-3.0-or-later, https://github.com/dkaraush/tinyasr" > "$OUT/NOTICE"

  # O'z-o'zini tekshirish: kutubxona modelni yuklay olmasa, yarim ishlaydigan papka qolmasin.
  python3 - "$OUT" "$MODEL" <<'PY'
import ctypes, sys
out, model = sys.argv[1:]
lib = ctypes.CDLL(f"{out}/libtinyasr_ffi.so")
lib.tinyasr_load.restype = ctypes.c_void_p
lib.tinyasr_load.argtypes = [ctypes.c_char_p, ctypes.c_size_t] * 3
asr = open(f"{out}/{model}.tzf", "rb").read()
vad = open(f"{out}/silero_vad.onnx", "rb").read()
err = ctypes.create_string_buffer(256)
assert lib.tinyasr_load(asr, len(asr), vad, len(vad), err, len(err)), err.value.decode()
PY
)
if [ $? -ne 0 ]; then
  echo "tinyasr: yig'ilmadi — $OUT bo'sh qoldirildi" >&2
  find "$OUT" -mindepth 1 -delete
fi
exit 0
