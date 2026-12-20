"""Kompaniya faoliyat turi: magazin/supermarket (standart), oshxona, fitnes yoki kiyim-kechak.

Bitta ma'lumot modeli, bitta API — tur faqat **ko'rinish va atamalarni**
almashtiradi: admin panelda oshxona ekani ko'rinib turadi (belgi, rang,
"Taomlar (menyu)" kabi yorliqlar), kassa va mijoz ilovasi `business_type`
kalitiga qarab o'z rejimini tanlaydi. Magazin uchun hech narsa o'zgarmaydi.

Qiymat ikki joyda: tenant bazasi `companies.business_type` (manba) va
markaziy `tenants.business_type` (ko'zgu — admin panel, mobil `/me`,
veb-kabinet tenant bazasiga so'rov yubormasdan bilishi uchun).
"""
from __future__ import annotations

RETAIL = "RETAIL"
KITCHEN = "KITCHEN"
FITNESS = "FITNESS"
# Kiyim-kechak — ALOHIDA yo'nalish (admin panelda o'z rangi/belgisi bilan ajraladi), lekin ichki
# mantiq (katalog, kassa, ombor, 1C, hisobotlar) to'liq RETAIL bilan bir xil ishlaydi.
CLOTHING = "CLOTHING"
# Tashqi savdo / distribyutorlik — alohida xodim paneli (`/trade`), 1C bilan gibrid.
DISTRIBUTION = "DISTRIBUTION"
# Nasiya savdo — magazin kabi sotadi, ammo muddatli to'lov (nasiya) va foiz tariflari bor;
# Tashqi savdo paneli (`/trade`) va 1C integratsiyasi ham ochiladi.
NASIYASAVDA = "NASIYASAVDA"

BUSINESS_TYPES: dict[str, str] = {
    RETAIL: "Magazin / supermarket",
    KITCHEN: "Oshxona",
    FITNESS: "Fitnes zal",
    CLOTHING: "Kiyim-kechak",
    DISTRIBUTION: "Distribution 1C",
    NASIYASAVDA: "Nasiya savdo",
}

# Admin panel bo'lim yorliqlari — oshxonada o'zgaradiganlari (qolganlari SECTIONS'dan)
KITCHEN_SECTION_LABELS: dict[str, str] = {
    "products": "Taomlar (menyu)",
    "catalog": "Menyu bo'limlari · Brend",
    "sales": "Savdo (buyurtmalar)",
    "customer-orders": "Onlayn buyurtmalar",
    "warehouses": "Ombor (masalliqlar)",
    "stations": "Kassa nuqtalari",
}

# Fitnes zal: bo'lim yorliqlari (o'zgaradiganlari)
FITNESS_SECTION_LABELS: dict[str, str] = {
    "products": "Tovarlar",
    "catalog": "Kategoriya · Brend",
    "sales": "Sotuvlar",
    "customers": "A'zolar",
    "cashboxes": "Kassalar (smena)",
    "warehouses": "Ombor",
}

# Fitnes zalda STANDART YOPIQ admin panel bo'limlari (egasining qarori 2026-12-02).
# Magazin/oziq-ovqat uchun kerak, fitnes zalda ishlatilmaydi — navbatda ham, manzil bo'yicha ham yopiq.
# QO'LDA OCHISH saqlanadi: foydalanuvchi sahifasida bo'lim «Ochiq» qilinsa (`users.admin_sections`
# qiymati `on`) — shu odamga ko'rinadi (rollar va mavjud cheklashlar avvalgidek ishlaydi).
FITNESS_HIDDEN: frozenset[str] = frozenset({
    "promotions",        # aksiyalar — abonement bilan ishlatilmaydi
    "banners",           # mijoz ilovasi bannerlari
    "cashback",          # keshbek qoidalari
    "customer-orders",   # mobil buyurtmalar (yetkazish)
    "delivery-reports",  # kuryer fotohisobotlari
    "cart-removals",     # savatdan o'chirilganlar
    "stations",          # sotuv nuqtalari
    "currency",          # valyuta kurslari
    "customer-payments", # mijoz to'lovlari ro'yxati (qarz — kartochkada)
    "debt-due",          # qarz muddatlari sahifasi (fitnesda abonement qarzi)
    "analysis",          # qoldiq analizi (ombor hisoboti magazinniki)
})

# Sahifa matnlari — sarlavha va KPI'lar
_TERMS: dict[str, dict[str, str]] = {
    RETAIL: {
        "products": "Tovarlar", "product": "Tovar", "product_card": "Tovar kartasi",
        "active_products": "Aktiv tovarlar", "catalog": "Kategoriya va Brendlar",
        "sales": "Sotuvlar", "sale": "Sotuv", "warehouses": "Omborlar",
        "customers": "Mijozlar", "catalog_btn": "Katalog",
    },
    KITCHEN: {
        "products": "Taomlar (menyu)", "product": "Taom", "product_card": "Taom kartasi",
        "active_products": "Menyudagi taomlar", "catalog": "Menyu bo'limlari va Brendlar",
        "sales": "Savdo (buyurtmalar)", "sale": "Buyurtma", "warehouses": "Ombor (masalliqlar)",
        "customers": "Mijozlar", "catalog_btn": "Menyu",
    },
    FITNESS: {
        "products": "Tovarlar", "product": "Tovar", "product_card": "Tovar kartasi",
        "active_products": "Aktiv tovarlar", "catalog": "Kategoriya va Brendlar",
        "sales": "Sotuvlar", "sale": "Sotuv", "warehouses": "Ombor",
        "customers": "A'zolar", "catalog_btn": "Katalog",
    },
}
# Kiyim-kechak — nusxa: magazin atamalari (keyingi o'zgarishlar RETAIL ga ta'sir qilmasin)
_TERMS[CLOTHING] = dict(_TERMS[RETAIL])
# Tashqi savdo — magazin atamalari asosida, panelda o'z bo'limlari bor
_TERMS[DISTRIBUTION] = dict(_TERMS[RETAIL])
# Nasiya savdo — magazin atamalari (barcha do'kon funksiyalari 100% saqlanadi)
_TERMS[NASIYASAVDA] = dict(_TERMS[RETAIL])


def normalize(value: str | None) -> str:
    """Noma'lum/bo'sh qiymat — RETAIL (mavjud kompaniyalar, eski bazalar)."""
    v = (value or "").strip().upper()
    return v if v in BUSINESS_TYPES else RETAIL


def business_context(tenant_or_company) -> dict:
    """Shablon konteksti: `biz.type`, `biz.is_kitchen`, `biz.label`, `biz.brand`,
    `biz.t` (atamalar), `biz.sections` (bo'lim yorliqlari ustidan yozish)."""
    btype = normalize(getattr(tenant_or_company, "business_type", None))
    kitchen = btype == KITCHEN
    fitness = btype == FITNESS
    clothing = btype == CLOTHING
    distribution = btype == DISTRIBUTION
    nasiya = btype == NASIYASAVDA
    return {
        "type": btype,
        "is_kitchen": kitchen,
        "is_fitness": fitness,
        "is_clothing": clothing,
        "is_distribution": distribution,
        "is_nasiya": nasiya,
        "label": BUSINESS_TYPES[btype],
        "brand": "Oshxona" if kitchen else ("Fitnes" if fitness else (
            "Kiyim-kechak" if clothing else ("Distribution 1C" if distribution else (
                "Nasiya savdo" if nasiya else "Retail")))),
        "t": _TERMS[btype],
        "sections": FITNESS_SECTION_LABELS if fitness else (KITCHEN_SECTION_LABELS if kitchen else {}),
        # Shu turda STANDART yopiq bo'limlar (magazin/kiyim-kechakda bo'sh — hech narsa yashirilmaydi)
        "hidden": FITNESS_HIDDEN if fitness else frozenset(),
    }


def hidden_sections(tenant_or_company) -> frozenset[str]:
    """Joriy turda standart yopiq bo'limlar (bo'sh to'plam — hammasi ochiq)."""
    return business_context(tenant_or_company)["hidden"]
