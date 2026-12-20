"""Filial bo'ylab umumiy kassa sozlamalari (kalit bo'yicha): menejer, admin, CEO
yoki asosiy kassir kassa dasturidan «Hammaga yuklash» qiladi (PUT), filialdagi
har bir kassa o'ziga tortadi (GET). Chek shabloni bilan bir xil qoidalar
(apps/receipt_template): har PUT yangi versiya, `after_version` bilan tejamkor GET,
jonli kanalga `branch_setting` hodisasi.

Kalitlar: `packet_barcodes` — sotuvda taklif qilinadigan paket turlari
(shtrix-kodlar ro'yxati); `settings_access` — asosiy kassirga ochiq Sozlamalar
bo'limlari (faqat menejer/admin/CEO yuklaydi); `fiscal_rules` — kassaning E-POS
qoidalari (javobni kutish, rad etilgan cheklarni o'zi qayta yuborish).
Yangi kalit — kassa dasturi va shu ro'yxat.
"""
import json
import re
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from apps.branch_setting.models import BranchSetting
from apps.branch_setting.schemas import BranchSettingIn, BranchSettingOut, BranchSettingVersionOut
from apps.realtime.bus import publish
from apps.receipt_template.routes import PUBLISH_TYPES, _resolve_branch, can_publish
from apps.user.di import get_current_user_by_token
from apps.user.models import User
from config import tenancy
from config.database import get_async_session
from config.limits import clamp_limit

router = APIRouter(
    prefix="/branch-settings",
    tags=["Branch settings"],
)

KNOWN_KEYS = {
    "packet_barcodes": "Paket turlari — sotuvda taklif qilinadigan tovarlarning shtrix-kodlari (ro'yxat).",
    "settings_access": "Kassa Sozlamalar sahifasida asosiy kassirga ochiq bo'limlar: {\"main_cashier\": [bo'lim kalitlari]}. "
                       "Faqat menejer / admin / CEO yuklaydi.",
    "low_stock": "«Tugayotgan» tovarlarning umumiy chegarasi: {\"piece\": 5, \"weight\": 2} — dona va tarozi (kg) "
                 "tovarlar uchun; o'z minimal qoldig'i (products.min_stock) bo'lgan tovarga o'shanisi. "
                 "MXManager va GET /low-stock/ ishlatadi.",
    "fiscal_rules": "Kassaning E-POS qoidalari: {\"wait\": false, \"wait_seconds\": 60, \"auto_resend\": false} — "
                    "fiskal modul javob bermasa kassa uni kutadimi va qancha (soniya; 0 — javob kelguncha), modul rad "
                    "etgan chek tovar tuzatilgach o'zi qayta yuboriladimi. Ikkalasi standart holatda o'chiq.",
    "allow_negative_products": "Kassa «1C ruxsat bergan tovar» qoidasi: {\"enabled\": true} — 1C (yoki admin) tovarni "
                               "qoldiqsiz sotishga ruxsat bergan bo'lsa (`allow_negative`), kassa u tovarni qoldiq 0 "
                               "bo'lsa ham sotadimi. `false` — ruxsat berilgan bo'lsa ham qat'iy nazorat: qoldiqsiz "
                               "sotilmaydi. Standart yoqilgan. Menejer / admin / CEO yoki asosiy kassir yuklaydi.",
}
# Kassa Sozlamalar sahifasining bo'limlari (kassa dasturi bilan bir xil ro'yxat, shu tartibda).
SETTINGS_SECTIONS = ["appearance", "scanning", "launcher", "kiosk", "keyboard", "printer", "packets", "station",
                     "fiscal", "sale", "shtrix", "data", "developer", "about"]
# Asosiy kassir o'ziga ruxsat bera olmasin: bu kalitlarni faqat boshqaruvchi rollar yuklaydi.
MANAGER_ONLY_KEYS = {"settings_access"}
_KEY_RE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_VALUE_CHARS = 200_000


def _check_key(key: str) -> str:
    if not _KEY_RE.match(key or ""):
        raise HTTPException(status_code=400, detail="Kalit: kichik lotin harflar, raqamlar va _ (40 belgigacha)")
    if key not in KNOWN_KEYS:
        raise HTTPException(status_code=404, detail=f"Noma'lum sozlama kaliti: {key}. Mavjud: {', '.join(sorted(KNOWN_KEYS))}")
    return key


def _normalize_settings_access(value) -> dict:
    """`{"main_cashier": [...]}` — faqat ma'lum bo'lim kalitlari, ekran tartibida, takrorsiz; `about` doim."""
    if not isinstance(value, dict) or not isinstance(value.get("main_cashier"), list):
        raise HTTPException(status_code=400, detail='settings_access: {"main_cashier": [bo\'lim kalitlari]} bo\'lishi kerak')
    raw = value["main_cashier"]
    if not all(isinstance(x, str) for x in raw):
        raise HTTPException(status_code=400, detail="settings_access: bo'lim kalitlari matn bo'lishi kerak")
    unknown = sorted(set(raw) - set(SETTINGS_SECTIONS))
    if unknown:
        raise HTTPException(status_code=400, detail=f"settings_access: noma'lum bo'lim: {', '.join(unknown)}. "
                                                    f"Mavjud: {', '.join(SETTINGS_SECTIONS)}")
    wanted = set(raw) | {"about"}
    return {"main_cashier": [k for k in SETTINGS_SECTIONS if k in wanted]}


LOW_STOCK_DEFAULT = {"piece": 5, "weight": 2}
LOW_STOCK_MAX = 1_000_000


def normalize_low_stock(value) -> dict:
    """`{"piece": dona chegarasi, "weight": kg chegarasi}` — sonlar, 0 … 1 000 000, 3 xonagacha; yo'q kalit — sukut."""
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail='low_stock: {"piece": son, "weight": son} bo\'lishi kerak')
    out = {}
    for k, default in LOW_STOCK_DEFAULT.items():
        raw = value.get(k, default)
        try:
            num = round(float(raw), 3)
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail=f"low_stock.{k}: son bo'lishi kerak")
        if not (0 <= num <= LOW_STOCK_MAX):
            raise HTTPException(status_code=400, detail=f"low_stock.{k}: 0 dan {LOW_STOCK_MAX} gacha")
        out[k] = int(num) if num == int(num) else num
    return out


# Kassa taklif qiladigan kutish muddatlari (soniya); 0 — modul javob berguncha. Kassa dasturi bilan bir xil ro'yxat.
FISCAL_WAIT_CHOICES = (30, 60, 120, 300, 0)
FISCAL_RULES_DEFAULT = {"wait": False, "wait_seconds": 60, "auto_resend": False}


def normalize_fiscal_rules(value) -> dict:
    """`{"wait": bool, "wait_seconds": 30|60|120|300|0, "auto_resend": bool}` — yo'q kalit standart qiymat oladi
    (ikkala qoida o'chiq). Noto'g'ri tur yoki ro'yxatda yo'q muddat — 400: kassalarga tushunarsiz qiymat ketmasin."""
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail='fiscal_rules: {"wait": true/false, "wait_seconds": son, '
                                                    '"auto_resend": true/false} bo\'lishi kerak')
    out = dict(FISCAL_RULES_DEFAULT)
    for k in ("wait", "auto_resend"):
        if k in value:
            if not isinstance(value[k], bool):
                raise HTTPException(status_code=400, detail=f"fiscal_rules.{k}: true yoki false bo'lishi kerak")
            out[k] = value[k]
    if "wait_seconds" in value:
        seconds = value["wait_seconds"]
        if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds not in FISCAL_WAIT_CHOICES:
            raise HTTPException(status_code=400, detail="fiscal_rules.wait_seconds: "
                                                        f"{', '.join(str(x) for x in FISCAL_WAIT_CHOICES)} dan biri "
                                                        "(0 — javob kelguncha)")
        out["wait_seconds"] = seconds
    return out


def _newest(branch_id: int, key: str):
    return (
        select(BranchSetting)
        .where(BranchSetting.branch_id == branch_id, BranchSetting.key == key, BranchSetting.deleted_at.is_(None))
        .order_by(BranchSetting.version.desc())
        .limit(1)
    )


ALLOW_NEGATIVE_DEFAULT = {"enabled": True}


def normalize_allow_negative_products(value) -> dict:
    """`{"enabled": bool}` — 1C ruxsat bergan tovarni qoldiqsiz sotish qoidasi. Noto'g'ri tur — 400
    (kassalarga tushunarsiz qiymat ketmasin); kalit yo'q — standart (yoqilgan)."""
    if not isinstance(value, dict):
        raise HTTPException(status_code=400, detail='allow_negative_products: {"enabled": true/false} bo\'lishi kerak')
    out = dict(ALLOW_NEGATIVE_DEFAULT)
    if "enabled" in value:
        if not isinstance(value["enabled"], bool):
            raise HTTPException(status_code=400,
                                detail="allow_negative_products.enabled: true yoki false bo'lishi kerak")
        out["enabled"] = value["enabled"]
    return out


def _out(row: BranchSetting, *, full: bool) -> BranchSettingOut:
    return BranchSettingOut(
        branch_id=row.branch_id, key=row.key, version=row.version, changed=full,
        value=json.loads(row.value) if full else None,
        uploaded_by_name=row.uploaded_by_name, uploaded_at=row.created_at, note=row.note,
    )


@router.get("/{key}", response_model=BranchSettingOut)
async def get_branch_setting(
    key: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    after_version: int = 0,
):
    """Filialning amaldagi sozlamasi. Kassa `after_version` (o'zidagi versiya) bilan so'raydi:
    yangisi bo'lmasa `changed: false` va versiya raqami, bo'lsa qiymat. 404 — hali yuklanmagan."""
    key = _check_key(key)
    bid = await _resolve_branch(session, current_user, branch_id, for_write=False)
    row = (await session.execute(_newest(bid, key))).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Bu filial uchun bu sozlama yuklanmagan")
    return _out(row, full=row.version > int(after_version or 0))


@router.get("/{key}/history", response_model=list[BranchSettingVersionOut])
async def branch_setting_history(
    key: str,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
    branch_id: int | None = None,
    limit: int = 50,
):
    """Sozlama versiyalari (yangi → eski): kim, qachon, izoh."""
    key = _check_key(key)
    limit = clamp_limit(limit)
    bid = await _resolve_branch(session, current_user, branch_id, for_write=False)
    rows = (await session.execute(
        select(BranchSetting)
        .where(BranchSetting.branch_id == bid, BranchSetting.key == key, BranchSetting.deleted_at.is_(None))
        .order_by(BranchSetting.version.desc()).limit(limit)
    )).scalars().all()
    return [BranchSettingVersionOut(version=r.version, uploaded_by_name=r.uploaded_by_name, uploaded_at=r.created_at, note=r.note)
            for r in rows]


@router.put("/{key}", response_model=BranchSettingOut)
async def publish_branch_setting(
    key: str,
    payload: BranchSettingIn,
    session: AsyncSession = Depends(get_async_session),
    current_user: User = Depends(get_current_user_by_token),
):
    """«Hammaga yuklash»: MANAGER/ADMIN/SUPERADMIN/CEO yoki asosiy kassir. Yangi versiya
    yoziladi (eskilari qoladi), jonli kanalga `branch_setting` hodisasi ketadi."""
    key = _check_key(key)
    if not can_publish(current_user):
        raise HTTPException(status_code=403, detail="Filial sozlamasini faqat menejer, admin yoki asosiy kassir yuklaydi")
    if key in MANAGER_ONLY_KEYS and current_user.user_type not in PUBLISH_TYPES:
        raise HTTPException(status_code=403, detail="Bu sozlamani faqat menejer, admin yoki CEO yuklaydi")
    value = payload.value
    if key == "packet_barcodes":
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise HTTPException(status_code=400, detail="packet_barcodes: shtrix-kodlar ro'yxati (matnlar) bo'lishi kerak")
    elif key == "settings_access":
        value = _normalize_settings_access(value)
    elif key == "low_stock":
        value = normalize_low_stock(value)
    elif key == "fiscal_rules":
        value = normalize_fiscal_rules(value)
    elif key == "allow_negative_products":
        value = normalize_allow_negative_products(value)
    value_json = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    if len(value_json) > MAX_VALUE_CHARS:
        raise HTTPException(status_code=400, detail="Sozlama juda katta")
    bid = await _resolve_branch(session, current_user, payload.branch_id, for_write=True)
    last = (await session.execute(
        select(func.max(BranchSetting.version)).where(BranchSetting.branch_id == bid, BranchSetting.key == key)
    )).scalar() or 0
    row = BranchSetting(
        branch_id=bid, key=key, version=int(last) + 1, value=value_json,
        uploaded_by=current_user.id,
        uploaded_by_name=(getattr(current_user, "username", None) or getattr(current_user, "name", None) or None),
        note=(payload.note or None), created_at=datetime.now(),
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    try:
        await publish(tenancy.effective_tenant_id(), {"type": "branch_setting", "key": key, "branch_id": bid, "version": row.version})
    except Exception:  # jonli kanal yo'q bo'lsa ham yuklash o'z kuchida
        pass
    return _out(row, full=True)
