"""Refactor xavfsizligi uchun golden baseline (1-bosqich: xatti-harakatni qo'riqlash).

Katta fayllarni (routes.py, api_docs.py, takrorlangan nasiya handlerlari) bo'lishdan OLDIN joriy tashqi
kontraktlar suratga olinadi:
  * FastAPI routelari — metod, manzil, schema'ga chiqishi, teglari, javob sinfi (URL/route yo'qolmasin);
  * OpenAPI operatsiyalari — har bir endpoint sxemasining hash'i;
  * API hujjatlari katalogi — har bir endpointning tavsifi, parametrlari, tanasi/javobi hash'i;
  * MX Agent API registri — manifest digest va sanoqlari.

Surat `tests/golden/refactor_baseline.json` da saqlanadi. Ataylab o'zgartirishdan keyin yangilash:
    PYTHON_DOTENV_DISABLED=1 uv run python scripts/refresh_refactor_baseline.py
Tekshirish:
    PYTHON_DOTENV_DISABLED=1 uv run python scripts/refresh_refactor_baseline.py --check
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
GOLDEN_PATH = ROOT / "tests" / "golden" / "refactor_baseline.json"


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, default=str, separators=(",", ":"))


def digest(value: Any) -> str:
    return hashlib.sha1(canonical(value).encode("utf-8")).hexdigest()


def build(app) -> dict:
    """Joriy ilovadan refactor baseline suratini yig'adi (deterministik)."""
    from fastapi.routing import APIRoute, Mount

    from apps.ai_chat import api_watch
    from apps.retail_admin import api_docs

    routes: list[dict] = []
    for route in getattr(app, "routes", []) or []:
        if isinstance(route, APIRoute):
            methods = sorted((route.methods or set()) - {"HEAD", "OPTIONS"})
            response_class = getattr(route, "response_class", None)
            routes.append({
                "kind": "api",
                "path": route.path,
                "methods": methods,
                "include_in_schema": bool(route.include_in_schema),
                "tags": sorted(route.tags or []),
                "response_class": getattr(response_class, "__name__", type(response_class).__name__),
            })
        elif isinstance(route, Mount):
            routes.append({"kind": "mount", "path": route.path, "name": route.name})
    routes.sort(key=lambda r: (r["kind"], r["path"], ",".join(r.get("methods") or [])))

    spec = app.openapi()
    openapi_ops: dict[str, str] = {}
    for path, item in (spec.get("paths") or {}).items():
        for method, op in (item or {}).items():
            if method in api_docs.METHOD_ORDER:
                # operationId ba'zi murakkab routerlarda (bridge_onec) ishga tushish tartibiga qarab
                # takrorlanadi — u FastAPI ichki identifikatori, tashqi kontrakt emas; hash'dan chiqaramiz.
                clean = {k: v for k, v in (op or {}).items() if k != "operationId"}
                openapi_ops[f"{method.upper()} {path}"] = digest(clean)

    cat = api_docs.catalog_for(app)
    catalog_ops: dict[str, str] = {}
    for category in cat.by_slug.values():
        for o in category.ops:
            catalog_ops[o.key] = digest({
                "purpose": o.purpose,
                "description_html": o.description_html,
                "params": [[p.name, p.where, p.type, bool(p.required), p.description, list(p.enum)] for p in o.params],
                "body": None if o.body is None else {
                    "content_type": o.body.content_type, "schema_name": o.body.schema_name,
                    "rows": [[r.path, r.type, bool(r.required), r.description] for r in o.body.rows],
                },
                "responses": [[r.status, r.description, r.schema_name,
                               [[x.path, x.type, bool(x.required)] for x in r.rows]] for r in o.responses],
                "secured": bool(o.secured), "deprecated": bool(o.deprecated),
                "tag": o.tag, "hidden": bool(o.hidden),
            })

    man = api_watch.manifest(app)
    return {
        "version": 1,
        "routes": routes,
        "route_count": len(routes),
        "openapi_ops": openapi_ops,
        "catalog_ops": catalog_ops,
        "catalog_counts": {
            "ops": cat.op_count,
            "hidden": cat.hidden_count,
            "categories": len(cat.by_slug),
            "sections": [sec.key for sec in cat.sections],
        },
        "manifest_digest": man.get("digest"),
        "manifest_counts": man.get("counts"),
    }


def write_snapshot(app) -> dict:
    snap = build(app)
    GOLDEN_PATH.parent.mkdir(parents=True, exist_ok=True)
    GOLDEN_PATH.write_text(json.dumps(snap, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return snap


def load_snapshot() -> dict | None:
    try:
        return json.loads(GOLDEN_PATH.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def map_difference(old: dict[str, str], new: dict[str, str], *, label: str) -> list[str]:
    """Ikki hash xaritasi orasidagi qisqa, o'qiladigan farq ro'yxati."""
    out: list[str] = []
    for key in sorted(set(new) - set(old)):
        out.append(f"+ {label}: {key}")
    for key in sorted(set(old) - set(new)):
        out.append(f"- {label}: {key}")
    changed = sorted(k for k in set(old) & set(new) if old[k] != new[k])
    for key in changed[:50]:
        out.append(f"~ {label}: {key}")
    if len(changed) > 50:
        out.append(f"… yana {len(changed) - 50} ta o'zgargan {label}")
    return out


def snapshot_differences(old: dict, new: dict) -> list[str]:
    """Test xabari uchun barcha kontrakt farqlari (birinchi navbatda muhimlari)."""
    out: list[str] = []
    old_routes, new_routes = old.get("routes") or [], new.get("routes") or []
    if old_routes != new_routes:
        old_set = {canonical(r): r for r in old_routes}
        new_set = {canonical(r): r for r in new_routes}
        for key in sorted(set(new_set) - set(old_set))[:30]:
            out.append("+ route: " + json.dumps(new_set[key], ensure_ascii=False))
        for key in sorted(set(old_set) - set(new_set))[:30]:
            out.append("- route: " + json.dumps(old_set[key], ensure_ascii=False))
    out.extend(map_difference(old.get("openapi_ops") or {}, new.get("openapi_ops") or {}, label="OpenAPI"))
    out.extend(map_difference(old.get("catalog_ops") or {}, new.get("catalog_ops") or {}, label="API hujjati"))
    if old.get("catalog_counts") != new.get("catalog_counts"):
        out.append(f"~ katalog sanoqlari: {old.get('catalog_counts')} → {new.get('catalog_counts')}")
    if old.get("manifest_digest") != new.get("manifest_digest"):
        out.append("~ MX Agent API manifest digest o'zgardi")
    if old.get("manifest_counts") != new.get("manifest_counts"):
        out.append(f"~ manifest sanoqlari: {old.get('manifest_counts')} → {new.get('manifest_counts')}")
    return out
