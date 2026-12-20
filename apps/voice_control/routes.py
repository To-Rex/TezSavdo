"""Retail admin — ovozli boshqaruv API (`/retail-admin/voice/*`).

* `POST /voice/transcribe` — brauzer yozgan 16 kHz WAV → matn. Mavjud ovoz manbasidan foydalanadi
  (`apps.ai_chat.voice`: mahalliy tinyasr yoki kompaniya provayderi; sozlamalar MX Agent'ning o'zi).
  Ovoz SAQLANMAYDI; sarf `ai_usage` da `VOICE` manbasi bilan yoziladi (mavjud cheklovlar qoidasi).
* `POST /voice/parse` — matn + joriy sahifa + ruxsat etilgan bo'limlar ro'yxati → tuzilgan amal
  (`apps.voice_control.commands.parse_command`). Hech narsa yozmaydi; amalni brauzer o'z DOM'i
  orqali (mavjud havola/tugmalar) bajaradi, shuning uchun yangi yozuvchi yo'l va yangi ruxsat yo'q.

Ikkala yo'l `home` bo'limi huquqi bilan ochiladi (`di.SECTION_ALIASES` da `voice → home`) — admin
panelga kira oladigan har bir xodim foydalanadi, lekin faqat o'zida ko'rinadigan bo'limlarga
o'ta oladi (ro'yxatni brauzer DOM'dan beradi, sahifa manzili esa `get_admin_user` bilan tekshiriladi).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.ai_chat import voice
from apps.retail_admin import di
from apps.retail_admin.di import get_admin_user
from apps.user.models import User
from apps.voice_control import speaker
from apps.voice_control.commands import parse_command
from apps.voice_control.models import UserVoiceprint
from apps.voice_control.stop_words import is_stop_phrase, language_plan
from config.database import get_async_session

router = APIRouter(prefix="/retail-admin", tags=["Retail Admin"], include_in_schema=False)

STRICT = ConfigDict(extra="forbid")


class VoiceSectionIn(BaseModel):
    model_config = STRICT
    href: str = Field(min_length=1, max_length=300)
    label: str = Field("", max_length=160)


class VoiceCommandIn(BaseModel):
    model_config = STRICT
    text: str = Field(min_length=1, max_length=500)
    page: str = Field("", max_length=300)
    title: str = Field("", max_length=200)
    sections: list[VoiceSectionIn] = Field(default_factory=list, max_length=250)
    locale: str = Field("uz", max_length=10)


def _owner_key(user) -> str:
    """Bir tenant bazasida oddiy xodim va markaziy SUPERADMIN id si to'qnashmasin."""
    prefix = "c" if getattr(user, "_control_row", None) is not None else "u"
    return f"{prefix}:{int(getattr(user, 'id', 0) or 0)}"


async def _voiceprint_row(session: AsyncSession, user) -> UserVoiceprint | None:
    row = (await session.execute(
        select(UserVoiceprint).where(UserVoiceprint.owner_key == _owner_key(user))
    )).scalar_one_or_none()
    if row is not None and (row.model != speaker.MODEL_ID or row.deleted_at is not None):
        return None
    return row


def _owner_payload(row: UserVoiceprint | None) -> dict:
    available = speaker.available()
    return {
        "ok": True,
        "available": available,
        "enrolled": bool(row is not None),
        "model": speaker.MODEL_ID if available else "",
        "samples": int(row.samples or 0) if row is not None else 0,
        "updated_at": row.updated_at.isoformat() if row is not None and row.updated_at else None,
    }


@router.post("/voice/parse")
async def voice_parse(body: VoiceCommandIn, user: User = Depends(get_admin_user)):
    """Matnni tuzilgan amalga aylantiradi (deterministik, tez, bazaga yozmaydi)."""
    allowed = set(di.access_of(user))
    sections = []
    for s in body.sections:
        href = s.href.strip()
        if not href.startswith("/") or href.startswith("//"):
            continue
        path = href.split("?", 1)[0].split("#", 1)[0]
        if any(part in (".", "..") for part in path.split("/")):
            continue
        # faqat foydalanuvchiga ochiq bo'limlar (brauzer DOM'i ham shularni beradi; qo'lda so'rov ham xavfsiz)
        if (path == "/retail-admin" or path.startswith("/retail-admin/")) and di.section_of(href) in allowed:
            sections.append({"href": href, "label": s.label})
    result = parse_command(body.text, page=body.page, title=body.title, sections=sections)
    return JSONResponse(result, headers={"Cache-Control": "no-store"})


@router.post("/voice/transcribe")
async def voice_transcribe(
    file: UploadFile = File(...),
    lang: str = Form("auto"),
    provider_id: str = Form(""),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """Brauzer yozgan WAV → matn. Xatolar mavjud `/ai/voice` bilan bir xil formatda qaytadi."""
    from apps.ai_chat import voice
    from apps.ai_chat.scope import Scope
    from apps.retail_admin.ai_chat_pages import _voice_heard, _voice_provider

    raw = await file.read(voice.MAX_BYTES + 1)
    wav, heard, cfg = await _voice_heard(raw, (lang or "auto").strip()[:10], (provider_id or "").strip() or None,
                                         session, user)
    if wav is None:
        return cfg
    await voice.record(session, Scope.of(user), cfg, heard, wav.seconds)
    text = (heard.text or "").strip()
    return JSONResponse({
        "ok": True,
        "text": text,
        "empty": not bool(text),
        "seconds": round(wav.seconds, 1),
        "provider": _voice_provider((lang or "auto").strip()[:10], heard, cfg),
        "engine": heard.engine,
    }, headers={"Cache-Control": "no-store"})

@router.get("/voice/owner")
async def voice_owner_get(session: AsyncSession = Depends(get_async_session),
                          user: User = Depends(get_admin_user)):
    """Joriy foydalanuvchining ovoz egasi profili holati (embedding qaytmaydi)."""
    row = await _voiceprint_row(session, user)
    return JSONResponse(_owner_payload(row), headers={"Cache-Control": "no-store"})


@router.post("/voice/owner/enroll")
async def voice_owner_enroll(file: UploadFile = File(...),
                             session: AsyncSession = Depends(get_async_session),
                             user: User = Depends(get_admin_user)):
    """Ovoz egasi profilini yaratish/yangilash — 0.35–12 s tabiiy gap (WAV)."""
    raw = await file.read(voice.MAX_BYTES + 1)
    if len(raw) > voice.MAX_BYTES:
        return JSONResponse({"ok": False, "error": "Ovoz juda uzun"}, status_code=413)
    if not speaker.available():
        return JSONResponse({"ok": False, "available": False, "code": "SPEAKER_UNAVAILABLE",
                             "error": "Ovoz egasi modeli serverga o'rnatilmagan"}, status_code=503)
    try:
        emb, seconds = await speaker.embedding_from_wav_async(raw, min_seconds=0.35)
    except speaker.SpeakerRefused as exc:
        return JSONResponse({"ok": False, "error": str(exc), "code": "SPEAKER_REFUSED"}, status_code=400)
    except speaker.SpeakerUnavailable as exc:
        return JSONResponse({"ok": False, "available": False, "error": str(exc), "code": "SPEAKER_UNAVAILABLE"}, status_code=503)
    row = (await session.execute(
        select(UserVoiceprint).where(UserVoiceprint.owner_key == _owner_key(user))
    )).scalar_one_or_none()
    if row is None:
        row = UserVoiceprint(owner_key=_owner_key(user), user_id=int(getattr(user, "id", 0) or 0),
                             embedding=emb, model=speaker.MODEL_ID, samples=1)
        session.add(row)
    else:
        row.user_id = int(getattr(user, "id", 0) or 0)
        row.embedding = emb
        row.model = speaker.MODEL_ID
        row.samples = int(row.samples or 0) + 1
        row.deleted_at = None
    await session.commit()
    await session.refresh(row)
    out = _owner_payload(row)
    out["duration"] = round(seconds, 2)
    return JSONResponse(out, headers={"Cache-Control": "no-store"})


@router.delete("/voice/owner")
async def voice_owner_delete(session: AsyncSession = Depends(get_async_session),
                             user: User = Depends(get_admin_user)):
    """Ovoz egasi profilini o'chirish — keyingi gacha eski xatti-harakat."""
    row = (await session.execute(
        select(UserVoiceprint).where(UserVoiceprint.owner_key == _owner_key(user))
    )).scalar_one_or_none()
    if row is not None:
        await session.delete(row)
        await session.commit()
    return JSONResponse(_owner_payload(None), headers={"Cache-Control": "no-store"})


@router.post("/voice/verify")
async def voice_verify(file: UploadFile = File(...),
                       session: AsyncSession = Depends(get_async_session),
                       user: User = Depends(get_admin_user)):
    """Gap bo'lagini joriy foydalanuvchining ovoz iziga solishtiradi.

    Profil bo'lmasa eski xatti-harakat saqlanadi (`match: true, enrolled: false`) — profil faqat
    o'qitish dialogi (`/voice/owner/enroll`) orqali yaratiladi; birinchi gapirgan odam avtomatik
    ega bo'lib qolmaydi. Model yo'q bo'lsa ham eski xatti-harakat (`match: true, available: false`).
    """
    raw = await file.read(voice.MAX_BYTES + 1)
    if len(raw) > voice.MAX_BYTES:
        return JSONResponse({"ok": False, "error": "Ovoz juda uzun"}, status_code=413)
    if not speaker.available():
        return JSONResponse({"ok": True, "available": False, "enrolled": False, "match": True,
                             "score": None, "auto_enrolled": False},
                            headers={"Cache-Control": "no-store"})
    row = await _voiceprint_row(session, user)
    if row is None:
        # Profil FAQAT o'qitish orqali yaratiladi (birinchi gapirgan odam avtomatik «ega» bo'lmaydi).
        return JSONResponse({"ok": True, "available": True, "enrolled": False, "match": True,
                             "score": None, "auto_enrolled": False},
                            headers={"Cache-Control": "no-store"})
    try:
        emb, seconds = await speaker.embedding_from_wav_async(raw, min_seconds=speaker.MIN_EMBED_SECONDS)
    except speaker.SpeakerRefused as exc:
        # Audio juda qisqa/jim — eski funksiyani buzmaymiz (matn baribir browser tanishidan kelgan).
        return JSONResponse({"ok": False, "available": True, "match": True, "reason": "audio",
                             "error": str(exc), "auto_enrolled": False},
                            headers={"Cache-Control": "no-store"})
    except speaker.SpeakerUnavailable as exc:
        return JSONResponse({"ok": True, "available": False, "enrolled": False, "match": True,
                             "score": None, "auto_enrolled": False, "error": str(exc)},
                            headers={"Cache-Control": "no-store"})
    score, match = speaker.compare(list(row.embedding or []), emb, seconds)
    return JSONResponse({"ok": True, "available": True, "enrolled": True, "match": bool(match),
                         "score": score, "threshold": speaker.threshold_for(seconds),
                         "auto_enrolled": False, "duration": round(seconds, 2)},
                        headers={"Cache-Control": "no-store"})


@router.post("/voice/stop")
async def voice_stop(
    file: UploadFile = File(...),
    lang: str = Form("auto"),
    session: AsyncSession = Depends(get_async_session),
    user: User = Depends(get_admin_user),
):
    """TTS o‘qiyotganda qisqa VAD bo‘lagida «to‘xta» so‘zini tekshirish (ko‘p tilli).

    Brauzerdagi asosiy `SpeechRecognition` ga TEGMAYDI — alohida Web Audio bo‘lagi yuboriladi.
    Faqat mahalliy `tinyasr` ishlatiladi (tarmoqqa chiqmaydi, `ai_usage` ga yozilmaydi);
    matn faqat to‘xtatish lug‘ati bilan solishtiriladi, boshqa gap `stop: false` qaytadi.
    """
    from apps.ai_chat import tinyasr, voice

    raw = await file.read(voice.MAX_BYTES + 1)
    try:
        wav = voice.read_wav(raw)
    except voice.VoiceRefused as e:
        return JSONResponse({"ok": False, "stop": False, "error": str(e), "code": "VOICE_REFUSED"},
                            status_code=400, headers={"Cache-Control": "no-store"})
    if not voice.local_ready():
        return JSONResponse({"ok": False, "stop": False, "available": False,
                             "error": "Mahalliy ovoz modeli (tinyasr) o‘rnatilmagan", "code": "LOCAL"},
                            status_code=503, headers={"Cache-Control": "no-store"})
    try:
        st = tinyasr.status()
        langs = list(st.langs or [])
    except Exception:  # noqa: BLE001
        langs = []
    plan = language_plan((lang or "auto").strip()[:10], langs)
    texts: list[str] = []
    errors: list[str] = []
    for code in plan:
        try:
            text = await tinyasr.transcribe(wav.samples, wav.rate, code)
        except tinyasr.LocalError as e:
            errors.append(str(e)[:200])
            continue
        except Exception as e:  # noqa: BLE001
            errors.append(str(e)[:200])
            continue
        text = voice.clean(text)
        if text:
            texts.append(text)
        if is_stop_phrase(text):
            # Ovoz egasi profili bo'lsa — «to'xta» ham faqat egasining ovozida qabul qilinadi.
            if speaker.available():
                row = await _voiceprint_row(session, user)
                if row is not None:
                    try:
                        emb, seconds = await speaker.embedding_from_wav_async(raw, min_seconds=0.15)
                        score, match = speaker.compare(list(row.embedding or []), emb, seconds)
                    except (speaker.SpeakerRefused, speaker.SpeakerUnavailable):
                        match, score = False, None
                    if not match:
                        return JSONResponse({"ok": True, "stop": False, "text": text, "lang": code,
                                             "speaker_match": False, "score": score},
                                            headers={"Cache-Control": "no-store"})
            return JSONResponse({"ok": True, "stop": True, "text": text, "lang": code},
                                headers={"Cache-Control": "no-store"})
    if texts:
        return JSONResponse({"ok": True, "stop": False, "text": texts[0], "lang": plan[0]},
                            headers={"Cache-Control": "no-store"})
    if errors and len(errors) >= len(plan):
        return JSONResponse({"ok": False, "stop": False, "available": False,
                             "error": errors[0], "code": "LOCAL"},
                            status_code=503, headers={"Cache-Control": "no-store"})
    return JSONResponse({"ok": True, "stop": False, "text": "", "lang": plan[0] if plan else ""},
                        headers={"Cache-Control": "no-store"})
