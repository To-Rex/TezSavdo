# MXSell backend — GitHub Actions'da yig'iladi, serverga tayyor image sifatida
# yuboriladi (.github/workflows/deploy.yml). Serverda hech qanday build,
# apt, Docker Hub yoki ghcr.io so'rovi bo'lmaydi.
#
# Runtime: Python 3.10 (.python-version bilan bir xil), uv, PostgreSQL 18
# mijoz asboblari (pg_dump/pg_restore — admin paneldagi zaxira nusxa uchun;
# build GitHub'da bo'lgani uchun pgdg'dan bemalol o'rnatiladi).
# --- Mahalliy ovoz tanish (tinyasr) ---------------------------------------------------------
# MX Agent'ning ovozli savoli serverning O'ZIDA tanilsin: `scripts/tinyasr/build.sh` Rust kutubxonasini
# umumiy kutubxona (ctypes uchun) qilib yig'adi; model (o'zbek, ~37 MB) shu yerda yuklanadi.
#
# DEPLOY BUZILMAYDI: `build.sh` biror sabab bilan yiqilsa (tarmoq, cargo) 0 bilan chiqadi va papka bo'sh
# qoladi — ilova avvalgidek bulutli provayderga murojaat qiladi (`apps/ai_chat/tinyasr.py`).
# Litsenziya: tinyasr va model — GPLv3 (`/opt/tinyasr/LICENSE`, NOTICE); ular faqat server ichida ishlaydi.
FROM rust:1-bookworm AS asr

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates curl gzip \
 && rm -rf /var/lib/apt/lists/*
# Speaker verification (ovoz egasi): ECAPA-TDNN VoxCeleb ONNX (Apache-2.0). Build yiqilmasin —
# model yuklanmasa eski xatti-harakat saqlanadi (`apps/voice_control/speaker.py`).
RUN mkdir -p /opt/speaker \
 && (curl -fsSL --retry 3 --retry-delay 2 -o /opt/speaker/ecapa-any-length.onnx \
       "https://huggingface.co/kenrunio/transcriber-speaker-onnx/resolve/4467ef1f92829ca0ff4bbdaa70d31f7d7d25c12c/ecapa-any-length.onnx" \
     && echo "700b63064ee98981186f59f247d28e56f7f6ab265d8b50ebb450db5a8ce21dc7  /opt/speaker/ecapa-any-length.onnx" | sha256sum -c - \
     && printf '%s\n' "ECAPA-TDNN speaker embedding ONNX — SpeechBrain spkrec-ecapa-voxceleb (Apache-2.0)." > /opt/speaker/NOTICE) \
    || (rm -f /opt/speaker/ecapa-any-length.onnx; echo "speaker: model yuklanmadi — eski xatti-harakat")

COPY scripts/tinyasr /opt/tinyasr-src
# REF — aniq commit: build takrorlanuvchi bo'lsin. Model: MODEL=uz (models/<nom>.tzf.gz).
RUN OUT=/opt/tinyasr REF=bd8e59900de75a18ce1dc0041d6afb703a53c117 MODEL=uz \
    bash /opt/tinyasr-src/build.sh || echo "tinyasr: yig'ilmadi — bulutli provayder ishlaydi"

# --- React frontend: repoda dist yo'q (CI qurmaydi), FastAPI uni frontend/dist/client dan beradi ---
FROM node:22-slim AS web
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend .
RUN npm run build

FROM python:3.10-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    PORT=8002

WORKDIR /app

# PostgreSQL 18 client (pgdg) — serverdagi PostgreSQL 18 ga mos pg_dump
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl gnupg \
 && curl -fsSL https://www.postgresql.org/media/keys/ACCC4CF8.asc \
      | gpg --batch --dearmor -o /usr/share/keyrings/postgresql.gpg \
 && echo "deb [signed-by=/usr/share/keyrings/postgresql.gpg] https://apt.postgresql.org/pub/repos/apt $(. /etc/os-release && echo "$VERSION_CODENAME")-pgdg main" \
      > /etc/apt/sources.list.d/pgdg.list \
 && apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client-18 \
 && apt-get purge -y --auto-remove gnupg \
 && rm -rf /var/lib/apt/lists/*

# uv (PyPI'dan, Railpack ishlatgan versiya) — bog'liqliklar uv.lock bo'yicha,
# avval faqat lock (Docker keshi uchun)
RUN pip install --no-cache-dir uv==0.12.10
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY . .
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable \
 && mkdir -p backups media apps/activity/data
COPY --from=web /frontend/dist frontend/dist

# Mahalliy o'zbekcha matn → ovoz: Gapiring v2 Large (int8, 346 MB) modeli image ichida oldindan yuklanadi.
# Yuklab bo'lmasa build BUZILMAYDI: ilova brauzer ovoziga qaytadi (`apps/ai_chat/gapiring_tts.py`).
ENV HF_HOME=/opt/gapiring \
    HF_HUB_DISABLE_TELEMETRY=1 \
    GAPIRING_MODEL=large \
    GAPIRING_PRECISION=int8 \
    GAPIRING_VOICE=f1 \
    GAPIRING_ROLE=assistant \
    GAPIRING_MANNER=warm \
    GAPIRING_THREADS=2
RUN mkdir -p /opt/gapiring \
 && .venv/bin/python -c "from gapiring import fetch; fetch('large', 'int8')" \
    || echo "gapiring: Large v2 modeli yuklanmadi — ilova brauzer ovoziga qaytadi"
# Runtime'da model faqat keshdan o'qiladi (tarmoq kutish yo'q); yuklanmagan bo'lsa darhol brauzer ovoziga qaytadi.
ENV HF_HUB_OFFLINE=1

# Mahalliy ovoz tanish fayllari (bo'sh bo'lsa ham COPY ishlaydi — xususiyat shunchaki o'chiq qoladi)
COPY --from=asr /opt/tinyasr /opt/tinyasr
ENV TINYASR_MODEL_DIR=/opt/tinyasr \
    TINYASR_LIB=/opt/tinyasr/libtinyasr_ffi.so \
    TINYASR_LANGS=uz-Latn
# Ovoz egasi (speaker verification) modeli — ixtiyoriy, bo'lmasa eski xatti-harakat
COPY --from=asr /opt/speaker /opt/speaker
ENV VOICE_SPEAKER_MODEL=/opt/speaker/ecapa-any-length.onnx \
    VOICE_SPEAKER_THREADS=1

ENV PATH="/app/.venv/bin:$PATH"
EXPOSE 8002

# Railpack bilan bir xil start buyrug'i (PORT env dan)
CMD ["python", "app.py"]
