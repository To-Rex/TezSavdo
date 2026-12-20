"""API bilimi — reaktiv registr: AI har o'zgarishdan xabardor bo'lsin.

Nima uchun: MX Agent API haqida to'g'ri javob berishi uchun API xaritasi va hujjatlar joriy kod bilan bir xil
bo'lishi kerak. Ilgari xarita jarayon boshida bir marta yig'ilib, qotib qolardi; hujjat (`api_docs_1c.py`,
`docs/*.md`) qo'lda yangilanardi. Endi:

  * `manifest(app)` — ilovaning HAMMA API endpointlari (OpenAPI + OpenAPI dan yashirilgan JSON/ichki routelar),
    barcha 1C `entity_type` hujjatlari, qo'llanmalar va qoidalardan iborat deterministik surat (digest bilan);
  * `diff(eski, yangi)` — endpoint qo'shilgan/o'chgan/o'zgargani, 1C turida kalit/usul o'zgargani va qo'llanma
    yangilanganini aniq ko'rsatadi;
  * `report(app)` — joriy suratni `docs/API_REGISTRY.json` (oxirgi ma'lum baza) va jarayon davomida kuzatilgan
    o'zgarishlar bilan solishtiradi, hujjat to'liqligini tekshiradi (`health`);
  * `changes_text(app)` — system matniga qo'shiladigan qisqa ogohlantirish (faqat o'zgarish yoki kamchilik bo'lsa).

Kesh reaktiv: `api_docs.catalog_for` route/docstring o'zgarishini, `knowledge.api_map` surat digestini,
`api_docs.render_guide` fayl mtime'ini kuzatadi — deploy yoki jarayonni qayta ishga tushirmasdan ham yangilanadi.
`docs/API_REGISTRY.json` ni yangilash uchun: `uv run python scripts/sync_api_registry.py` (yangi API ataylab
qo'shilgach, bazani yangilash uchun; yangilanmaguncha AI o'zgarishni o'zi ko'rib turadi).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BASELINE_PATH = ROOT / "docs" / "API_REGISTRY.json"

# Jarayon xotirasidagi holat: app id → oxirgi surat; jarayonda aniqlangan o'zgarishlar jurnali; baza fayli keshi.
_LAST: dict[int, dict] = {}
_JOURNAL: list[dict] = []
_BASELINE_CACHE: dict[str, Any] = {"sig": None, "manifest": None}
_MANIFEST_CACHE: dict[int, tuple[tuple, dict]] = {}
_JOURNAL_LIMIT = 25


def _h(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def _one(value: str, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _guides_sig(apidocs) -> tuple:
    items = []
    for slug, file in apidocs.GUIDES:
        p = apidocs.DOCS_DIR / file
        try:
            st = p.stat()
            items.append((slug, file, st.st_mtime_ns, st.st_size))
        except OSError:
            items.append((slug, file, 0, -1))
    return tuple(items)


def manifest(app) -> dict:
    """Joriy API bilimining deterministik surati (faylga saqlash va solishtirish uchun). Kesh: katalog
    imzosi va qo'llanmalar holati o'zgarmaguncha qayta yig'ilmaydi."""
    from apps.retail_admin import api_docs as apidocs
    from apps.retail_admin import api_docs_1c as docs_1c

    cat = apidocs.catalog_for(app)
    cache_key = (cat.signature, docs_1c.fingerprint(), _guides_sig(apidocs))
    cached = _MANIFEST_CACHE.get(id(app))
    if cached and cached[0] == cache_key:
        return cached[1]
    ops: dict[str, dict] = {}
    for category in cat.by_slug.values():
        for o in category.ops:
            details = {
                "purpose": _one(o.purpose, 400),
                "desc": hashlib.sha1((o.description_html or "").encode("utf-8")).hexdigest(),
                "params": [[p.name, p.where, p.type, bool(p.required), _one(p.description, 200)] for p in o.params],
                "body": [[r.path, r.type, bool(r.required)] for r in (o.body.rows if o.body else [])],
                "responses": {str(r.status): [[x.path, x.type, bool(x.required)] for x in r.rows] for r in o.responses},
                "secured": bool(o.secured), "deprecated": bool(o.deprecated), "hidden": bool(o.hidden),
                "entities": [e.code for e in o.entities],
            }
            ops[o.key] = {
                "purpose": _one(o.purpose, 180), "category": category.slug,
                "hidden": bool(o.hidden), "digest": _h(details),
            }
    entities: dict[str, dict] = {}
    for e in docs_1c.ENTITIES:
        details = {
            "title": e.title, "purpose": e.purpose, "methods": e.methods,
            "keys": [(k.name, k.required, k.desc) for k in e.keys],
            "example": e.example, "patch": e.patch_example, "delete": e.delete_example,
            "notes": e.notes, "response": e.response,
            "examples": [(x.title, x.note, x.body, x.result) for x in e.examples],
        }
        entities[e.code] = {
            "title": e.title, "purpose": _one(e.purpose, 180), "methods": e.method_list,
            "keys": [k.name for k in e.keys], "digest": _h(details),
        }
    guides: dict[str, dict] = {}
    for slug, file in apidocs.GUIDES:
        p = apidocs.DOCS_DIR / file
        if p.exists():
            try:
                data = p.read_bytes()
            except OSError:
                data = b""
            guides[slug] = {"file": file, "title": apidocs._guide_title(p),
                            "digest": hashlib.sha1(data).hexdigest(), "chars": len(data)}
        else:
            guides[slug] = {"file": file, "title": "", "digest": "MISSING", "chars": 0}
    one_c = {
        "rules": docs_1c.RULES, "methods": docs_1c.METHOD_ENTITIES, "order": docs_1c.ORDER,
        "response_keys": [[k, v] for k, v in docs_1c.RESPONSE_KEYS], "intro": docs_1c.METHOD_INTRO,
    }
    body = {"version": 1, "ops": ops, "entities": entities, "guides": guides, "one_c": one_c}
    body["digest"] = _h(body)
    body["counts"] = {
        "ops": len(ops), "hidden": sum(1 for v in ops.values() if v.get("hidden")),
        "entities": len(entities), "guides": len(guides),
    }
    _MANIFEST_CACHE.clear()
    _MANIFEST_CACHE[id(app)] = (cache_key, body)
    return body


def diff(old: dict | None, new: dict | None) -> dict:
    """Ikki surat orasidagi farq (qo'shilgan/o'chgan/o'zgargan endpoint, 1C turi, qo'llanma, qoidalar)."""
    out: dict[str, Any] = {
        "equal": True,
        "ops_added": [], "ops_removed": [], "ops_changed": [],
        "entities_added": [], "entities_removed": [], "entities_changed": [],
        "guides_added": [], "guides_removed": [], "guides_changed": [],
        "meta_changed": [],
    }
    old = old or {}
    new = new or {}
    o_ops, n_ops = old.get("ops") or {}, new.get("ops") or {}
    for key in sorted(set(n_ops) - set(o_ops)):
        out["ops_added"].append({"key": key, "purpose": n_ops[key].get("purpose", ""),
                                 "hidden": bool(n_ops[key].get("hidden"))})
    for key in sorted(set(o_ops) - set(n_ops)):
        out["ops_removed"].append({"key": key, "purpose": o_ops[key].get("purpose", "")})
    for key in sorted(set(o_ops) & set(n_ops)):
        a, b = o_ops[key], n_ops[key]
        if a.get("digest") != b.get("digest") or a.get("category") != b.get("category"):
            why = []
            if a.get("purpose") != b.get("purpose"):
                why.append("vazifasi")
            if a.get("category") != b.get("category"):
                why.append("bo'limi")
            if not why:
                why.append("parametr/tana/javob")
            out["ops_changed"].append({"key": key, "why": ", ".join(why), "purpose": b.get("purpose", "")})
    o_ent, n_ent = old.get("entities") or {}, new.get("entities") or {}
    for code in sorted(set(n_ent) - set(o_ent)):
        out["entities_added"].append({"code": code, "title": n_ent[code].get("title", ""),
                                      "methods": n_ent[code].get("methods", [])})
    for code in sorted(set(o_ent) - set(n_ent)):
        out["entities_removed"].append({"code": code, "title": o_ent[code].get("title", "")})
    for code in sorted(set(o_ent) & set(n_ent)):
        a, b = o_ent[code], n_ent[code]
        keys_added = [k for k in b.get("keys", []) if k not in a.get("keys", [])]
        keys_removed = [k for k in a.get("keys", []) if k not in b.get("keys", [])]
        methods_changed = a.get("methods") != b.get("methods")
        other = a.get("digest") != b.get("digest") and not keys_added and not keys_removed and not methods_changed
        if keys_added or keys_removed or methods_changed or a.get("title") != b.get("title") or other:
            out["entities_changed"].append({
                "code": code, "title": b.get("title", ""), "keys_added": keys_added,
                "keys_removed": keys_removed,
                "methods_old": a.get("methods", []), "methods_new": b.get("methods", []),
                "details": other or bool(keys_added or keys_removed),
            })
    o_g, n_g = old.get("guides") or {}, new.get("guides") or {}
    for slug in sorted(set(n_g) - set(o_g)):
        out["guides_added"].append({"slug": slug, "title": n_g[slug].get("title", ""), "file": n_g[slug].get("file", "")})
    for slug in sorted(set(o_g) - set(n_g)):
        out["guides_removed"].append({"slug": slug, "title": o_g[slug].get("title", "")})
    for slug in sorted(set(o_g) & set(n_g)):
        if o_g[slug].get("digest") != n_g[slug].get("digest") or o_g[slug].get("title") != n_g[slug].get("title"):
            out["guides_changed"].append({"slug": slug, "title": n_g[slug].get("title", ""),
                                          "file": n_g[slug].get("file", ""),
                                          "missing": n_g[slug].get("digest") == "MISSING"})
    if (old.get("one_c") or {}) != (new.get("one_c") or {}):
        out["meta_changed"].append("1C qoidalari / usullar ro'yxati")
    out["equal"] = not any(out[k] for k in ("ops_added", "ops_removed", "ops_changed", "entities_added",
                                            "entities_removed", "entities_changed", "guides_added",
                                            "guides_removed", "guides_changed", "meta_changed"))
    return out


def format_diff(d: dict | None, limit: int = 25, max_chars: int = 2400) -> str:
    """Farqni AI o'qiydigan qisqa matnga aylantiradi."""
    if not d or d.get("equal"):
        return ""
    lines: list[str] = []
    for item in d.get("ops_added", [])[:limit]:
        lines.append(f"+ yangi API: {item['key']} — {item.get('purpose', '')}"[:220])
    for item in d.get("ops_removed", [])[:limit]:
        lines.append(f"- olib tashlangan API: {item['key']} — {item.get('purpose', '')}"[:220])
    for item in d.get("ops_changed", [])[:limit]:
        lines.append(f"~ o'zgargan API: {item['key']} — {item.get('why', '')}: {item.get('purpose', '')}"[:220])
    for item in d.get("entities_added", [])[:limit]:
        lines.append(f"+ yangi 1C turi: {item['code']} — {item.get('title', '')} [{', '.join(item.get('methods', []))}]")
    for item in d.get("entities_removed", [])[:limit]:
        lines.append(f"- olib tashlangan 1C turi: {item['code']} — {item.get('title', '')}")
    for item in d.get("entities_changed", [])[:limit]:
        bits = []
        if item.get("keys_added"):
            bits.append("kalit qo'shildi: " + ", ".join(item["keys_added"]))
        if item.get("keys_removed"):
            bits.append("kalit olib tashlandi: " + ", ".join(item["keys_removed"]))
        if item.get("methods_old") != item.get("methods_new"):
            bits.append(f"usullar {item.get('methods_old')} → {item.get('methods_new')}")
        if item.get("details") and not (item.get("keys_added") or item.get("keys_removed")):
            bits.append("tavsif/misol o'zgardi")
        lines.append(f"~ 1C {item['code']} ({item.get('title', '')}): " + "; ".join(bits or ["o'zgardi"]))
    for item in d.get("guides_added", [])[:limit]:
        lines.append(f"+ yangi qo'llanma: {item['slug']} — {item.get('title', '')} ({item.get('file', '')})")
    for item in d.get("guides_removed", [])[:limit]:
        lines.append(f"- olib tashlangan qo'llanma: {item['slug']}")
    for item in d.get("guides_changed", [])[:limit]:
        status = " (fayl yo'q!)" if item.get("missing") else ""
        lines.append(f"~ qo'llanma yangilandi: {item.get('file') or item['slug']} — {item.get('title', '')}{status}")
    for item in d.get("meta_changed", [])[:limit]:
        lines.append(f"~ 1C umumiy qoidalari yangilandi: {item}")
    text = "\n".join(lines)
    if len(text) > max_chars:
        cut = text.rfind("\n", 0, max_chars)
        text = text[: cut if cut > 0 else max_chars].rstrip() + "\n… (to'liq: api_changes())"
    return text


def _load_baseline() -> dict | None:
    path = BASELINE_PATH
    try:
        st = path.stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return None
    if _BASELINE_CACHE.get("sig") == sig:
        return _BASELINE_CACHE.get("manifest")
    try:
        data = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None
    _BASELINE_CACHE.update(sig=sig, manifest=data)
    return data


def save_baseline(app) -> dict:
    """`docs/API_REGISTRY.json` ni joriy holatga yangilaydi (skript yoki test uchun)."""
    cur = manifest(app)
    path = BASELINE_PATH
    path.write_text(json.dumps(cur, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    try:
        st = path.stat()
        _BASELINE_CACHE.update(sig=(st.st_mtime_ns, st.st_size), manifest=cur)
    except OSError:
        pass
    return cur


def observe(app) -> tuple[dict, dict | None]:
    """Suratni oladi; shu jarayonda oldingi suratdan farq bo'lsa jurnalga yozadi (reaktiv)."""
    cur = manifest(app)
    key = id(app)
    prev = _LAST.get(key)
    _LAST[key] = cur
    if prev is None or prev.get("digest") == cur.get("digest"):
        return cur, None
    d = diff(prev, cur)
    if not d["equal"]:
        _JOURNAL.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), "diff": d})
        del _JOURNAL[:-_JOURNAL_LIMIT]
        return cur, d
    return cur, None


def health(app, cur: dict | None = None) -> dict:
    """Hujjat to'liqligi: OpenAPI + yashirin API + 1C turlari + qo'llanmalar joriy kodga mosmi."""
    from fastapi.routing import APIRoute

    from apps.retail_admin import api_docs as apidocs
    from apps.retail_admin import api_docs_1c as docs_1c

    gaps: list[str] = []
    cat = apidocs.catalog_for(app)
    cat_ops = {(o.method.upper(), o.path) for c in cat.by_slug.values() for o in c.ops}
    spec = app.openapi()
    openapi_ops = {(m.upper(), p) for p, item in (spec.get("paths") or {}).items()
                   for m in item if m in apidocs.METHOD_ORDER}
    for m, p in sorted(openapi_ops - cat_ops):
        gaps.append(f"OpenAPI endpoint katalogda yo'q: {m} {p}")
    hidden_ops = {(m, p) for m, p, _r in apidocs._hidden_routes(app)}
    for m, p in sorted(hidden_ops - cat_ops):
        gaps.append(f"Yopiq API endpoint katalogda yo'q: {m} {p}")
    for c in cat.by_slug.values():
        for o in c.ops:
            if not (o.purpose or "").strip():
                gaps.append(f"{o.method} {o.path}: vazifa bo'sh")
    gaps.extend(docs_1c.audit())
    cur = cur or manifest(app)
    for slug, info in (cur.get("guides") or {}).items():
        if info.get("digest") == "MISSING":
            gaps.append(f"Qo'llanma fayli yo'q: {info.get('file') or slug}")
    return {"ok": not gaps, "gaps": gaps, "ops": len(cat_ops), "openapi": len(openapi_ops),
            "hidden": len(hidden_ops), "entities": len(docs_1c.ENTITIES), "guides": len(cur.get("guides") or {})}


def report(app) -> dict:
    """AI uchun to'liq hisobot: joriy surat, baza bilan farq, jarayon jurnali, to'liqlik tekshiruvi."""
    cur, runtime = observe(app)
    base = _load_baseline()
    since_baseline = diff(base, cur) if base and base.get("digest") != cur.get("digest") else None
    return {
        "digest": cur.get("digest"), "counts": cur.get("counts"), "since_baseline": since_baseline,
        "runtime": list(_JOURNAL), "health": health(app, cur), "baseline": str(BASELINE_PATH.name),
    }


def changes_text(app=None, max_chars: int = 2600) -> str:
    """System matniga qo'shiladigan reaktiv ogohlantirish. O'zgarish/kamchilik bo'lmasa — bo'sh matn
    (provayder keshi buzilmaydi)."""
    if app is None:
        return ""
    try:
        rep = report(app)
    except Exception:  # noqa: BLE001 — API registri yig'ilmasa suhbat baribir ishlasin
        return ""
    parts: list[str] = []
    base = rep.get("since_baseline")
    if base and not base.get("equal"):
        parts.append("API O'ZGARISHLARI (kod oxirgi API_REGISTRY.json bazasidan keyin o'zgargan — AI buni biladi):\n"
                     + format_diff(base))
    rt = rep.get("runtime") or []
    if rt:
        lines = []
        for entry in rt[-3:]:
            text = format_diff(entry.get("diff"), limit=10, max_chars=700)
            if text:
                lines.append(f"[{entry.get('at')}]\n{text}")
        if lines:
            parts.append("JARAYONDA ANIQLANGAN API O'ZGARISHLARI (reaktiv):\n" + "\n".join(lines))
    gaps = (rep.get("health") or {}).get("gaps") or []
    if gaps:
        parts.append("API HUJJAT KAMCHILIKLARI (to'ldirilishi kerak):\n" + "\n".join("- " + g for g in gaps[:20]))
    text = "\n\n".join(parts)
    if len(text) > max_chars:
        cut = text.rfind("\n", 0, max_chars)
        text = text[: cut if cut > 0 else max_chars].rstrip() + "\n… (to'liq: api_changes vositasi)"
    return text


def reset_state(app=None) -> None:
    """Testlar/administrator uchun jarayon holatini tozalash."""
    if app is None:
        _LAST.clear()
        _JOURNAL.clear()
        _MANIFEST_CACHE.clear()
        _BASELINE_CACHE.update(sig=None, manifest=None)
    else:
        _LAST.pop(id(app), None)
        _MANIFEST_CACHE.pop(id(app), None)
