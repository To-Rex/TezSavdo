"""Passkey (WebAuthn) qoidalari — admin panelga parolsiz kirish (`docs/PASSKEY.md`).

Kutubxona — `webauthn` (py_webauthn, Duo): imzo, challenge, origin, RP ID va hisoblagich tekshiruvi shunda.
Bu modul faqat bizning qoidalarimiz:

* **RP ID / origin** so'rov domenidan (`X-Forwarded-Host` / `X-Forwarded-Proto` — Traefik ortida). Faqat HTTPS;
  istisno — `localhost` / `127.0.0.1` (lokal sinov). Passkey qaysi domenda yaratilgan bo'lsa FAQAT o'sha domenda
  ishlaydi (`market.mxsoft.uz` dagisi `tezsavdo.uz` da ko'rinmaydi) — bu WebAuthn'ning o'zi, chetlab o'tilmaydi.
* **Challenge** — bazada (`passkey_challenges`), 5 daqiqa, BIR MARTALIK: tekshiruvdan oldin `DELETE … RETURNING`
  bilan olinadi — natija qanday bo'lsa ham qayta ishlatib bo'lmaydi.
* **Foydalanuvchini tasdiqlash (UV) majburiy**: ro'yxatdan o'tkazishda ham, kirishda ham qurilma egasini (Face ID,
  barmoq izi, Windows Hello, PIN) tekshirgan bo'lishi shart — passkey parol O'RNIGA ishlaydi, faqat «qurilma
  qo'limda» yetmaydi.
* **Hisob har kirishda qayta o'qiladi**: o'chirilgan, bloklangan (`BLOCKED` / `INACTIVE`), kompaniyasi yoki filiali
  bloklangan, kompaniyasi nofaol hisobga passkey kirgizmaydi; `account_created_at` mos kelmasa (raqam boshqa
  hisobga o'tgan) — rad.
* **Hisoblagich** kamaysa (nusxa ko'chirilgan autentifikator belgisi) — rad, logga yoziladi.
* **Yangi passkey qo'shish** — faqat yaqinda kirgan sessiyada (`FRESH_SECONDS`) yoki parolni qayta kiritib:
  o'g'irlangan sessiya cookie'si bilan o'ziga doimiy passkey qo'shib olib bo'lmasin.
* Tenant bazasidagi SUPERADMIN (markaziy `control_users` da yo'q) — passkey YO'Q: uning sessiyasi `sa` token bilan
  ishlaydi va hisobi qaysi kompaniyada ekani bir ma'noli emas (markaziy superadmin hisobidan foydalanilsin).

Funksiyalar commit QILMAYDI — chaqiruvchi (`apps/retail_admin/passkey_pages.py`) commit qiladi.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Optional

from fastapi import HTTPException, Request
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    options_to_json,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url
from webauthn.helpers.cose import COSEAlgorithmIdentifier
from webauthn.helpers.exceptions import InvalidAuthenticationResponse, InvalidRegistrationResponse, WebAuthnException
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorSelectionCriteria,
    AuthenticatorTransport,
    PublicKeyCredentialDescriptor,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)

from apps.passkey.control_models import CONTROL, LOGIN, REGISTER, TENANT, PasskeyChallenge, PasskeyCredential
from config import tenancy
from config.security import JWT_SECRET_KEY

_log = logging.getLogger("tezsavdo.passkey")

RP_NAME = "TezSavdo"
#: challenge yashash vaqti — shundan keyin yaroqsiz
CHALLENGE_TTL = timedelta(minutes=5)
#: brauzer oynasi uchun maslahat (ms) — challenge bilan bir xil
TIMEOUT_MS = int(CHALLENGE_TTL.total_seconds() * 1000)
#: shuncha soniya ichida kirgan sessiya parolsiz passkey qo'sha oladi
FRESH_SECONDS = 10 * 60
#: bitta hisobga ko'pi bilan
MAX_PER_ACCOUNT = 20
NAME_MAX = 60
#: HTTP ham ruxsat etilgan lokal manzillar (faqat sinov uchun; boshqa hamma joyda — faqat HTTPS)
LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1"})
#: ES256 va RS256 (Windows Hello RS256 bilan yaratadi)
ALGORITHMS = [COSEAlgorithmIdentifier.ECDSA_SHA_256, COSEAlgorithmIdentifier.RSASSA_PKCS1_v1_5_SHA_256]
#: kirishni rad etadigan hisob holatlari
CLOSED_STATUSES = frozenset({"BLOCKED", "INACTIVE"})

_HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)*$")
_PORT_RE = re.compile(r"^[0-9]{1,5}$")

# AAGUID → qurilma / parol menejeri nomi (passkey ro'yxatida tanish uchun; noma'lumi — brauzer ma'lumotidan)
AAGUID_NAMES = {
    "fbfc3007-154e-4ecc-8c0b-6e020557d7bd": "iCloud Keychain",
    "dd4ec289-e01d-41c9-bb89-70fa845d4bf2": "iCloud Keychain",
    "ea9b8d66-4d01-1d21-3ce4-b6b48cb575d4": "Google Password Manager",
    "adce0002-35bc-c60a-648b-0b25f1f05503": "Chrome (Mac)",
    "08987058-cadc-4b81-b6e1-30de50dcbe96": "Windows Hello",
    "9ddd1817-af5a-4672-a2b9-3e3dd95000a9": "Windows Hello",
    "6028b017-b1d4-4c02-b4b3-afcdafc96bb2": "Windows Hello",
    "53414d53-554e-4700-0000-000000000000": "Samsung Pass",
    "bada5566-a7aa-401f-bd96-45619a55120d": "1Password",
    "d548826e-79b4-db40-a3d8-11116f7e8349": "Bitwarden",
    "531126d6-e717-415c-9320-3d9aa6981239": "Dashlane",
    "fdb141b2-5d84-443e-8a35-4698c205a502": "KeePassXC",
    "50726f74-6f6e-5061-7373-50726f746f6e": "Proton Pass",
}


class PasskeyError(HTTPException):
    """Foydalanuvchiga ko'rinadigan xato: umumiy xato formatida (`error.code`, o'zbekcha `message`)."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(status_code=status, detail={"code": code, "message": message})
        self.code, self.message = code, message


# ---------------------------------------------------------------- domen (RP)

@dataclass(frozen=True)
class RelyingParty:
    rp_id: str
    origin: str


def _first(value: Optional[str]) -> str:
    return (value or "").split(",")[0].strip()


def relying_party(request: Request) -> RelyingParty:
    """So'rov domeni → RP ID va kutilgan origin. HTTPS bo'lmasa (lokal sinovdan tashqari) — `INSECURE_ORIGIN`."""
    host = (_first(request.headers.get("x-forwarded-host")) or _first(request.headers.get("host"))
            or request.url.netloc or "").lower()
    proto = (_first(request.headers.get("x-forwarded-proto")) or request.url.scheme or "").lower()
    name, _, port = host.partition(":")
    if not name or not _HOST_RE.match(name) or (port and not _PORT_RE.match(port)):
        raise PasskeyError("INSECURE_ORIGIN", "Bu manzilda passkey ishlamaydi.")
    if proto == "https":
        origin = "https://" + name + (f":{port}" if port and port != "443" else "")
    elif proto == "http" and name in LOCAL_HOSTS:
        origin = "http://" + name + (f":{port}" if port and port != "80" else "")
    else:
        raise PasskeyError("INSECURE_ORIGIN", "Passkey faqat xavfsiz (https://) manzilda ishlaydi.")
    return RelyingParty(rp_id=name, origin=origin)


def available(request: Request) -> Optional[RelyingParty]:
    try:
        return relying_party(request)
    except PasskeyError:
        return None


def ensure_same_origin(request: Request, rp: RelyingParty) -> None:
    """O'zgartiruvchi so'rov faqat shu sahifadan (CSRF): brauzer `fetch` POST'da `Origin` ni har doim yuboradi."""
    if (request.headers.get("origin") or "").rstrip("/").lower() != rp.origin:
        raise PasskeyError("BAD_ORIGIN", "So'rov boshqa sahifadan keldi. Sahifani yangilab, qayta urinib ko'ring.", 403)


# ---------------------------------------------------------------- hisob (egasi)

@dataclass
class Owner:
    kind: str                      # CONTROL / TENANT
    tenant_id: Optional[int]
    user_id: int
    username: str
    display_name: str
    created_at: Optional[datetime]
    password_hash: str = ""

    @property
    def handle(self) -> bytes:
        """WebAuthn user handle: hisob uchun barqaror, tashqariga hech narsa bildirmaydi (server siri bilan HMAC).
        Bir qurilmada bitta hisobga ikkinchi passkey yaratilsa avvalgisining o'rniga yoziladi."""
        stamp = self.created_at.replace(microsecond=0).isoformat() if self.created_at else ""
        msg = f"tezsavdo-passkey:{self.kind}:{self.tenant_id or 0}:{self.user_id}:{stamp}".encode()
        return hmac.new(JWT_SECRET_KEY.encode(), msg, hashlib.sha256).digest()

    def matches(self, row) -> bool:
        return (row.owner_kind == self.kind and (row.tenant_id or None) == (self.tenant_id or None)
                and row.user_id == self.user_id)


def _owner_where(owner: Owner):
    cond = [PasskeyCredential.owner_kind == owner.kind, PasskeyCredential.user_id == owner.user_id]
    if owner.tenant_id is None:
        cond.append(PasskeyCredential.tenant_id.is_(None))
    else:
        cond.append(PasskeyCredential.tenant_id == owner.tenant_id)
    return cond


def _full_name(first: Optional[str], last: Optional[str]) -> str:
    return " ".join(x.strip() for x in (first, last) if x and x.strip())


def _same_stamp(a: Optional[datetime], b: Optional[datetime]) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return a.replace(microsecond=0) == b.replace(microsecond=0)


def _token_claims(request: Request) -> dict:
    from apps.retail_admin.di import COOKIE_NAME
    from apps.user.jwt_handler import decode_token

    return decode_token(request.cookies.get(COOKIE_NAME) or "") or {}


async def owner_of(request: Request, user, session: AsyncSession) -> Owner:
    """Panelga kirgan foydalanuvchi → passkey egasi. Hisob ma'lumoti bazadan YANGI o'qiladi (sessiya keshidan emas)."""
    from apps.user.models import User, UserType

    row = getattr(user, "_control_row", None)
    if row is not None:
        cu = await tenancy.get_control_user_by_id(int(row.id))
        if cu is None:
            raise PasskeyError("ACCOUNT_GONE", "Hisob topilmadi. Qaytadan kiring.", 401)
        return Owner(CONTROL, None, cu.id, cu.username, _full_name(cu.first_name, cu.last_name) or cu.username,
                     cu.created_at, cu.password or "")
    if user.user_type == UserType.SUPERADMIN:
        raise PasskeyError("SUPERADMIN_TENANT", "Bu hisob kompaniya bazasidagi superadmin — passkey markaziy superadmin "
                                                "hisobi uchun ishlaydi.", 403)
    tid = tenancy.current_tenant_id()
    claims = _token_claims(request)
    if tid is None or claims.get("sa") or str(claims.get("tid") or "") != str(tid):
        raise PasskeyError("ACCOUNT_UNKNOWN", "Hisobingiz qaysi kompaniyada ekani aniqlanmadi. Chiqib, qaytadan kiring.", 403)
    fresh = (await session.execute(select(User.id, User.username, User.first_name, User.last_name, User.created_at,
                                          User.password).where(User.id == user.id, User.deleted_at.is_(None)))).first()
    if fresh is None:
        raise PasskeyError("ACCOUNT_GONE", "Hisob topilmadi. Qaytadan kiring.", 401)
    tenant = tenancy.cached_tenants().get(tid)
    name = _full_name(fresh.first_name, fresh.last_name) or fresh.username
    if tenant is not None and tenant.name:
        name = f"{name} · {tenant.name}"
    return Owner(TENANT, tid, fresh.id, fresh.username, name, fresh.created_at, fresh.password or "")


def session_is_fresh(request: Request, now: Optional[float] = None) -> bool:
    """Sessiya `FRESH_SECONDS` ichida ochilganmi (`login_response` tokenga `iat` yozadi; eski tokenda yo'q — eski)."""
    iat = _token_claims(request).get("iat")
    if not isinstance(iat, (int, float)):
        return False
    return 0 <= (now if now is not None else time.time()) - float(iat) <= FRESH_SECONDS


async def password_ok(owner: Owner, password: str) -> bool:
    from config.security import verify_password_async

    if not password or not owner.password_hash:
        return False
    try:
        return await verify_password_async(password, owner.password_hash)
    except Exception:  # noqa: BLE001 — buzuq xesh: mos emas
        return False


# ---------------------------------------------------------------- challenge

async def _new_challenge(control: AsyncSession, *, purpose: str, rp: RelyingParty, owner: Optional[Owner] = None) -> bytes:
    from webauthn.helpers import generate_challenge

    now = datetime.now()
    await control.execute(delete(PasskeyChallenge).where(PasskeyChallenge.expires_at < now))
    raw = generate_challenge()
    control.add(PasskeyChallenge(
        challenge=bytes_to_base64url(raw), purpose=purpose, rp_id=rp.rp_id, origin=rp.origin,
        owner_kind=owner.kind if owner else None, tenant_id=owner.tenant_id if owner else None,
        user_id=owner.user_id if owner else None, created_at=now, expires_at=now + CHALLENGE_TTL))
    return raw


def challenge_of(credential: Any) -> Optional[str]:
    """Brauzer javobidagi challenge (clientDataJSON ichidan) — kanonik base64url. Buzuq bo'lsa `None`."""
    try:
        raw = credential["response"]["clientDataJSON"]
        data = json.loads(base64url_to_bytes(raw))
        value = data.get("challenge")
        return bytes_to_base64url(base64url_to_bytes(value)) if isinstance(value, str) and value else None
    except Exception:  # noqa: BLE001
        return None


async def take_challenge(control: AsyncSession, credential: Any, *, purpose: str,
                         rp: RelyingParty) -> PasskeyChallenge:
    """Challenge'ni BIR MARTA oladi (o'chiradi). Chaqiruvchi darhol commit qilsin — tekshiruv yiqilsa ham qaytmaydi."""
    value = challenge_of(credential) if isinstance(credential, dict) else None
    if not value:
        raise PasskeyError("BAD_RESPONSE", "Brauzer javobi noto'g'ri. Qayta urinib ko'ring.")
    row = (await control.execute(
        delete(PasskeyChallenge).where(PasskeyChallenge.challenge == value)
        .returning(PasskeyChallenge.purpose, PasskeyChallenge.rp_id, PasskeyChallenge.origin,
                   PasskeyChallenge.owner_kind, PasskeyChallenge.tenant_id, PasskeyChallenge.user_id,
                   PasskeyChallenge.expires_at))).first()
    if (row is None or row.purpose != purpose or row.rp_id != rp.rp_id or row.origin != rp.origin
            or row.expires_at < datetime.now()):
        raise PasskeyError("CHALLENGE_EXPIRED", "Vaqt tugadi yoki so'rov eskirgan. Qayta urinib ko'ring.")
    return row


# ---------------------------------------------------------------- ro'yxatdan o'tkazish

def _transports(values) -> list[AuthenticatorTransport]:
    out = []
    for v in values or []:
        try:
            out.append(AuthenticatorTransport(v))
        except ValueError:
            continue
    return out


async def list_for(control: AsyncSession, owner: Owner) -> list[PasskeyCredential]:
    return list((await control.execute(
        select(PasskeyCredential).where(*_owner_where(owner))
        .order_by(PasskeyCredential.created_at.desc(), PasskeyCredential.id.desc()))).scalars().all())


async def registration_options(control: AsyncSession, rp: RelyingParty, owner: Owner) -> dict:
    mine = await list_for(control, owner)
    if len(mine) >= MAX_PER_ACCOUNT:
        raise PasskeyError("TOO_MANY", f"Bitta hisobga ko'pi bilan {MAX_PER_ACCOUNT} ta passkey qo'shiladi. "
                                       "Keraksizlarini o'chiring.")
    challenge = await _new_challenge(control, purpose=REGISTER, rp=rp, owner=owner)
    options = generate_registration_options(
        rp_id=rp.rp_id, rp_name=RP_NAME, user_id=owner.handle, user_name=owner.username,
        user_display_name=owner.display_name[:120], challenge=challenge, timeout=TIMEOUT_MS,
        attestation=AttestationConveyancePreference.NONE,
        authenticator_selection=AuthenticatorSelectionCriteria(
            resident_key=ResidentKeyRequirement.REQUIRED, user_verification=UserVerificationRequirement.PREFERRED),
        exclude_credentials=[PublicKeyCredentialDescriptor(id=base64url_to_bytes(c.credential_id),
                                                           transports=_transports(c.transports) or None)
                             for c in mine if c.rp_id == rp.rp_id],
        supported_pub_key_algs=ALGORITHMS)
    return json.loads(options_to_json(options))


def clean_name(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    text = "".join(ch for ch in text if ch.isprintable())
    return text[:NAME_MAX].strip()


def device_label(aaguid: Optional[str], user_agent: str = "") -> str:
    """Qurilma / parol menejeri nomi: avval AAGUID, bo'lmasa brauzer qatoridan taxmin."""
    known = AAGUID_NAMES.get((aaguid or "").lower())
    if known:
        return known
    ua = (user_agent or "").lower()
    platform = ("iPhone" if "iphone" in ua else "iPad" if "ipad" in ua else "Android" if "android" in ua
                else "Windows" if "windows" in ua else "Mac" if "macintosh" in ua or "mac os" in ua
                else "Linux" if "linux" in ua else "")
    browser = ("Edge" if "edg/" in ua else "Opera" if "opr/" in ua else "Firefox" if "firefox" in ua
               else "Chrome" if "chrome" in ua or "crios" in ua else "Safari" if "safari" in ua else "")
    return " · ".join(x for x in (platform, browser) if x) or "Passkey"


async def finish_registration(control: AsyncSession, rp: RelyingParty, owner: Owner, credential: Any, row,
                              name: Any, user_agent: str = "") -> PasskeyCredential:
    """`row` — `take_challenge(purpose=REGISTER)` natijasi (chaqiruvchi uni olib, darhol commit qilgan)."""
    if not owner.matches(row):          # challenge boshqa hisobga berilgan
        raise PasskeyError("CHALLENGE_EXPIRED", "Vaqt tugadi yoki so'rov eskirgan. Qayta urinib ko'ring.")
    try:
        verified = verify_registration_response(
            credential=credential, expected_challenge=base64url_to_bytes(challenge_of(credential)),
            expected_rp_id=rp.rp_id, expected_origin=rp.origin, require_user_verification=True,
            supported_pub_key_algs=ALGORITHMS)
    except InvalidRegistrationResponse as exc:
        text = str(exc)
        _log.info("passkey ro'yxatdan o'tkazish rad etildi (%s:%s:%s): %s", owner.kind, owner.tenant_id,
                  owner.user_id, text)
        if "User verification" in text:
            raise PasskeyError("UV_REQUIRED", "Qurilma sizni tasdiqlamadi (yuz, barmoq izi yoki PIN). Qurilmada ekran "
                                              "qulfini yoqing va qayta urinib ko'ring.")
        raise PasskeyError("INVALID", "Passkey tekshiruvdan o'tmadi. Qayta urinib ko'ring.")
    except WebAuthnException:
        raise PasskeyError("BAD_RESPONSE", "Brauzer javobi noto'g'ri. Qayta urinib ko'ring.")
    cred_id = bytes_to_base64url(verified.credential_id)
    taken = (await control.execute(select(PasskeyCredential.id).where(PasskeyCredential.credential_id == cred_id))).first()
    if taken is not None:
        raise PasskeyError("ALREADY_ADDED", "Bu passkey allaqachon qo'shilgan.", 409)
    count = (await control.execute(select(func.count(PasskeyCredential.id)).where(*_owner_where(owner)))).scalar_one()
    if count >= MAX_PER_ACCOUNT:
        raise PasskeyError("TOO_MANY", f"Bitta hisobga ko'pi bilan {MAX_PER_ACCOUNT} ta passkey qo'shiladi.")
    response = credential.get("response") if isinstance(credential.get("response"), dict) else {}
    transports = [t.value for t in _transports(response.get("transports"))]
    device = device_label(verified.aaguid, user_agent)
    item = PasskeyCredential(
        credential_id=cred_id, public_key=verified.credential_public_key, sign_count=int(verified.sign_count or 0),
        transports=transports or None, aaguid=verified.aaguid, device_type=str(getattr(
            verified.credential_device_type, "value", verified.credential_device_type) or "") or None,
        backed_up=bool(verified.credential_backed_up), rp_id=rp.rp_id,
        owner_kind=owner.kind, tenant_id=owner.tenant_id, user_id=owner.user_id,
        user_handle=bytes_to_base64url(owner.handle), account_created_at=owner.created_at, username=owner.username,
        name=clean_name(name) or device, device=device[:120], created_at=datetime.now())
    control.add(item)
    await control.flush()
    return item


# ---------------------------------------------------------------- kirish

async def login_options(control: AsyncSession, rp: RelyingParty) -> dict:
    challenge = await _new_challenge(control, purpose=LOGIN, rp=rp)
    options = generate_authentication_options(rp_id=rp.rp_id, challenge=challenge, timeout=TIMEOUT_MS,
                                              user_verification=UserVerificationRequirement.REQUIRED)
    return json.loads(options_to_json(options))


async def find_credential(control: AsyncSession, credential: Any) -> Optional[PasskeyCredential]:
    cred_id = (credential.get("rawId") or credential.get("id")) if isinstance(credential, dict) else None
    if not isinstance(cred_id, str) or not cred_id or len(cred_id) > 1400:
        return None
    try:
        cred_id = bytes_to_base64url(base64url_to_bytes(cred_id))
    except Exception:  # noqa: BLE001
        return None
    return (await control.execute(
        select(PasskeyCredential).where(PasskeyCredential.credential_id == cred_id))).scalar_one_or_none()


_GONE = "Bu passkey ulangan hisob endi mavjud emas yoki o'chirilgan. Login va parol bilan kiring."


async def resolve_account(item: PasskeyCredential):
    """Passkey egasi → `login_response` kutadigan natija (`_LoginResult`). Hisob HOZIRGI holati bo'yicha:
    parol bilan kirishdagi tekshiruvlar (kompaniya / filial bloki, markaziy hisob holati) + o'chirilgan / nofaol."""
    from apps.user.di import account_block_reason, control_user_to_user
    from apps.user.models import User, UserType
    from apps.user.routes import _LoginResult

    if item.owner_kind == CONTROL:
        cu = await tenancy.get_control_user_by_id(item.user_id)
        if cu is None or not _same_stamp(cu.created_at, item.account_created_at):
            raise PasskeyError("ACCOUNT_GONE", _GONE, 403)
        if (cu.user_status or "ACTIVE").upper() in CLOSED_STATUSES:
            raise PasskeyError("ACCOUNT_BLOCKED", "Hisobingiz bloklangan. Administrator bilan bog'laning.", 403)
        return _LoginResult(control_user_to_user(cu), None, True)
    if item.owner_kind != TENANT or item.tenant_id is None:
        raise PasskeyError("ACCOUNT_GONE", _GONE, 403)
    tenant = await tenancy.get_tenant(item.tenant_id)
    if tenant is None or tenant.status != "active":
        raise PasskeyError("COMPANY_INACTIVE", "Kompaniya faol emas. Administrator bilan bog'laning.", 403)
    async with tenancy.tenant_session(item.tenant_id) as session:
        user = (await session.execute(select(User).where(User.id == item.user_id, User.deleted_at.is_(None)))).scalar_one_or_none()
        if user is None or not _same_stamp(user.created_at, item.account_created_at):
            raise PasskeyError("ACCOUNT_GONE", _GONE, 403)
        if user.user_type == UserType.SUPERADMIN:
            raise PasskeyError("SUPERADMIN_TENANT", "Bu hisob uchun passkey ishlamaydi — login va parol bilan kiring.", 403)
        status = str(getattr(user.user_status, "value", user.user_status) or "ACTIVE").upper()
        if status in CLOSED_STATUSES:
            raise PasskeyError("ACCOUNT_BLOCKED", "Hisobingiz bloklangan. Administrator bilan bog'laning.", 403)
        blocked = await account_block_reason(user, session, item.tenant_id)
        if blocked:
            raise PasskeyError("ACCOUNT_BLOCKED", blocked, 403)
        return _LoginResult(user, item.tenant_id, False, None)


async def finish_login(control: AsyncSession, rp: RelyingParty, credential: Any) -> tuple[PasskeyCredential, Any]:
    """Kirishni tekshiradi → (passkey, `_LoginResult`). Oldin chaqiruvchi `take_challenge(purpose=LOGIN)` ni
    chaqirib, darhol commit qilgan bo'ladi. Hisoblagich shu yerda yangilanadi, commit — chaqiruvchida."""
    item = await find_credential(control, credential)
    if item is None:
        raise PasskeyError("NOT_REGISTERED", "Bu passkey tizimda topilmadi — u o'chirilgan bo'lishi mumkin. "
                                             "Login va parol bilan kiring.", 404)
    if item.rp_id != rp.rp_id:
        raise PasskeyError("WRONG_DOMAIN", f"Bu passkey {item.rp_id} manzili uchun yaratilgan.", 400)
    handle = (credential.get("response") or {}).get("userHandle") if isinstance(credential.get("response"), dict) else None
    if handle:
        try:
            same = hmac.compare_digest(base64url_to_bytes(handle), base64url_to_bytes(item.user_handle))
        except Exception:  # noqa: BLE001
            same = False
        if not same:
            raise PasskeyError("INVALID", "Passkey tekshiruvdan o'tmadi.", 400)
    old_count = int(item.sign_count or 0)
    try:
        verified = verify_authentication_response(
            credential=credential, expected_challenge=base64url_to_bytes(challenge_of(credential)),
            expected_rp_id=rp.rp_id, expected_origin=rp.origin, credential_public_key=item.public_key,
            credential_current_sign_count=old_count, require_user_verification=True)
    except InvalidAuthenticationResponse as exc:
        text = str(exc)
        if "sign count" in text:
            _log.warning("passkey hisoblagichi kamaydi — nusxa ko'chirilgan autentifikator bo'lishi mumkin "
                         "(passkey #%s, %s:%s:%s): %s", item.id, item.owner_kind, item.tenant_id, item.user_id, text)
            raise PasskeyError("COUNTER_MISMATCH", "Bu passkey xavfsizlik tekshiruvidan o'tmadi. Login va parol bilan "
                                                   "kiring va passkey'ni qayta qo'shing.", 403)
        _log.info("passkey bilan kirish rad etildi (passkey #%s): %s", item.id, text)
        if "User verification" in text:
            raise PasskeyError("UV_REQUIRED", "Qurilma sizni tasdiqlamadi (yuz, barmoq izi yoki PIN).", 403)
        raise PasskeyError("INVALID", "Passkey tekshiruvdan o'tmadi. Qayta urinib ko'ring.", 403)
    except WebAuthnException:
        raise PasskeyError("BAD_RESPONSE", "Brauzer javobi noto'g'ri. Qayta urinib ko'ring.")
    found = await resolve_account(item)
    # Hisoblagich shartli yangilanadi: ikki parallel kirish bitta qiymat bilan o'tib ketmasin
    done = await control.execute(
        update(PasskeyCredential)
        .where(PasskeyCredential.id == item.id, PasskeyCredential.sign_count == old_count)
        .values(sign_count=int(verified.new_sign_count or 0), last_used_at=datetime.now(),
                backed_up=bool(verified.credential_backed_up)))
    if (done.rowcount or 0) != 1:
        raise PasskeyError("COUNTER_MISMATCH", "Bu passkey bir vaqtda ikki joyda ishlatildi. Qayta urinib ko'ring.", 409)
    return item, found


# ---------------------------------------------------------------- boshqarish (faqat o'ziniki)

async def own_credential(control: AsyncSession, owner: Owner, credential_pk: int) -> PasskeyCredential:
    item = (await control.execute(select(PasskeyCredential).where(
        PasskeyCredential.id == credential_pk, *_owner_where(owner)))).scalar_one_or_none()
    if item is None:
        raise PasskeyError("NOT_FOUND", "Passkey topilmadi.", 404)
    return item


async def rename(control: AsyncSession, owner: Owner, credential_pk: int, name: Any) -> PasskeyCredential:
    item = await own_credential(control, owner, credential_pk)
    value = clean_name(name)
    if not value:
        raise PasskeyError("NAME_REQUIRED", "Nom bo'sh bo'lmasin.")
    item.name = value
    return item


async def remove(control: AsyncSession, owner: Owner, credential_pk: int) -> PasskeyCredential:
    item = await own_credential(control, owner, credential_pk)
    await control.delete(item)
    return item


async def forget_account(kind: str, tenant_id: Optional[int], user_id: int) -> int:
    """Hisob o'chirilganda uning passkey'lari ham o'chadi. Kirish baribir rad etilardi (`resolve_account` hisobni
    qayta o'qiydi) — bu faqat tozalik. O'Z sessiyasi va commit'i bilan, hisobni o'chirgan tranzaksiyadan KEYIN
    chaqiriladi; xatosi o'sha amalni buzmaydi (logga yoziladi)."""
    try:
        async with tenancy.control_session() as control:
            cond = [PasskeyCredential.owner_kind == kind, PasskeyCredential.user_id == user_id]
            cond.append(PasskeyCredential.tenant_id.is_(None) if tenant_id is None
                        else PasskeyCredential.tenant_id == tenant_id)
            result = await control.execute(delete(PasskeyCredential).where(*cond))
            await control.commit()
            return int(result.rowcount or 0)
    except Exception as exc:  # noqa: BLE001
        _log.warning("o'chirilgan hisobning passkey'lari tozalanmadi (%s:%s:%s): %s", kind, tenant_id, user_id, exc)
        return 0

