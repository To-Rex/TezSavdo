"""Diagrammalar: yordamchi `show_chart` vositasi bilan javobga diagramma qo'shadi.

Model faqat TAYYOR sonlarni beradi (avval `run_sql` bilan o'qigan natijasidan) — bu yerda ular tekshiriladi va
tartibga keltiriladi; chizish sahifada (`templates/retail_admin/ai.html`, SVG). Turlar ma'lumotning vazifasiga qarab:

  * `bar`    — toifalarni solishtirish (gorizontal ustunlar, eng kattasi tepada bo'lishi uchun tartiblab bering);
  * `column` — vaqt bo'yicha yoki tartibli toifalar (vertikal ustunlar), 1–4 qator;
  * `line`   — vaqt bo'yicha o'zgarish (chiziq), 1–6 qator;
  * `share`  — bir butunning ulushlari (bo'lingan tasma; doira diagramma o'rnida), ko'pi bilan 8 bo'lak.

Bitta o'q: o'lchov birligi har xil qatorlar bitta diagrammaga sig'maydi — ikkita diagramma chiziladi.
"""
from __future__ import annotations

import math
from typing import Any

TYPES = ("bar", "column", "line", "share")
MAX_POINTS = {"bar": 30, "column": 40, "line": 120, "share": 8}
MAX_SERIES = {"bar": 1, "column": 4, "line": 6, "share": 1}

TOOL_DESCRIPTION = (
    "Javobga diagramma qo'shish. Sonlarni avval run_sql bilan oling — bu vosita faqat chizadi. type: bar — toifalarni solishtirish "
    "(masalan eng ko'p sotilgan tovarlar; kattadan kichikka tartiblang, ko'pi bilan 30 ta); column — kunlar/oylar bo'yicha ustunlar "
    "(1–4 qator); line — vaqt bo'yicha o'zgarish (1–6 qator); share — bir butunning ulushlari (ko'pi bilan 8 bo'lak, qolganini "
    "«Boshqa» ga qo'shing). labels — X o'qi / toifa nomlari; series — [{name, values}] (values uzunligi labels bilan teng). "
    "Bitta diagrammada bitta o'lchov birligi bo'lsin (so'm bilan dona aralashmasin). unit — birlik (so'm, dona, %…). "
    "Diagrammadan keyin javobda asosiy xulosani so'z bilan ham yozing.")

TOOL_PARAMETERS = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": list(TYPES)},
        "title": {"type": "string"},
        "labels": {"type": "array", "items": {"type": "string"}},
        "series": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "values": {"type": "array", "items": {"type": "number"}}}, "required": ["name", "values"]}},
        "unit": {"type": "string"},
    },
    "required": ["type", "title", "labels", "series"],
}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        out = float(value)
    else:
        try:
            out = float(str(value).replace(" ", "").replace(" ", "").replace(",", "."))
        except ValueError:
            return None
    return out if math.isfinite(out) else None


def normalize(args: Any) -> tuple[dict | None, str]:
    """Model bergan argumentlar → tekshirilgan diagramma tavsifi. (tavsif, xato)."""
    args = args if isinstance(args, dict) else {}
    kind = str(args.get("type") or "").strip().lower()
    if kind == "pie":
        kind = "share"
    if kind not in TYPES:
        return None, "type noto'g'ri: bar, column, line yoki share bo'lishi kerak"
    labels = args.get("labels")
    if not isinstance(labels, list) or not labels:
        return None, "labels — bo'sh bo'lmagan ro'yxat bo'lishi kerak"
    labels = [str(x if x is not None else "")[:60] for x in labels]
    if len(labels) > MAX_POINTS[kind]:
        return None, (f"Juda ko'p nuqta ({len(labels)}): «{kind}» uchun ko'pi bilan {MAX_POINTS[kind]} ta. Ma'lumotni yig'ing "
                      "(TOP-N, hafta / oy bo'yicha) yoki boshqa tur tanlang.")
    raw_series = args.get("series")
    if not isinstance(raw_series, list) or not raw_series:
        return None, "series — [{name, values}] ko'rinishidagi ro'yxat bo'lishi kerak"
    if len(raw_series) > MAX_SERIES[kind]:
        return None, f"«{kind}» diagrammasida ko'pi bilan {MAX_SERIES[kind]} ta qator bo'ladi — qatorlarni kamaytiring yoki ikkita diagramma chizing"
    series = []
    for n, item in enumerate(raw_series):
        if not isinstance(item, dict) or not isinstance(item.get("values"), list):
            return None, f"series[{n}] — {{name, values}} bo'lishi kerak"
        if len(item["values"]) != len(labels):
            return None, f"series[{n}].values uzunligi ({len(item['values'])}) labels uzunligiga ({len(labels)}) teng emas"
        values = [_number(v) for v in item["values"]]
        if kind != "line" and any(v is None for v in values):
            return None, f"series[{n}].values ichida son bo'lmagan qiymat bor"
        if all(v is None for v in values):
            return None, f"series[{n}] bo'sh"
        if kind == "share" and any(v < 0 for v in values):
            return None, "share diagrammasida manfiy qiymat bo'lmaydi"
        series.append({"name": str(item.get("name") or f"Qator {n + 1}")[:60], "values": values})
    if kind == "share" and sum(series[0]["values"]) <= 0:
        return None, "share diagrammasida yig'indi noldan katta bo'lishi kerak"
    return {"type": kind, "title": str(args.get("title") or "Diagramma").strip()[:140] or "Diagramma", "labels": labels,
            "series": series, "unit": str(args.get("unit") or "").strip()[:20]}, ""


def table(spec: dict) -> tuple[list[str], list[list]]:
    """Diagramma ma'lumoti jadval ko'rinishida (Excel eksporti uchun): (sarlavha, qatorlar)."""
    unit = f" ({spec['unit']})" if spec.get("unit") else ""
    header = ["Nomi"] + [s["name"] + unit for s in spec["series"]]
    rows = [[label] + [s["values"][i] for s in spec["series"]] for i, label in enumerate(spec["labels"])]
    return header, rows
