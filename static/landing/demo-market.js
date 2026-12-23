/* TezSavdo 3D Virtual Demo Market — First-Person Walkthrough, Carried 3D Basket,
 * 3D Product Hand-Inspection, Fullscreen Arena & Live POS / E-POS / Sync Flow (120+ FPS).
 * Self-hosted Three.js (/static/vendor/three.module.min.js), zero external requests, zero DB load.
 */
(function () {
  "use strict";

  var PRODUCTS = [
    {
      id: "milk",
      zone: "chiller",
      shape: "carton",
      code: "4780001001013",
      ikpu: "02201001001000000",
      price: 14500,
      oldPrice: 0,
      stock: 28,
      unit: "pcs",
      qtyStep: 1,
      color: "#0ea5e9",
      accent: "#e0f2fe",
      capColor: "#0284c7",
      brand: "MUSAFFO",
      badge: "1.0 L",
      pos: [-4.52, 1.82, -1.75],
      names: { uz: "Tabiiy sut 3.2% 1L", ru: "Молоко натуральное 3.2% 1л", en: "Natural Milk 3.2% 1L" }
    },
    {
      id: "kefir",
      zone: "chiller",
      shape: "bottle",
      code: "4780001001044",
      ikpu: "02202001002000000",
      price: 13000,
      oldPrice: 0,
      stock: 22,
      unit: "pcs",
      qtyStep: 1,
      color: "#10b981",
      accent: "#ecfdf5",
      capColor: "#047857",
      brand: "BIO KEFIR",
      badge: "900 ml",
      pos: [-4.52, 1.82, -0.35],
      names: { uz: "Bio-kefir 2.5% 900ml", ru: "Био-кефир 2.5% 900мл", en: "Bio Kefir 2.5% 900ml" }
    },
    {
      id: "juice",
      zone: "chiller",
      shape: "glassBottle",
      code: "4780001001099",
      ikpu: "02009001001000000",
      price: 19500,
      oldPrice: 23000,
      stock: 18,
      unit: "pcs",
      qtyStep: 1,
      color: "#be123c",
      accent: "#ffe4e6",
      capColor: "#d97706",
      brand: "ANOR PREMIUM",
      badge: "-15%",
      pos: [-4.52, 1.42, -1.75],
      names: { uz: "Anor sharbati 1L", ru: "Гранатовый сок 1л", en: "Pomegranate Juice 1L" }
    },
    {
      id: "water",
      zone: "chiller",
      shape: "waterBottle",
      code: "4780001001129",
      ikpu: "02201002001000000",
      price: 6000,
      oldPrice: 0,
      stock: 40,
      unit: "pcs",
      qtyStep: 1,
      color: "#38bdf8",
      accent: "#f0f9ff",
      capColor: "#0369a1",
      brand: "TOG' SUVI",
      badge: "1.5 L",
      pos: [-4.52, 1.42, -0.35],
      names: { uz: "Tog' mineral suvi 1.5L", ru: "Горная вода 1.5л", en: "Mountain Water 1.5L" }
    },
    {
      id: "tea",
      zone: "gondola",
      shape: "box",
      code: "4780002003016",
      ikpu: "00902001001000000",
      price: 22000,
      oldPrice: 0,
      stock: 25,
      unit: "pcs",
      qtyStep: 1,
      color: "#15803d",
      accent: "#dcfce7",
      capColor: "#ca8a04",
      brand: "KO'K CHOY 95",
      badge: "250 g",
      pos: [-1.15, 1.54, -1.75],
      names: { uz: "Ko'k choy №95 oliy nav", ru: "Зелёный чай №95 высший сорт", en: "Green Tea No.95 Reserve" }
    },
    {
      id: "coffee",
      zone: "gondola",
      shape: "tin",
      code: "4780002003085",
      ikpu: "00901002001000000",
      price: 54000,
      oldPrice: 60000,
      stock: 14,
      unit: "pcs",
      qtyStep: 1,
      color: "#292524",
      accent: "#fef3c7",
      capColor: "#d97706",
      brand: "ARABICA GOLD",
      badge: "-10%",
      pos: [0.05, 1.54, -1.75],
      names: { uz: "Arabica donachali qahva", ru: "Кофе Арабика в зёрнах", en: "Arabica Roast Coffee" }
    },
    {
      id: "oil",
      zone: "gondola",
      shape: "glassBottle",
      code: "4780002003146",
      ikpu: "01509001001000000",
      price: 68000,
      oldPrice: 0,
      stock: 16,
      unit: "pcs",
      qtyStep: 1,
      color: "#3f6212",
      accent: "#ecfccb",
      capColor: "#b45309",
      brand: "EXTRA VIRGIN",
      badge: "500 ml",
      pos: [-1.15, 1.14, -1.75],
      names: { uz: "Zaytun yog'i Extra Virgin", ru: "Оливковое масло Extra Virgin", en: "Extra Virgin Olive Oil" }
    },
    {
      id: "honey",
      zone: "gondola",
      shape: "jar",
      code: "4780002003191",
      ikpu: "00409001001000000",
      price: 45000,
      oldPrice: 0,
      stock: 12,
      unit: "pcs",
      qtyStep: 1,
      color: "#d97706",
      accent: "#fef9c3",
      capColor: "#92400e",
      brand: "TOG' ASALI",
      badge: "450 g",
      pos: [0.05, 1.14, -1.75],
      names: { uz: "Tabiiy tog' asali 450g", ru: "Натуральный горный мёд 450г", en: "Pure Mountain Honey 450g" }
    },
    {
      id: "choco",
      zone: "gondola",
      shape: "chocoBox",
      code: "4780002003252",
      ikpu: "01806002001000000",
      price: 18000,
      oldPrice: 21000,
      stock: 30,
      unit: "pcs",
      qtyStep: 1,
      color: "#451a03",
      accent: "#fde68a",
      capColor: "#eab308",
      brand: "CACAO 85%",
      badge: "-14%",
      pos: [-0.55, 0.74, -1.75],
      names: { uz: "Qora shokolad 85% Kakao", ru: "Тёмный шоколад 85% Какао", en: "Dark Chocolate 85% Cacao" }
    },
    {
      id: "bread",
      zone: "bakery",
      shape: "bread",
      code: "4780003004012",
      ikpu: "01905001001000000",
      price: 5000,
      oldPrice: 0,
      stock: 35,
      unit: "pcs",
      qtyStep: 1,
      color: "#c26a27",
      accent: "#ffedd5",
      capColor: "#9a3412",
      brand: "TANDIR NON",
      badge: "Issiq",
      pos: [2.42, 0.96, -1.05],
      names: { uz: "Issiq tandir non", ru: "Горячая тандырная лепёшка", en: "Warm Tandoor Bread" }
    },
    {
      id: "apple",
      zone: "bakery",
      shape: "apples",
      code: "2100104008507",
      plu: "PLU 104",
      ikpu: "00808001001000000",
      price: 16000,
      oldPrice: 0,
      stock: 42,
      unit: "kg",
      qtyStep: 0.85,
      color: "#dc2626",
      accent: "#fee2e2",
      capColor: "#15803d",
      brand: "BAXMAL OLMA",
      badge: "PLU 104",
      pos: [3.28, 0.96, -1.05],
      names: { uz: "Qizil olma (tarozi PLU 104)", ru: "Красные яблоки (весы PLU 104)", en: "Red Apples (Scale PLU 104)" }
    },
    {
      id: "lemon",
      zone: "bakery",
      shape: "lemons",
      code: "2100108006008",
      plu: "PLU 108",
      ikpu: "00805002001000000",
      price: 24000,
      oldPrice: 0,
      stock: 20,
      unit: "kg",
      qtyStep: 0.5,
      color: "#eab308",
      accent: "#fef9c3",
      capColor: "#16a34a",
      brand: "TOSHKENT LIMON",
      badge: "PLU 108",
      pos: [2.85, 0.96, -0.15],
      names: { uz: "Sariq limon (tarozi PLU 108)", ru: "Лимоны свежие (весы PLU 108)", en: "Fresh Lemons (Scale PLU 108)" }
    }
  ];

  // ---------------------------------------------------------------------------
  // Katta savdo zali: 3 qator island + ikki devor sovutgichi uchun qo'shimcha tovarlar
  // (demo ma'lumotlari — backendga yozilmaydi)
  // ---------------------------------------------------------------------------
  var AISLE_ROWS = [
    { z: 6,  rotY: 0 },
    { z: 9,  rotY: 0 },
    { z: 12, rotY: 0 }
  ];
  // Uzluksiz gondola qatorlari: 4 ta blok x 3 shelving, orasida 1.2 m kesishma yo'lak
  // (x=0 — kirishdan to'g'ri o'tadigan yo'lak; +-8.9 — yon kesishmalar)
  var AISLE_UNITS = [-15.93, -13.36, -10.79, -7.02, -4.45, -1.88, 1.88, 4.45, 7.02, 10.79, 13.36, 15.93];
  var WALL_CHILLER_Z = [1, 4.3, 7.6, 10.9];
  // Polka ustki sirtlari (m). Gondolada besh qavat; interaktiv tovarlar qo'l yetadigan o'rtadagi uchtasida.
  // Tovar `pos[1]` = polka sirti + 0.18 (slot = pos.y - 0.18 — eski kelishuv).
  var SHELF_TOPS = [0.16, 0.56, 0.96, 1.36, 1.76];
  var CHILLER_TOPS = [0.44, 0.84, 1.24, 1.64, 2.04];

  function demoProduct(id, shape, brand, price, color, accent, capColor, unit, step, stock, uz, ru, en, code) {
    return {
      id: id, shape: shape, brand: brand, price: price, oldPrice: 0, stock: stock,
      unit: unit, qtyStep: step, color: color, accent: accent, capColor: capColor,
      code: code, ikpu: "0" + (22010000000000000 + price * 7), badge: brand,
      names: { uz: uz, ru: ru, en: en }
    };
  }

  var CENTRAL_SPECS = [
    demoProduct("rice", "box", "MAKFA", 32000, "#8b5e34", "#f5e6d3", "#5b3a1e", "pcs", 1, 24,
      "Guruch Lazer 1 kg", "Рис Лазер 1 кг", "Laser Rice 1 kg", "4780003100011"),
    demoProduct("pasta", "box", "BARILLA", 18000, "#f59e0b", "#fef3c7", "#b45309", "pcs", 1, 30,
      "Makaron Spaghetti 400 g", "Макароны Спагетти 400 г", "Spaghetti Pasta 400 g", "4780003100028"),
    demoProduct("flour", "box", "YAXSHI UN", 26000, "#e7e5e4", "#fafaf9", "#78716c", "pcs", 1, 18,
      "Bug'doy uni 2 kg", "Пшеничная мука 2 кг", "Wheat Flour 2 kg", "4780003100035"),
    demoProduct("sugar", "box", "QAND", 14500, "#f8fafc", "#e2e8f0", "#94a3b8", "pcs", 1, 40,
      "Shakar 1 kg", "Сахар 1 кг", "Sugar 1 kg", "4780003100042"),
    demoProduct("salt", "box", "OSH TUZI", 4500, "#e2e8f0", "#f1f5f9", "#64748b", "pcs", 1, 50,
      "Osh tuzi 500 g", "Соль 500 г", "Table Salt 500 g", "4780003100059"),
    demoProduct("coffee2", "tin", "ARABICA", 54000, "#78350f", "#fef3c7", "#451a03", "pcs", 1, 14,
      "Arabica qahva 250 g", "Кофе Арабика 250 г", "Arabica Coffee 250 g", "4780003100066"),
    demoProduct("tea2", "box", "KO'K CHOY", 22000, "#15803d", "#dcfce7", "#166534", "pcs", 1, 25,
      "Ko'k choy №95 250 g", "Зелёный чай №95 250 г", "Green Tea No.95 250 g", "4780003100073"),
    demoProduct("choco2", "chocoBox", "MILKA", 18000, "#7c2d12", "#fee2e2", "#431407", "pcs", 1, 26,
      "Sutli shokolad 90 g", "Молочный шоколад 90 г", "Milk Chocolate 90 g", "4780003100080"),
    demoProduct("biscuit", "box", "LOLA", 22900, "#c2410c", "#ffedd5", "#9a3412", "pcs", 1, 22,
      "Yong'oqli pechenye 400 g", "Печенье с орехом 400 г", "Nut Biscuits 400 g", "4780003100097"),
    demoProduct("candy", "box", "KONFET", 16500, "#be123c", "#ffe4e6", "#9f1239", "pcs", 1, 20,
      "Assorti konfet 500 g", "Конфеты Ассорти 500 г", "Assorted Candy 500 g", "4780003100103"),
    demoProduct("honey2", "jar", "TABIIY ASAL", 45000, "#d97706", "#fef3c7", "#92400e", "pcs", 1, 12,
      "Tabiiy tog' asali 450 g", "Натуральный мёд 450 г", "Natural Honey 450 g", "4780003100110"),
    demoProduct("jam", "jar", "O'RIK", 28000, "#ea580c", "#ffedd5", "#9a3412", "pcs", 1, 16,
      "O'rik murabbosi 400 g", "Абрикосовое варенье 400 г", "Apricot Jam 400 g", "4780003100127"),
    demoProduct("olive", "bottle", "EXTRA VIRGIN", 68000, "#365314", "#ecfccb", "#1a2e05", "pcs", 1, 16,
      "Zaytun yog'i Extra Virgin 500 ml", "Оливковое масло Extra Virgin 500 мл", "Extra Virgin Olive Oil 500 ml", "4780003100134"),
    demoProduct("peas", "tin", "BONDUEL", 12000, "#16a34a", "#dcfce7", "#14532d", "pcs", 1, 28,
      "No'xat konservasi 400 g", "Зелёный горошек 400 г", "Green Peas 400 g", "4780003100141"),
    demoProduct("corn", "tin", "BONDUEL", 13500, "#eab308", "#fef9c3", "#a16207", "pcs", 1, 24,
      "Makkajo'xori konservasi 400 g", "Кукуруза консервированная 400 г", "Sweet Corn 400 g", "4780003100158"),
    demoProduct("sauce", "jar", "POMIDOR", 15500, "#dc2626", "#fee2e2", "#991b1b", "pcs", 1, 20,
      "Pomidor sousi 350 g", "Томатный соус 350 г", "Tomato Sauce 350 g", "4780003100165"),
    demoProduct("water2", "waterBottle", "TOG' SUVI", 6000, "#38bdf8", "#f0f9ff", "#0369a1", "pcs", 1, 40,
      "Tabiiy mineral suv 1.5 l", "Минеральная вода 1.5 л", "Natural Mineral Water 1.5 l", "4780003100172"),
    demoProduct("lemonade", "glassBottle", "LIMONAD", 12500, "#facc15", "#fef9c3", "#a16207", "pcs", 1, 18,
      "Uy limonadi 1 l", "Домашний лимонад 1 л", "Homemade Lemonade 1 l", "4780003100189"),
    demoProduct("energy", "bottle", "ENERGY", 19000, "#7c3aed", "#ede9fe", "#4c1d95", "pcs", 1, 16,
      "Energetik ichimlik 500 ml", "Энергетический напиток 500 мл", "Energy Drink 500 ml", "4780003100196"),
    demoProduct("yogurt", "jar", "BIO", 9500, "#f472b6", "#fce7f3", "#be185d", "pcs", 1, 20,
      "Tabiiy yogurt 500 g", "Натуральный йогурт 500 г", "Natural Yogurt 500 g", "4780003100202")
  ];

  var MORE_CENTRAL = [
    ["oat", "box", "SELO", 18000, "#d97706", "#fef3c7", "#92400e", "pcs", "Suli yormasi 500 g", "Овсяные хлопья 500 г", "Oat Flakes 500 g"],
    ["buckwheat", "box", "GREChKA", 24000, "#854d0e", "#fef9c3", "#713f12", "pcs", "Grechka 800 g", "Гречка 800 г", "Buckwheat 800 g"],
    ["mung", "box", "MOSH", 21000, "#ca8a04", "#fef9c3", "#854d0e", "pcs", "Mosh 500 g", "Маш 500 г", "Mung Beans 500 g"],
    ["chickpea", "box", "NOXAT", 19000, "#d6b25e", "#fef3c7", "#a16207", "pcs", "No'xat 500 g", "Нут 500 г", "Chickpeas 500 g"],
    ["beans", "box", "LOVIYA", 18500, "#b91c1c", "#fee2e2", "#7f1d1d", "pcs", "Loviya 400 g", "Фасоль 400 г", "Beans 400 g"],
    ["peanut", "box", "YERYONG'OQ", 26000, "#a16207", "#fef3c7", "#713f12", "pcs", "Yeryong'oq 300 g", "Арахис 300 г", "Peanuts 300 g"],
    ["raisin", "box", "MAYIZ", 32000, "#7c2d12", "#ffedd5", "#431407", "pcs", "Mayiz 300 g", "Изюм 300 г", "Raisins 300 g"],
    ["apricot", "box", "O'RIK QURITILGAN", 38000, "#ea580c", "#ffedd5", "#9a3412", "pcs", "O'rik quritilgan 300 g", "Курага 300 г", "Dried Apricots 300 g"],
    ["chips", "box", "CHIPS", 16000, "#f59e0b", "#fef3c7", "#b45309", "pcs", "Kartoshka chipsi 100 g", "Картофельные чипсы 100 г", "Potato Chips 100 g"],
    ["popcorn", "box", "POPKORN", 12000, "#facc15", "#fef9c3", "#a16207", "pcs", "Makkajo'xori popkorni 100 g", "Попкорн 100 г", "Popcorn 100 g"],
    ["cracker", "box", "KRAKER", 13500, "#c2410c", "#ffedd5", "#9a3412", "pcs", "Kraker 200 g", "Крекер 200 г", "Crackers 200 g"],
    ["waffle", "box", "VAFLI", 14500, "#a16207", "#fef3c7", "#713f12", "pcs", "Vafli 200 g", "Вафли 200 г", "Waffles 200 g"],
    ["zefir", "box", "ZEFIR", 17500, "#ec4899", "#fce7f3", "#be185d", "pcs", "Zefir 300 g", "Зефир 300 г", "Marshmallow 300 g"],
    ["marmalade", "box", "MARMELAD", 16500, "#f97316", "#ffedd5", "#c2410c", "pcs", "Marmelad 300 g", "Мармелад 300 г", "Marmalade 300 g"],
    ["halva", "box", "HALVA", 22000, "#d97706", "#fef3c7", "#92400e", "pcs", "Halva 400 g", "Халва 400 г", "Halva 400 g"],
    ["nougat", "box", "NOSVY", 26000, "#78350f", "#fef3c7", "#451a03", "pcs", "Nosvy 300 g", "Нуга 300 г", "Nougat 300 g"],
    ["sesame", "jar", "KUNJUT", 19000, "#d6b25e", "#fef3c7", "#a16207", "pcs", "Kunjut 200 g", "Кунжут 200 г", "Sesame 200 g"],
    ["cumin", "jar", "ZIRA", 15000, "#a16207", "#fef3c7", "#713f12", "pcs", "Zira 100 g", "Зира 100 г", "Cumin 100 g"],
    ["cinnamon", "jar", "DOLCHIN", 17000, "#9a3412", "#ffedd5", "#7c2d12", "pcs", "Dolchin 50 g", "Корица 50 г", "Cinnamon 50 g"],
    ["nutmeg", "jar", "MUSKAT", 21000, "#854d0e", "#fef3c7", "#713f12", "pcs", "Muskat yong'og'i 50 g", "Мускатный орех 50 г", "Nutmeg 50 g"],
    ["vanilla", "jar", "VANILIN", 9000, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", "Vanilin 10 g", "Ванилин 10 г", "Vanilla 10 g"],
    ["pepper", "jar", "QALAMPIR", 12000, "#1f2937", "#e5e7eb", "#111827", "pcs", "Qora qalampir 50 g", "Чёрный перец 50 г", "Black Pepper 50 g"],
    ["ketchup", "jar", "KETCHUP", 15500, "#dc2626", "#fee2e2", "#991b1b", "pcs", "Ketchup 300 g", "Кетчуп 300 г", "Ketchup 300 g"],
    ["mayo", "jar", "MAYONEZ", 18000, "#f8fafc", "#f1f5f9", "#64748b", "pcs", "Mayonez 400 g", "Майонез 400 г", "Mayonnaise 400 g"],
    ["mustard", "jar", "XANTAL", 14000, "#facc15", "#fef9c3", "#a16207", "pcs", "Xantal 200 g", "Горчица 200 г", "Mustard 200 g"],
    ["vinegar", "bottle", "SIRKA", 8000, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", "Sirka 500 ml", "Уксус 500 мл", "Vinegar 500 ml"],
    ["citric", "jar", "LIMON KISLOTASI", 10000, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", "Limon kislotasi 100 g", "Лимонная кислота 100 г", "Citric Acid 100 g"],
    ["soda", "box", "SODA", 7000, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", "Ichimlik sodasi 100 g", "Сода 100 г", "Baking Soda 100 g"],
    ["starch", "box", "KRAXMAL", 11000, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", "Kraxmal 200 g", "Крахмал 200 г", "Starch 200 g"],
    ["jelly", "box", "JELE", 13000, "#ef4444", "#fee2e2", "#991b1b", "pcs", "Mevali jele 100 g", "Фруктовое желе 100 г", "Fruit Jelly 100 g"],
    ["pudding", "box", "PUDDING", 15000, "#f59e0b", "#fef3c7", "#b45309", "pcs", "Pudding 100 g", "Пудинг 100 г", "Pudding 100 g"],
    ["cocoa", "box", "KAKAO", 23000, "#7c2d12", "#ffedd5", "#431407", "pcs", "Kakao 100 g", "Какао 100 г", "Cocoa 100 g"],
    ["milkpowder", "jar", "SUT KUKUNI", 28000, "#f8fafc", "#f1f5f9", "#64748b", "pcs", "Sut kukuni 300 g", "Сухое молоко 300 г", "Milk Powder 300 g"],
    ["cream", "jar", "KREM", 24000, "#fef3c7", "#fffbeb", "#b45309", "pcs", "Qaymoqli krem 200 g", "Сливки 200 г", "Cream 200 g"]
  ];
  MORE_CENTRAL.forEach(function (v, i) {
    CENTRAL_SPECS.push(demoProduct(v[0], v[1], v[2], v[3], v[4], v[5], v[6], v[7], 1, 18, v[8], v[9], v[10],
      "4780003300" + String(100 + i)));
  });

  var WALL_SPECS = [
    demoProduct("milk2", "carton", "MUSAFFO", 14500, "#0ea5e9", "#e0f2fe", "#0284c7", "pcs", 1, 28,
      "Sut 2.5% 1 l", "Молоко 2.5% 1 л", "Milk 2.5% 1 l", "4780003200010"),
    demoProduct("kefir2", "bottle", "BIO KEFIR", 13000, "#10b981", "#ecfdf5", "#047857", "pcs", 1, 22,
      "Bio-kefir 2.5% 900 ml", "Био-кефир 2.5% 900 мл", "Bio Kefir 2.5% 900 ml", "4780003200027"),
    demoProduct("cottage", "jar", "MUSAFFO", 18500, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", 1, 18,
      "Tvorog 5% 300 g", "Творог 5% 300 г", "Cottage Cheese 5% 300 g", "4780003200034"),
    demoProduct("butter", "box", "SARIOG'", 24000, "#fef3c7", "#fffbeb", "#b45309", "pcs", 1, 16,
      "Sariyog' 200 g", "Сливочное масло 200 г", "Butter 200 g", "4780003200041"),
    demoProduct("cheese", "box", "PISHLOQ", 32000, "#fde68a", "#fef3c7", "#a16207", "pcs", 1, 14,
      "Gauda pishloq 200 g", "Сыр Гауда 200 г", "Gouda Cheese 200 g", "4780003200058"),
    demoProduct("cream2", "jar", "QAYMOQ", 19500, "#f8fafc", "#e2e8f0", "#64748b", "pcs", 1, 15,
      "Qaymoq 20% 200 g", "Сливки 20% 200 г", "Cream 20% 200 g", "4780003200065"),
    demoProduct("yogurt2", "jar", "BIO", 11000, "#f472b6", "#fce7f3", "#9d174d", "pcs", 1, 18,
      "Yogurt 900 g", "Йогурт 900 г", "Yogurt 900 g", "4780003200072"),
    demoProduct("juice2", "glassBottle", "ANOR", 19500, "#be123c", "#ffe4e6", "#9f1239", "pcs", 1, 18,
      "Anor sharbati 1 l", "Гранатовый сок 1 л", "Pomegranate Juice 1 l", "4780003200089"),
    demoProduct("ayran", "bottle", "AYRAN", 9000, "#e0f2fe", "#f0f9ff", "#0284c7", "pcs", 1, 20,
      "Ayran 1 l", "Айран 1 л", "Ayran 1 l", "4780003200096"),
    demoProduct("smetana", "jar", "SMETANA", 21000, "#f8fafc", "#f1f5f9", "#64748b", "pcs", 1, 16,
      "Smetana 20% 300 g", "Сметана 20% 300 г", "Sour Cream 20% 300 g", "4780003200102"),
    demoProduct("tvorog2", "box", "MUSAFFO", 19500, "#f8fafc", "#f1f5f9", "#94a3b8", "pcs", 1, 15,
      "Tvorog 9% 300 g", "Творог 9% 300 г", "Cottage Cheese 9% 300 g", "4780003200119"),
    demoProduct("cheese2", "box", "PISHLOQ", 36000, "#fde68a", "#fef3c7", "#a16207", "pcs", 1, 12,
      "Rossiya pishlog'i 200 g", "Сыр Российский 200 г", "Russian Cheese 200 g", "4780003200126"),
    demoProduct("milk3", "carton", "MUSAFFO", 15500, "#0ea5e9", "#e0f2fe", "#0284c7", "pcs", 1, 24,
      "Sut 3.2% 1 l", "Молоко 3.2% 1 л", "Milk 3.2% 1 l", "4780003200133"),
    demoProduct("kefir3", "bottle", "BIO KEFIR", 14000, "#10b981", "#ecfdf5", "#047857", "pcs", 1, 18,
      "Kefir 1% 900 ml", "Кефир 1% 900 мл", "Kefir 1% 900 ml", "4780003200140"),
    demoProduct("juice3", "glassBottle", "OLMA", 17500, "#facc15", "#fef9c3", "#a16207", "pcs", 1, 18,
      "Olma sharbati 1 l", "Яблочный сок 1 л", "Apple Juice 1 l", "4780003200157")
  ];

  // Har bir shelving qatorida shaxmat tartibida bir tekis joylashtirish (bo'sh ustunlarsiz, ustma-ust chiqmasdan).
  var CENTRAL_BAYS = [];
  [AISLE_ROWS[2], AISLE_ROWS[1], AISLE_ROWS[0]].forEach(function (row) {
    [SHELF_TOPS[2] + 0.18, SHELF_TOPS[3] + 0.18, SHELF_TOPS[1] + 0.18].forEach(function (y) {
      AISLE_UNITS.forEach(function (ux) {
        CENTRAL_BAYS.push({ x: ux, y: y, z: row.z, rotY: row.rotY });
      });
    });
  });
  CENTRAL_SPECS.forEach(function (p, i) {
    var shelfBand = Math.floor(i / 6);
    var colInBand = i % 6;
    var bayIdx = (shelfBand * AISLE_UNITS.length + colInBand * 2 + (shelfBand % 2)) % CENTRAL_BAYS.length;
    var bay = CENTRAL_BAYS[bayIdx];
    p.zone = "gondola";
    p.pos = [bay.x, bay.y, bay.z];
    p.rotY = bay.rotY;
  });
  var WALL_SLOTS = [];
  WALL_CHILLER_Z.forEach(function (z) {
    [CHILLER_TOPS[2] + 0.18, CHILLER_TOPS[3] + 0.18].forEach(function (y) {
      [-0.6, 0.6].forEach(function (dz) {
        WALL_SLOTS.push({ x: -20.8, z: z + dz, y: y, rotY: Math.PI / 2 });
        WALL_SLOTS.push({ x: 20.8, z: z + dz, y: y, rotY: -Math.PI / 2 });
      });
    });
  });
  WALL_SPECS.forEach(function (p, i) {
    var slot = WALL_SLOTS[i % WALL_SLOTS.length];
    p.zone = "chiller";
    p.pos = [slot.x, slot.y, slot.z];
    p.rotY = slot.rotY;
  });
  PRODUCTS = PRODUCTS.concat(CENTRAL_SPECS, WALL_SPECS);

  var UI_TEXT = {
    uz: {
      uzs: "so'm",
      pcs: "dona",
      kg: "kg",
      stock: "Qoldiq",
      outOfStock: "Tugadi",
      clickGrab: "Bosish / E — qo'lga olib ko'rish",
      checkoutAim: "TezSavdo Kassa · Bosish / C — to'lov va fiskal chek",
      scanned: "Skanerlandi",
      added: "Korzinkaga solindi",
      inspecting: "Qo'lda ko'rilmoqda",
      returnedShelf: "Polkaga qaytarildi",
      empty: "Supermarket ichida yuring (WASD / tugmalar), tovarni bosing — qo'lda aylantirib ko'rib korzinkangizga soling!",
      ready3d: "3D sahna tayyor",
      fallback2d: "2D tezkor rejim (WebGL o'chiq)",
      loading3d: "3D supermarket yuklanmoqda...",
      receiptTitle: "FISKAL CHEK · E-POS",
      receiptStore: "TezSavdo Demo Supermarket · Kassa #01",
      receiptPaid: "To'lov usuli",
      receiptSync: "SINXRON: OK",
      receiptFiscal: "E-POS: IMZOLANDI",
      pay_cash: "Naqd pul",
      pay_card: "Plastik karta",
      pay_bonus: "Keshbek bonus (-5%)",
      signs: ["01 · SUT VA ICHIMLIK", "02 · CHOY VA BAKALEYA", "03 · NON VA TAROZI PLU", "04 · TEZSAVDO KASSA",
              "05 · OZIQ-OVQAT", "06 · KONSERVA", "07 · ICHIMLIKLAR", "08 · UY BUYUMLARI", "CHIQISH"],
      entrance: "XUSH KELIBSIZ · TEZSAVDO SUPERMARKET",
      posScreenTitle: "NAQDSAVDO POS",
      posItems: "Korzinkada",
      posTotal: "JAMI TO'LOV",
      fpsUnlockHint: "Sichqoncha rejimi faol (chiqish: Esc)",
      basketLabel: "Savat", trolleyLabel: "Aravacha",
      viewThird: "3-shaxs", viewFirst: "1-shaxs",
      exitTitlePaid: "Xarid muvaffaqiyatli yakunlandi!",
      exitSubPaid: "TezSavdo Demo Supermarket · E-POS chek saqlandi",
      exitTitleUnpaid: "Kassadan o'tmagansiz",
      exitSubUnpaid: "Savatdagi mahsulotlarni to'lash uchun kassaga qayting",
      exitTitleEmpty: "Xayr, yana kutamiz!",
      exitSubEmpty: "Xohlagan vaqtda qaytib kirib xarid qilishingiz mumkin",
      exitToCheckout: "Kassaga qaytish",
      exitBack: "Supermarketga qaytish",
      exitNew: "Yana xarid qilish",
      exitClose: "Davom etish",
      exitHint: "Chiqish eshigi oldidasiz — W bilan ko'chaga chiqing",
      exitSign: "CHIQISH →"
    },
    ru: {
      uzs: "сум",
      pcs: "шт",
      kg: "кг",
      stock: "Остаток",
      outOfStock: "Нет в наличии",
      clickGrab: "Клик / E — взять в руку и осмотреть",
      checkoutAim: "Касса TezSavdo · Клик / C — оплата и фискальный чек",
      scanned: "Отсканировано",
      added: "Положено в корзину",
      inspecting: "Осмотр в руке",
      returnedShelf: "Возвращено на полку",
      empty: "Гуляйте по супермаркету (WASD / кнопки), нажмите на товар — осмотрите в руке и положите в корзину!",
      ready3d: "3D-сцена активна",
      fallback2d: "Быстрый 2D-режим (WebGL выкл.)",
      loading3d: "Загрузка 3D-супермаркета...",
      receiptTitle: "ФИСКАЛЬНЫЙ ЧЕК · E-POS",
      receiptStore: "TezSavdo Demo Супермаркет · Касса #01",
      receiptPaid: "Способ оплаты",
      receiptSync: "СИНХР.: OK",
      receiptFiscal: "E-POS: ПОДПИСАН",
      pay_cash: "Наличные",
      pay_card: "Банковская карта",
      pay_bonus: "Кешбэк бонус (-5%)",
      signs: ["01 · МОЛОКО И НАПИТКИ", "02 · ЧАЙ И БАКАЛЕЯ", "03 · ПЕКАРНЯ И ВЕСЫ PLU", "04 · КАССА TEZSAVDO",
              "05 · ПРОДУКТЫ", "06 · КОНСЕРВЫ", "07 · НАПИТКИ", "08 · ХОЗТОВАРЫ", "ВЫХОД"],
      entrance: "ДОБРО ПОЖАЛОВАТЬ · TEZSAVDO СУПЕРМАРКЕТ",
      posScreenTitle: "NAQDSAVDO POS",
      posItems: "В корзине",
      posTotal: "К ОПЛАТЕ",
      fpsUnlockHint: "Управление мышью активно (выход: Esc)",
      basketLabel: "Корзина", trolleyLabel: "Тележка",
      viewThird: "3-е лицо", viewFirst: "1-е лицо",
      exitTitlePaid: "Покупка успешно завершена!",
      exitSubPaid: "TezSavdo Demo Супермаркет · чек E-POS сохранён",
      exitTitleUnpaid: "Вы не прошли кассу",
      exitSubUnpaid: "Вернитесь к кассе, чтобы оплатить товары из корзины",
      exitTitleEmpty: "До свидания, ждём вас снова!",
      exitSubEmpty: "Вы можете вернуться и совершить покупки в любое время",
      exitToCheckout: "Вернуться к кассе",
      exitBack: "Вернуться в супермаркет",
      exitNew: "Новая покупка",
      exitClose: "Продолжить",
      exitHint: "Вы у выхода — идите вперёд клавишей W",
      exitSign: "ВЫХОД →"
    },
    en: {
      uzs: "UZS",
      pcs: "pcs",
      kg: "kg",
      stock: "Stock",
      outOfStock: "Sold out",
      clickGrab: "Click / E — pick up & inspect in hand",
      checkoutAim: "TezSavdo POS · Click / C — checkout & fiscal receipt",
      scanned: "Scanned",
      added: "Placed in basket",
      inspecting: "Holding in hand",
      returnedShelf: "Returned to shelf",
      empty: "Walk around the supermarket (WASD / D-pad), click any product to inspect it in your hand and drop it into your basket!",
      ready3d: "3D scene live",
      fallback2d: "Fast 2D mode (WebGL off)",
      loading3d: "Loading 3D supermarket...",
      receiptTitle: "FISCAL RECEIPT · E-POS",
      receiptStore: "TezSavdo Demo Supermarket · Till #01",
      receiptPaid: "Payment method",
      receiptSync: "SYNC: OK",
      receiptFiscal: "E-POS: SIGNED",
      pay_cash: "Cash",
      pay_card: "Bank card",
      pay_bonus: "Cashback bonus (-5%)",
      signs: ["01 · DAIRY & DRINKS", "02 · TEA & GROCERY", "03 · BAKERY & SCALE PLU", "04 · TEZSAVDO POS",
              "05 · GROCERY", "06 · CANNED GOODS", "07 · DRINKS", "08 · HOUSEHOLD", "EXIT"],
      entrance: "WELCOME · TEZSAVDO SUPERMARKET",
      posScreenTitle: "NAQDSAVDO POS",
      posItems: "In basket",
      posTotal: "TOTAL DUE",
      fpsUnlockHint: "Mouse look active (press Esc to release)",
      basketLabel: "Basket", trolleyLabel: "Trolley",
      viewThird: "3rd person", viewFirst: "1st person",
      exitTitlePaid: "Purchase completed successfully!",
      exitSubPaid: "TezSavdo Demo Supermarket · E-POS receipt saved",
      exitTitleUnpaid: "You skipped the checkout",
      exitSubUnpaid: "Head back to the till to pay for the items in your basket",
      exitTitleEmpty: "Goodbye, see you again!",
      exitSubEmpty: "You can come back and shop anytime",
      exitToCheckout: "Back to checkout",
      exitBack: "Return to supermarket",
      exitNew: "New shopping trip",
      exitClose: "Continue",
      exitHint: "You're at the exit — press W to step outside",
      exitSign: "EXIT →"
    }
  };

  // Zal chegarasi z bo'ylab: orqa devor BACK_Z, old (eshikli) devor FRONT_Z. Old devor kassa yo'laklari
  // oxiridan ~3,4 m narida — to'lovdan keyin xaridor keng yo'lak bo'ylab to'g'ri eshikka chiqadi
  // (avval devor yo'lak oxiriga taqalgan edi). Pol plitkasi 2,4 m da takrorlanadi — uzunlik shunga karrali o'zgarsin.
  var BACK_Z = -10;
  var FRONT_Z = 20.4;
  var ROOM_LEN = FRONT_Z - BACK_Z;
  var ROOM_MID = (FRONT_Z + BACK_Z) / 2;

  // First-person human walk waypoints (eye height y = 1.64m) + panoramic overview
  var WALK_WAYPOINTS = {
    walk:     { x: 0, z: FRONT_Z - 1.8, yaw: 0.0, pitch: -0.05 }, // kirish eshigi oldida, zalga qarab
    chiller:  { x: -17.8, z: 8.2, yaw: 1.56, pitch: -0.04 },  // chap devor sovutgichi
    gondola:  { x: -3.4, z: 7.68, yaw: -1.08, pitch: -0.06 },  // yo'lak bo'ylab polkalar
    bakery:   { x: 2.85, z: 1.35,  yaw: 0.02, pitch: -0.22 },  // non va meva oroli
    exit:     { x: 1.3, z: FRONT_Z - 1.15, yaw: Math.PI, pitch: -0.03 }, // chiqish eshigi oldida, ko'chaga qarab
    checkout: { x: 3.0, z: FRONT_Z - 1.1, yaw: -1.02, pitch: -0.1 } // kassa yo'laklari — chiqish yo'lagidan
  };

  var OVERVIEW_CAM = { pos: [0, 2.85, FRONT_Z - 0.85], target: [0, 1.15, 0] };

  // Kassa yo'laklari: uzun o'qi z bo'ylab (xaridor do'kondan chiqishga qarab o'tadi), kassir +x tomonda
  var LANE_XS = [6.7, 10, 13.3];
  var LANE_Z = 15.55;
  var BASKET_STACK = [3.6, 14.45];

  // Store furniture AABB colliders [minX, maxX, minZ, maxZ] (expanded by player radius 0.38m)
  var COLLIDERS = [
    [-5.60, -3.92, -2.85, 0.78],   // eski chap sovutgich
    [-1.98, 0.88, -2.22, -1.16],   // eski markaziy gondola
    [1.82, 3.92, -1.78, 0.46],     // eski non/meva oroli
    [LANE_XS[0] - 2.48, LANE_XS[0] - 1.68, 13.75, 17.22],  // birinchi yo'lak chetidagi to'siq
    [LANE_XS[0] - 1.06, LANE_XS[0] + 1.62, 13.7, 17.26],   // Kassa #1: peshtaxta + kassir joyi + to'siq
    [LANE_XS[1] - 1.06, LANE_XS[1] + 1.62, 13.7, 17.26],   // Kassa #2 (yo'lak eni ~1.4 m)
    [LANE_XS[2] - 1.06, LANE_XS[2] + 1.62, 13.7, 17.26],   // Kassa #3
    [BASKET_STACK[0] - 0.88, BASKET_STACK[0] + 0.88, BASKET_STACK[1] - 0.7, BASKET_STACK[1] + 0.7], // savatlar ustuni
    [-21.5, -20.3, -5.2, 14.6],    // chap devor sovutgichlari
    [20.3, 21.5, -5.2, 14.6]       // o'ng devor sovutgichlari
  ];
  // Uchta uzun gondola qatori — ikki tomonlama shelving, oraliqlardan o'tish mumkin
  AISLE_ROWS.forEach(function (row) {
    var z0 = row.rotY === 0 ? row.z - 1.0 : row.z - 0.4;
    var z1 = row.rotY === 0 ? row.z + 0.4 : row.z + 1.0;
    AISLE_UNITS.forEach(function (ux) {
      COLLIDERS.push([ux - 1.32, ux + 1.32, z0, z1]);
    });
  });

  var ROOM_BOUNDS = { minX: -21.2, maxX: 21.2, minZ: -9.2, maxZ: FRONT_Z - 0.3 };
  // Eshik teshigi (x) va old devor/eshik yo'lagi: o'yinchi faqat shu teshikdan ko'chaga chiqadi
  var DOOR_X_MIN = 0.0, DOOR_X_MAX = 2.6;
  var DOOR_BAND = 0.45; // old devor yaqinidagi o'tish polosasi (radius bilan)
  // Do'kon oldidagi yo'lak / avtoturargoh — yurish mumkin bo'lgan tashqi maydon va to'siqlari
  var PLAZA_BOUNDS = { minX: -21.2, maxX: 21.2, maxZ: FRONT_Z + 12.2 };
  var OUT_BLOCKERS = []; // xom AABB lar [x0, x1, z0, z1] — tekshiruvda radius bo'yicha kengaytiriladi

  function getLang() {
    var l = (document.documentElement.getAttribute("lang") || "uz").toLowerCase();
    return UI_TEXT[l] ? l : "uz";
  }

  function getTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function fmtMoney(n) {
    return Math.round(n).toLocaleString("ru-RU");
  }

  function fmtQty(q, unit, lang) {
    var txt = UI_TEXT[lang] || UI_TEXT.uz;
    if (unit === "kg") {
      return (Math.round(q * 100) / 100).toFixed(2) + " " + txt.kg;
    }
    return Math.round(q) + " " + txt.pcs;
  }

  // ---------------------------------------------------------------------------
  // 3D demo og'ir fayllarini erta va bosqichma-bosqich yuklash (odamlar va GLB mashinalar).
  // Bir marta so'ralgan fayl promise keshi orqali dvigatelga ham beriladi — ikki marta
  // yuklanmaydi. Telefonda (liteGpu) umuman ishga tushmaydi: protsedura modellar qoladi.
  // ---------------------------------------------------------------------------
  // TezSavdo belgisi (shakl static/landing/tezsavdo.svg bilan bir xil, 64 birlik)
  function dmBrandMark(c, x, y, size) {
    c.save();
    c.translate(x, y);
    c.scale(size / 64, size / 64);
    c.fillStyle = "#ffffff";
    c.fill(new Path2D("M15.5 14.5H52L49.5 22H13zM29 22h11l-4.5 10.5h9L24.5 54l5-15.5h-9z"));
    c.fillStyle = "#6fdef0";
    c.beginPath(); c.arc(46.5, 48, 4.3, 0, Math.PI * 2); c.fill();
    c.restore();
  }

  function dmLiteGpu() {
    var lite = !!(window.innerWidth && window.innerWidth < 768);
    try { lite = lite || window.matchMedia("(pointer: coarse)").matches; } catch (e) {}
    return lite;
  }
  var dmBufCache = {};
  var dmImgCache = {};
  function dmFetchBuf(url) {
    if (dmBufCache[url]) return dmBufCache[url];
    return (dmBufCache[url] = fetch(url).then(function (r) {
      if (!r.ok) throw new Error(url + " " + r.status);
      return r.arrayBuffer();
    }).catch(function (e) {
      delete dmBufCache[url];
      throw e;
    }));
  }
  function dmLoadImg(url) {
    if (dmImgCache[url]) return dmImgCache[url];
    return (dmImgCache[url] = new Promise(function (resolve, reject) {
      var img = new Image();
      img.decoding = "async";
      img.onload = function () {
        if (img.decode) img.decode().catch(function () {}); // dekodlash fonni band qilmasin — navbat darhol davom etadi
        resolve(img);
      };
      img.onerror = function () {
        delete dmImgCache[url];
        reject(new Error("image " + url));
      };
      img.src = url;
    }));
  }
  var DM_PEOPLE_URL = "/static/landing/people/";
  var DM_PEOPLE_BASE = { c15: "f15", c08: "m08", c14: "m14" };
  var DM_PEOPLE_NO_HAIR = { kid: 1, m11: 1, m14: 1, m15: 1, m20: 1, sec: 1 }; // _o.webp yo'q modellar (sec da _e bor)
  // Eng ko'rinadiganlar birinchi: o'yinchi, kassirlar, qo'riqchi, keyin 8 do'kon xaridori
  // (jonli kassa savdosi boshlanishi uchun), so'ng qolgan statik odamlar.
  var DM_AVATAR_PRIORITY = ["f15", "c08", "c14", "c15", "sec", "f01", "m02", "m15", "f05", "f09", "m06", "m07", "f14", "m20", "f06", "f07", "m11", "kid", "m08", "m14"];
  var dmPrefetchSeen = {};
  var dmPrefetchQueue = [];
  var dmPrefetchActive = 0;
  var dmPrefetchPhase = 0;
  function dmQueueAsset(kind, url) {
    if (dmPrefetchSeen[url]) return;
    dmPrefetchSeen[url] = true;
    dmPrefetchQueue.push({ kind: kind, url: url });
    dmPumpPrefetch();
  }
  function dmPumpPrefetch() {
    while (dmPrefetchActive < 32 && dmPrefetchQueue.length) {
      var it = dmPrefetchQueue.shift();
      dmPrefetchActive++;
      var p = it.kind === "buf" ? dmFetchBuf(it.url) : dmLoadImg(it.url);
      p.then(function () { dmPrefetchActive--; dmPumpPrefetch(); },
             function () { dmPrefetchActive--; dmPumpPrefetch(); });
    }
  }
  function dmQueueAvatarFiles(id) {
    var base = DM_PEOPLE_BASE[id] || id;
    dmQueueAsset("buf", DM_PEOPLE_URL + base + ".bin");
    dmQueueAsset("img", DM_PEOPLE_URL + id + "_b.webp");
    dmQueueAsset("img", DM_PEOPLE_URL + base + "_h.webp");
    if (!DM_PEOPLE_NO_HAIR[base]) dmQueueAsset("img", DM_PEOPLE_URL + base + "_o.webp");
    if (base === "sec") dmQueueAsset("img", DM_PEOPLE_URL + "sec_e.webp");
  }
  // full=false — sahifa bo'sh paytida faqat o'yinchi/kassirlar + animatsiya (kichik paket);
  // full=true — qolgan barcha modellar navbatga qo'yiladi.
  function dmPrefetchPeople(full) {
    if (dmLiteGpu()) return;
    if (dmPrefetchPhase < 1) {
      dmPrefetchPhase = 1;
      dmQueueAsset("buf", DM_PEOPLE_URL + "anims.bin");
      ["f15", "c08", "c14", "c15"].forEach(dmQueueAvatarFiles);
    }
    if (full && dmPrefetchPhase < 2) {
      dmPrefetchPhase = 2;
      DM_AVATAR_PRIORITY.forEach(dmQueueAvatarFiles);
    }
  }
  // Modullar va mashina GLB'lari ham oldindan yuklanishi mumkin — bu faqat tarmoq/fayl keshi,
  // WebGL kontekst yoki sahna qurilmaydi (GPU ish faqat 3D ko'rinishga kelganda boshlanadi).
  var dmThreePromise = null;
  function dmLoadThree() {
    if (!dmThreePromise) {
      dmThreePromise = import("/static/vendor/three.module.min.js");
      dmThreePromise.catch(function () { dmThreePromise = null; });
    }
    return dmThreePromise;
  }
  var dmGltfLoaderPromise = null;
  var dmMeshoptPromise = null;
  function dmLoadGltf() {
    if (!dmGltfLoaderPromise) {
      dmGltfLoaderPromise = import("/static/landing/gltf/GLTFLoader.js");
      dmGltfLoaderPromise.catch(function () { dmGltfLoaderPromise = null; });
    }
    if (!dmMeshoptPromise) {
      dmMeshoptPromise = import("/static/landing/gltf/meshopt_decoder.module.js");
      dmMeshoptPromise.catch(function () { dmMeshoptPromise = null; });
    }
    return Promise.all([dmGltfLoaderPromise, dmMeshoptPromise]);
  }
  var DM_CAR_FILES = ["nexia.glb", "damas.glb", "cobalt.glb", "onix.glb", "byd.glb", "tracker.glb"];
  var dmPrefetchCarsStarted = false;
  function dmPrefetchCars() {
    if (dmLiteGpu() || dmPrefetchCarsStarted) return;
    dmPrefetchCarsStarted = true;
    DM_CAR_FILES.forEach(function (file) {
      dmQueueAsset("buf", "/static/landing/cars/" + file);
    });
  }
  // Sekin/uqt oqimda butun 11 MB paketni majburan yuklamaymiz — faqat tez tarmoqda fon rejimi.
  function dmCanPrefetchAll() {
    if (dmLiteGpu()) return false;
    var c = navigator.connection || navigator.mozConnection || navigator.webkitConnection;
    if (c && (c.saveData || /(^|-)(slow-)?2g$/.test(c.effectiveType || ""))) return false;
    return true;
  }

  function initDemoMarket() {
    var root = document.getElementById("demo-market");
    if (!root) return;

    var arena = document.getElementById("dmArena") || root;
    var viewport = document.getElementById("dmViewport");
    var canvasWrap = document.getElementById("dmCanvasWrap");
    var poster = document.getElementById("dmPoster");
    var startBtn = document.getElementById("dmStartBtn");
    var fpsBadge = document.getElementById("dmFpsBadge");
    var tooltip = document.getElementById("dmTooltip");
    var crosshair = document.getElementById("dmCrosshair");
    var fpsLockBtn = document.getElementById("dmFpsLockBtn");
    var fsBtn = document.getElementById("dmFsBtn");
    var fsPosToggleBtn = document.getElementById("dmFsPosToggle");
    var fsPosBadge = document.getElementById("dmFsPosBadge");
    var posPanel = document.getElementById("dmPos");
    var inspectHud = document.getElementById("dmInspectHud");
    var inspectTitle = document.getElementById("dmInspectTitle");
    var inspectMeta = document.getElementById("dmInspectMeta");
    var inspectPrice = document.getElementById("dmInspectPrice");
    var putBasketBtn = document.getElementById("dmPutBasketBtn");
    var putBackBtn = document.getElementById("dmPutBackBtn");
    var quickGrid = document.getElementById("dmQuickGrid");
    var cartList = document.getElementById("dmCartList");
    var cartEmpty = document.getElementById("dmCartEmpty");
    var subTotalEl = document.getElementById("dmSubTotal");
    var discountEl = document.getElementById("dmDiscount");
    var vatEl = document.getElementById("dmVat");
    var cashbackEl = document.getElementById("dmCashbackEarn");
    var grandTotalEl = document.getElementById("dmGrandTotal");
    var cartCountEl = document.getElementById("dmCartCount");
    var scanBtn = document.getElementById("dmScanBtn");
    var clearBtn = document.getElementById("dmClearBtn");
    var soundBtn = document.getElementById("dmSoundBtn");
    var carryBtn = document.getElementById("dmCarryBtn");
    var carryLabel = document.getElementById("dmCarryLabel");
    var viewBtn = document.getElementById("dmViewBtn");
    var viewLabel = document.getElementById("dmViewLabel");
    var exitBtn = document.getElementById("dmExitBtn");
    var exitCard = document.getElementById("dmExitCard");
    var exitTitle = document.getElementById("dmExitTitle");
    var exitSub = document.getElementById("dmExitSub");
    var exitItems = document.getElementById("dmExitItems");
    var exitTotal = document.getElementById("dmExitTotal");
    var exitCashback = document.getElementById("dmExitCashback");
    var exitBadges = document.getElementById("dmExitBadges");
    var exitBackBtn = document.getElementById("dmExitBackBtn");
    var exitNewBtn = document.getElementById("dmExitNewBtn");
    var exitCloseBtn = document.getElementById("dmExitCloseBtn");
    var checkoutBtn = document.getElementById("dmCheckoutBtn");
    var receiptBox = document.getElementById("dmReceipt");
    var receiptBody = document.getElementById("dmReceiptBody");
    var newSaleBtn = document.getElementById("dmNewSaleBtn");
    var scanToast = document.getElementById("dmScanToast");

    var state = {
      cart: new Map(), // id -> qty
      stockLeft: {},
      filter: "all",
      payMethod: "card",
      receiptSeq: 1249,
      scanCursor: 0,
      soundOn: true,
      carryMode: "basket",
      thirdPerson: true,
      activePreset: "walk",
      lastOrder: null,
      exitOpen: false,
      heldProductId: null,
      isFullscreen: false,
      fsDrawerOpen: false,
      engine: null,
      loading3d: false,
      inViewport: false
    };

    PRODUCTS.forEach(function (p) {
      state.stockLeft[p.id] = p.stock;
    });

    // Clean WebAudio feedback (scanner beep / pickup rustle / basket drop)
    var audioCtx = null;
    function playTone(freq, durMs, wave) {
      if (!state.soundOn) return;
      try {
        var AC = window.AudioContext || window.webkitAudioContext;
        if (!AC) return;
        if (!audioCtx) audioCtx = new AC();
        if (audioCtx.state === "suspended") audioCtx.resume();
        var osc = audioCtx.createOscillator();
        var gain = audioCtx.createGain();
        osc.type = wave || "sine";
        osc.frequency.setValueAtTime(freq || 2350, audioCtx.currentTime);
        gain.gain.setValueAtTime(0.045, audioCtx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.0008, audioCtx.currentTime + (durMs || 55) / 1000);
        osc.connect(gain);
        gain.connect(audioCtx.destination);
        osc.start();
        osc.stop(audioCtx.currentTime + (durMs || 55) / 1000);
      } catch (e) {}
    }

    if (soundBtn) {
      soundBtn.addEventListener("click", function () {
        state.soundOn = !state.soundOn;
        soundBtn.classList.toggle("is-muted", !state.soundOn);
        soundBtn.setAttribute("aria-pressed", state.soundOn ? "true" : "false");
        if (state.soundOn) playTone(1950, 40);
      });
    }

    function updateCarryBtn() {
      if (!carryBtn || !carryLabel) return;
      var txt = UI_TEXT[getLang()];
      var trolley = state.carryMode === "trolley";
      carryLabel.textContent = trolley ? txt.trolleyLabel : txt.basketLabel;
      carryBtn.classList.toggle("is-on", trolley);
      carryBtn.setAttribute("aria-pressed", trolley ? "true" : "false");
    }
    updateCarryBtn();
    if (carryBtn) {
      carryBtn.addEventListener("click", function () {
        state.carryMode = state.carryMode === "trolley" ? "basket" : "trolley";
        if (state.engine) state.engine.setCarryMode(state.carryMode);
        updateCarryBtn();
        playTone(state.carryMode === "trolley" ? 720 : 960, 50, "triangle");
      });
    }

    function updateViewBtn() {
      if (!viewBtn || !viewLabel) return;
      var txt = UI_TEXT[getLang()];
      viewLabel.textContent = state.thirdPerson ? txt.viewThird : txt.viewFirst;
      viewBtn.classList.toggle("is-on", !state.thirdPerson);
      viewBtn.setAttribute("aria-pressed", state.thirdPerson ? "true" : "false");
    }
    function toggleViewMode() {
      if (state.engine) {
        state.thirdPerson = state.engine.toggleThirdPerson();
      } else {
        state.thirdPerson = !state.thirdPerson;
      }
      updateViewBtn();
      playTone(state.thirdPerson ? 1180 : 860, 45, "triangle");
    }
    updateViewBtn();
    if (viewBtn) {
      viewBtn.addEventListener("click", toggleViewMode);
    }

    // -------------------------------------------------------------------------
    // SUPERMARKETDAN CHIQISH: eshikdan chiqqanda xarid yakuni kartasi
    // (to'langan chek / to'lanmagan savat / bo'sh savat holatlari)
    // -------------------------------------------------------------------------
    function updateExitCard() {
      if (!exitCard) return;
      var txt = UI_TEXT[getLang()];
      var unpaid = state.cart.size > 0;
      var paid = !unpaid && !!state.lastOrder;
      var totals = unpaid ? computeTotals() : (paid ? state.lastOrder : { units: 0, payable: 0, cashback: 0 });
      if (exitTitle) exitTitle.textContent = unpaid ? txt.exitTitleUnpaid : (paid ? txt.exitTitlePaid : txt.exitTitleEmpty);
      if (exitSub) exitSub.textContent = unpaid ? txt.exitSubUnpaid : (paid ? txt.exitSubPaid : txt.exitSubEmpty);
      if (exitItems) exitItems.textContent = String(totals.units || 0);
      if (exitTotal) exitTotal.textContent = fmtMoney(totals.payable || 0) + " " + txt.uzs;
      if (exitCashback) exitCashback.textContent = fmtMoney(totals.cashback || 0) + " " + txt.uzs;
      if (exitBadges) {
        exitBadges.hidden = !paid;
        exitBadges.replaceChildren();
        if (paid) {
          var b1 = document.createElement("span");
          b1.className = "dm-rbadge ok";
          b1.textContent = txt.receiptFiscal;
          var b2 = document.createElement("span");
          b2.className = "dm-rbadge sync";
          b2.textContent = txt.receiptSync;
          exitBadges.appendChild(b1);
          exitBadges.appendChild(b2);
          if (state.lastOrder && state.lastOrder.recNo) {
            var b3 = document.createElement("span");
            b3.className = "dm-rbadge sync";
            b3.textContent = "№ " + state.lastOrder.recNo;
            exitBadges.appendChild(b3);
          }
        }
      }
      if (exitBackBtn) exitBackBtn.textContent = unpaid ? txt.exitToCheckout : txt.exitBack;
      if (exitNewBtn) exitNewBtn.hidden = !paid;
      if (exitCloseBtn) exitCloseBtn.hidden = false;
      exitCard.setAttribute("aria-hidden", exitCard.hidden ? "true" : "false");
    }

    function hideExitCard() {
      state.exitOpen = false;
      if (exitCard) exitCard.hidden = true;
    }

    function handleOutsideChange(outside) {
      if (exitBtn) exitBtn.hidden = outside;
      if (outside) {
        if (state.heldProductId) returnHeldProductToShelf();
        if (receiptBox && !receiptBox.hidden) receiptBox.hidden = true;
        updateExitCard();
        if (exitCard) exitCard.hidden = false;
        state.exitOpen = true;
        playTone(1320, 70, "triangle");
        setTimeout(function () { playTone(1760, 95, "triangle"); }, 95);
      } else {
        hideExitCard();
      }
    }

    if (exitBtn) {
      exitBtn.addEventListener("click", function () {
        if (state.engine) {
          state.engine.setCameraPreset("exit");
        } else if (!state.loading3d) {
          boot3D("exit");
        }
        setActiveCamButton("walk");
        showToastText(UI_TEXT[getLang()].exitHint);
        playTone(1180, 45, "triangle");
      });
    }
    if (exitBackBtn) {
      exitBackBtn.addEventListener("click", function () {
        hideExitCard();
        if (state.cart.size > 0) {
          if (state.engine) state.engine.goToCheckout();
          setActiveCamButton("checkout");
        } else {
          if (state.engine) state.engine.goToEntrance();
          setActiveCamButton("walk");
        }
        playTone(1040, 45, "triangle");
      });
    }
    if (exitNewBtn) {
      exitNewBtn.addEventListener("click", function () {
        hideExitCard();
        state.lastOrder = null;
        clearCart();
        if (state.engine) state.engine.goToEntrance();
        setActiveCamButton("walk");
        updateExitCard();
        playTone(1240, 55, "triangle");
      });
    }
    if (exitCloseBtn) {
      exitCloseBtn.addEventListener("click", function () {
        hideExitCard();
        playTone(880, 35, "triangle");
      });
    }

    var toastTimer = 0;
    function showToastText(msg) {
      if (!scanToast) return;
      scanToast.textContent = msg;
      scanToast.classList.add("is-visible");
      clearTimeout(toastTimer);
      toastTimer = setTimeout(function () {
        scanToast.classList.remove("is-visible");
      }, 2200);
    }

    function showScanToast(product, mode) {
      var lang = getLang();
      var txt = UI_TEXT[lang];
      var prefix = mode === "scan" ? txt.scanned : mode === "inspect" ? txt.inspecting : txt.added;
      showToastText(prefix + ": " + product.names[lang] + " · " + (product.plu || product.code));
    }

    function getProduct(id) {
      for (var i = 0; i < PRODUCTS.length; i++) {
        if (PRODUCTS[i].id === id) return PRODUCTS[i];
      }
      return null;
    }

    function getBasketUnitList() {
      var list = [];
      state.cart.forEach(function (qty, id) {
        var p = getProduct(id);
        if (!p) return;
        var count = p.unit === "kg" ? Math.max(1, Math.round(qty / p.qtyStep)) : Math.round(qty);
        for (var i = 0; i < count && list.length < 14; i++) {
          list.push(p);
        }
      });
      return list;
    }

    function computeTotals() {
      var gross = 0;
      var promoSaved = 0;
      var netBeforeBonus = 0;
      var itemUnits = 0;

      state.cart.forEach(function (qty, id) {
        var p = getProduct(id);
        if (!p) return;
        var basePrice = p.oldPrice > p.price ? p.oldPrice : p.price;
        gross += basePrice * qty;
        netBeforeBonus += p.price * qty;
        if (p.oldPrice > p.price) {
          promoSaved += (p.oldPrice - p.price) * qty;
        }
        itemUnits += p.unit === "kg" ? Math.max(1, Math.round(qty / p.qtyStep)) : qty;
      });

      var bonusDiscount = state.payMethod === "bonus" ? Math.round(netBeforeBonus * 0.05) : 0;
      var payable = Math.max(0, Math.round(netBeforeBonus - bonusDiscount));
      var totalDiscount = Math.round(promoSaved + bonusDiscount);
      var vat = Math.round((payable * 12) / 112);
      var cashback = state.payMethod === "bonus" ? 0 : Math.round(payable * 0.03);

      return {
        gross: Math.round(gross),
        discount: totalDiscount,
        payable: payable,
        vat: vat,
        cashback: cashback,
        lines: state.cart.size,
        units: itemUnits
      };
    }

    // Held-Product 3D Inspection Flow ("Ushlab ko'rish" -> "Korzinkaga solish")
    function renderInspectHud() {
      if (!inspectHud) return;
      var pid = state.heldProductId;
      if (!pid) {
        inspectHud.hidden = true;
        return;
      }
      var p = getProduct(pid);
      if (!p) {
        inspectHud.hidden = true;
        return;
      }
      var lang = getLang();
      var txt = UI_TEXT[lang];
      var left = state.stockLeft[pid];
      var out = left < p.qtyStep - 0.001;

      if (inspectTitle) inspectTitle.textContent = p.names[lang];
      if (inspectMeta) {
        inspectMeta.textContent = p.brand + " · " + (p.plu || p.code) + " · " + (out ? txt.outOfStock : txt.stock + ": " + fmtQty(left, p.unit, lang));
      }
      if (inspectPrice) {
        inspectPrice.textContent = fmtMoney(p.price) + " " + txt.uzs + (p.unit === "kg" ? "/" + txt.kg : "");
      }
      if (putBasketBtn) putBasketBtn.disabled = out;
      inspectHud.hidden = false;
    }

    function grabProductForInspect(id) {
      var p = getProduct(id);
      if (!p) return;
      if (state.stockLeft[id] < p.qtyStep - 0.001) {
        playTone(420, 90);
        return;
      }
      state.heldProductId = id;
      playTone(1320, 40, "triangle");
      showScanToast(p, "inspect");
      renderInspectHud();
      if (state.engine) state.engine.holdProductInHand(p);
    }

    function putHeldProductIntoBasket() {
      var pid = state.heldProductId;
      if (!pid) return;
      state.heldProductId = null;
      renderInspectHud();
      addProductToCart(pid, "hand");
    }

    function returnHeldProductToShelf() {
      var pid = state.heldProductId;
      if (!pid) return;
      state.heldProductId = null;
      renderInspectHud();
      playTone(880, 35, "triangle");
      showToastText(UI_TEXT[getLang()].returnedShelf);
      if (state.engine) state.engine.releaseHeldToShelf();
    }

    if (putBasketBtn) {
      putBasketBtn.addEventListener("click", function () {
        putHeldProductIntoBasket();
      });
    }
    if (putBackBtn) {
      putBackBtn.addEventListener("click", function () {
        returnHeldProductToShelf();
      });
    }

    function addProductToCart(id, source) {
      var p = getProduct(id);
      if (!p) return;
      var step = p.qtyStep;
      if (state.stockLeft[id] < step - 0.001) {
        playTone(420, 90);
        return;
      }
      if (receiptBox && !receiptBox.hidden) {
        receiptBox.hidden = true;
      }
      var cur = state.cart.get(id) || 0;
      var next = Math.round((cur + step) * 100) / 100;
      state.cart.set(id, next);
      state.stockLeft[id] = Math.max(0, Math.round((state.stockLeft[id] - step) * 100) / 100);

      playTone(source === "scan" ? 2480 : 1960, 50);
      showScanToast(p, source === "scan" ? "scan" : "add");

      renderQuickShelf();
      renderCart();
      renderInspectHud();

      if (state.engine) {
        state.engine.onProductAdded(p, source === "hand", getBasketUnitList());
        state.engine.updatePosDisplay(computeTotals());
      }
      if (state.exitOpen) updateExitCard();
    }

    function changeCartQty(id, deltaSteps) {
      var p = getProduct(id);
      if (!p) return;
      var cur = state.cart.get(id) || 0;
      var delta = deltaSteps * p.qtyStep;
      if (delta > 0) {
        if (state.stockLeft[id] < delta - 0.001) return;
        state.cart.set(id, Math.round((cur + delta) * 100) / 100);
        state.stockLeft[id] = Math.max(0, Math.round((state.stockLeft[id] - delta) * 100) / 100);
      } else if (delta < 0) {
        var rem = Math.round((cur + delta) * 100) / 100;
        var returned = cur - Math.max(0, rem);
        state.stockLeft[id] = Math.round((state.stockLeft[id] + returned) * 100) / 100;
        if (rem <= 0.001) state.cart.delete(id);
        else state.cart.set(id, rem);
      }
      renderQuickShelf();
      renderCart();
      renderInspectHud();
      if (state.engine) {
        state.engine.syncStockVisuals();
        state.engine.syncCarriedBasket(getBasketUnitList());
        state.engine.updatePosDisplay(computeTotals());
      }
    }

    function clearCart() {
      state.cart.forEach(function (qty, id) {
        state.stockLeft[id] = Math.round(((state.stockLeft[id] || 0) + qty) * 100) / 100;
      });
      state.cart.clear();
      state.lastOrder = null;
      if (receiptBox) receiptBox.hidden = true;
      renderQuickShelf();
      renderCart();
      renderInspectHud();
      if (state.engine) {
        state.engine.syncStockVisuals();
        state.engine.syncCarriedBasket([]);
        state.engine.updatePosDisplay(computeTotals());
      }
      if (state.exitOpen) updateExitCard();
    }

    var quickShelfBuiltKey = "";
    var quickShelfRows = {};

    function renderQuickShelf() {
      if (!quickGrid) return;
      var lang = getLang();
      var txt = UI_TEXT[lang];
      var buildKey = state.filter + ":" + lang;

      if (quickShelfBuiltKey === buildKey) {
        PRODUCTS.forEach(function (p) {
          var row = quickShelfRows[p.id];
          if (!row) return;
          var left = state.stockLeft[p.id];
          var out = left < p.qtyStep - 0.001;
          var inCart = state.cart.get(p.id) || 0;
          row.btn.className = "dm-qitem" + (inCart > 0 ? " is-in-cart" : "") + (out ? " is-out" : "");
          row.btn.disabled = out;
          var stockText = out ? txt.outOfStock : txt.stock + ": " + fmtQty(left, p.unit, lang);
          row.meta.textContent = fmtMoney(p.price) + " " + txt.uzs + (p.unit === "kg" ? "/" + txt.kg : "") + " · " + stockText;
          row.pill.textContent = inCart > 0 ? ("×" + (p.unit === "kg" ? inCart.toFixed(2) : inCart)) : "+";
        });
        return;
      }

      quickShelfBuiltKey = buildKey;
      quickShelfRows = {};
      var frag = document.createDocumentFragment();

      PRODUCTS.forEach(function (p) {
        if (state.filter !== "all" && p.zone !== state.filter) return;
        var left = state.stockLeft[p.id];
        var out = left < p.qtyStep - 0.001;
        var inCart = state.cart.get(p.id) || 0;

        var btn = document.createElement("button");
        btn.type = "button";
        btn.className = "dm-qitem" + (inCart > 0 ? " is-in-cart" : "") + (out ? " is-out" : "");
        btn.disabled = out;
        btn.setAttribute("data-pid", p.id);

        var sw = document.createElement("span");
        sw.className = "dm-qswatch";
        sw.style.setProperty("--sw", p.color);

        var body = document.createElement("span");
        body.className = "dm-qbody";

        var title = document.createElement("b");
        title.textContent = p.names[lang];

        var meta = document.createElement("small");
        var stockText = out ? txt.outOfStock : txt.stock + ": " + fmtQty(left, p.unit, lang);
        meta.textContent = fmtMoney(p.price) + " " + txt.uzs + (p.unit === "kg" ? "/" + txt.kg : "") + " · " + stockText;

        body.appendChild(title);
        body.appendChild(meta);

        var pill = document.createElement("span");
        pill.className = "dm-qadd";
        pill.textContent = inCart > 0 ? ("×" + (p.unit === "kg" ? inCart.toFixed(2) : inCart)) : "+";

        btn.appendChild(sw);
        btn.appendChild(body);
        btn.appendChild(pill);

        btn.addEventListener("click", function () {
          addProductToCart(p.id, "quick");
        });
        btn.addEventListener("pointerenter", function () {
          if (state.engine) state.engine.highlightProduct(p.id);
        });
        btn.addEventListener("pointerleave", function () {
          if (state.engine) state.engine.highlightProduct(null);
        });

        quickShelfRows[p.id] = { btn: btn, meta: meta, pill: pill };
        frag.appendChild(btn);
      });

      quickGrid.replaceChildren(frag);
    }

    function renderCart() {
      if (!cartList) return;
      var lang = getLang();
      var txt = UI_TEXT[lang];
      var totals = computeTotals();

      if (cartCountEl) cartCountEl.textContent = String(totals.lines);
      if (fsPosBadge) {
        fsPosBadge.textContent = totals.units + " · " + fmtMoney(totals.payable) + " " + txt.uzs;
      }
      if (cartEmpty) {
        cartEmpty.hidden = state.cart.size > 0;
        cartEmpty.textContent = txt.empty;
      }

      var frag = document.createDocumentFragment();
      state.cart.forEach(function (qty, id) {
        var p = getProduct(id);
        if (!p) return;
        var lineSum = Math.round(p.price * qty);

        var row = document.createElement("div");
        row.className = "dm-crow";

        var info = document.createElement("div");
        info.className = "dm-cinfo";
        var nm = document.createElement("b");
        nm.textContent = p.names[lang];
        var sub = document.createElement("span");
        sub.textContent = (p.plu ? p.plu + " · " : "") + fmtQty(qty, p.unit, lang) + " × " + fmtMoney(p.price);
        info.appendChild(nm);
        info.appendChild(sub);

        var ctrl = document.createElement("div");
        ctrl.className = "dm-cctrl";

        var bMinus = document.createElement("button");
        bMinus.type = "button";
        bMinus.className = "dm-cstep";
        bMinus.textContent = "−";
        bMinus.setAttribute("aria-label", "Kamaytirish");
        bMinus.addEventListener("click", function () {
          changeCartQty(id, -1);
        });

        var bPlus = document.createElement("button");
        bPlus.type = "button";
        bPlus.className = "dm-cstep";
        bPlus.textContent = "+";
        bPlus.setAttribute("aria-label", "Ko'paytirish");
        bPlus.disabled = state.stockLeft[id] < p.qtyStep - 0.001;
        bPlus.addEventListener("click", function () {
          changeCartQty(id, 1);
        });

        var sumEl = document.createElement("strong");
        sumEl.className = "dm-csum";
        sumEl.textContent = fmtMoney(lineSum);

        ctrl.appendChild(bMinus);
        ctrl.appendChild(bPlus);
        ctrl.appendChild(sumEl);

        row.appendChild(info);
        row.appendChild(ctrl);
        frag.appendChild(row);
      });

      cartList.replaceChildren(frag);

      if (subTotalEl) subTotalEl.textContent = fmtMoney(totals.gross) + " " + txt.uzs;
      if (discountEl) discountEl.textContent = (totals.discount > 0 ? "−" : "") + fmtMoney(totals.discount) + " " + txt.uzs;
      if (vatEl) vatEl.textContent = fmtMoney(totals.vat) + " " + txt.uzs;
      if (cashbackEl) cashbackEl.textContent = "+" + fmtMoney(totals.cashback) + " " + txt.uzs;
      if (grandTotalEl) grandTotalEl.textContent = fmtMoney(totals.payable) + " " + txt.uzs;
      if (checkoutBtn) checkoutBtn.disabled = state.cart.size === 0;
    }

    function buildQrSvg(seedText) {
      var ns = "http://www.w3.org/2000/svg";
      var svg = document.createElementNS(ns, "svg");
      svg.setAttribute("viewBox", "0 0 21 21");
      svg.setAttribute("width", "76");
      svg.setAttribute("height", "76");
      svg.setAttribute("aria-hidden", "true");

      var hash = 2166136261;
      for (var s = 0; s < seedText.length; s++) {
        hash ^= seedText.charCodeAt(s);
        hash = Math.imul(hash, 16777619);
      }

      function isFinder(x, y, ox, oy) {
        var dx = x - ox, dy = y - oy;
        if (dx < 0 || dy < 0 || dx > 6 || dy > 6) return -1;
        if (dx === 0 || dx === 6 || dy === 0 || dy === 6) return 1;
        if (dx >= 2 && dx <= 4 && dy >= 2 && dy <= 4) return 1;
        return 0;
      }

      for (var y = 0; y < 21; y++) {
        for (var x = 0; x < 21; x++) {
          var f1 = isFinder(x, y, 0, 0);
          var f2 = isFinder(x, y, 14, 0);
          var f3 = isFinder(x, y, 0, 14);
          var bit = 0;
          if (f1 !== -1) bit = f1;
          else if (f2 !== -1) bit = f2;
          else if (f3 !== -1) bit = f3;
          else if ((x === 7 && y < 8) || (y === 7 && x < 8) || (x === 13 && y < 8) || (y === 7 && x > 12) || (x < 8 && y === 13) || (x === 7 && y > 12)) {
            bit = 0;
          } else {
            hash ^= (x * 37 + y * 91 + 17);
            hash = Math.imul(hash, 2246822519);
            bit = (hash >>> 3) & 1;
          }
          if (bit) {
            var r = document.createElementNS(ns, "rect");
            r.setAttribute("x", String(x));
            r.setAttribute("y", String(y));
            r.setAttribute("width", "1");
            r.setAttribute("height", "1");
            r.setAttribute("fill", "currentColor");
            svg.appendChild(r);
          }
        }
      }
      return svg;
    }

    function completeCheckout() {
      if (state.heldProductId) {
        putHeldProductIntoBasket();
      }
      if (state.cart.size === 0 || !receiptBox || !receiptBody) return;
      if (document.pointerLockElement && document.exitPointerLock) {
        try { document.exitPointerLock(); } catch (e) {}
      }

      var lang = getLang();
      var txt = UI_TEXT[lang];
      var totals = computeTotals();
      var recNo = "MX-" + (state.receiptSeq++);
      state.lastOrder = { recNo: recNo, units: totals.units, payable: totals.payable, cashback: totals.cashback };
      var now = new Date();
      var stamp = now.toLocaleTimeString("ru-RU", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

      playTone(1760, 45);
      setTimeout(function () { playTone(2640, 75); }, 65);

      var frag = document.createDocumentFragment();

      var head = document.createElement("div");
      head.className = "dm-rhead";
      var hTitle = document.createElement("b");
      hTitle.textContent = txt.receiptTitle + " #" + recNo;
      var hSub = document.createElement("span");
      hSub.textContent = txt.receiptStore + " · " + stamp;
      head.appendChild(hTitle);
      head.appendChild(hSub);
      frag.appendChild(head);

      var linesBox = document.createElement("div");
      linesBox.className = "dm-rlines";
      state.cart.forEach(function (qty, id) {
        var p = getProduct(id);
        if (!p) return;
        var ln = document.createElement("div");
        ln.className = "dm-rline";
        var lLeft = document.createElement("span");
        lLeft.textContent = p.names[lang] + " (" + fmtQty(qty, p.unit, lang) + ") [IKPU " + p.ikpu.slice(0, 8) + "…]";
        var lRight = document.createElement("b");
        lRight.textContent = fmtMoney(p.price * qty);
        ln.appendChild(lLeft);
        ln.appendChild(lRight);
        linesBox.appendChild(ln);
      });
      frag.appendChild(linesBox);

      var foot = document.createElement("div");
      foot.className = "dm-rfoot";

      var metaCol = document.createElement("div");
      metaCol.className = "dm-rmeta";

      var pTotal = document.createElement("div");
      pTotal.className = "dm-rtotal";
      pTotal.textContent = txt.posTotal + ": " + fmtMoney(totals.payable) + " " + txt.uzs;

      var pPay = document.createElement("small");
      pPay.textContent = txt.receiptPaid + ": " + txt["pay_" + state.payMethod] + " · QQS 12%: " + fmtMoney(totals.vat);

      var badges = document.createElement("div");
      badges.className = "dm-rbadges";
      var b1 = document.createElement("span");
      b1.className = "dm-rbadge ok";
      b1.textContent = txt.receiptFiscal;
      var b2 = document.createElement("span");
      b2.className = "dm-rbadge sync";
      b2.textContent = txt.receiptSync;
      badges.appendChild(b1);
      badges.appendChild(b2);

      metaCol.appendChild(pTotal);
      metaCol.appendChild(pPay);
      metaCol.appendChild(badges);

      var qrWrap = document.createElement("div");
      qrWrap.className = "dm-rqr";
      qrWrap.appendChild(buildQrSvg(recNo + ":" + totals.payable + ":" + stamp));

      foot.appendChild(metaCol);
      foot.appendChild(qrWrap);
      frag.appendChild(foot);

      receiptBody.replaceChildren(frag);
      receiptBox.hidden = false;

      if (state.isFullscreen) {
        setFsDrawer(true);
      }

      // Items were purchased — empty carried basket
      state.cart.clear();
      renderQuickShelf();
      renderCart();

      if (state.engine) {
        state.engine.setCameraPreset("checkout");
        state.engine.syncCarriedBasket([]);
        state.engine.onCheckoutPrinted(recNo, totals.payable);
        state.engine.updatePosDisplay(computeTotals());
      }
      setActiveCamButton("checkout");
      if (state.exitOpen) updateExitCard();
    }

    // Fullscreen Arena Toggle (Native Fullscreen API + CSS pseudo-fullscreen fallback)
    function setFsDrawer(open) {
      state.fsDrawerOpen = !!open;
      arena.classList.toggle("is-pos-open", state.fsDrawerOpen);
      if (fsPosToggleBtn) {
        fsPosToggleBtn.setAttribute("aria-expanded", state.fsDrawerOpen ? "true" : "false");
      }
    }

    function syncFullscreenState() {
      var nativeFsEl = document.fullscreenElement || document.webkitFullscreenElement;
      var active = nativeFsEl === arena || arena.classList.contains("is-pseudo-fs");
      state.isFullscreen = active;
      arena.classList.toggle("is-fullscreen", active);
      document.body.classList.toggle("dm-body-fs", active);
      if (state.engine) state.engine.setActive(state.inViewport || state.isFullscreen);
      if (fsBtn) {
        fsBtn.setAttribute("aria-pressed", active ? "true" : "false");
        var span = fsBtn.querySelector("[data-fs-label]");
        if (span) {
          var key = active ? "dm.fsExit" : "dm.fsBtn";
          span.setAttribute("data-i18n", key);
          var lang = getLang();
          if (lang === "ru") span.textContent = active ? "Свернуть" : "На весь экран";
          else if (lang === "en") span.textContent = active ? "Exit fullscreen" : "Fullscreen";
          else span.textContent = active ? "Kichraytirish" : "To'liq ekran";
        }
      }
      if (!active) setFsDrawer(false);
      if (state.engine) {
        setTimeout(function () { state.engine.resize(); }, 30);
      }
    }

    var fsFallbackTimer = 0;
    function toggleFullscreen() {
      if (!state.engine && !state.loading3d) {
        boot3D(state.activePreset);
      }
      clearTimeout(fsFallbackTimer);
      var nativeFsEl = document.fullscreenElement || document.webkitFullscreenElement;
      if (nativeFsEl === arena) {
        if (document.exitFullscreen) document.exitFullscreen();
        else if (document.webkitExitFullscreen) document.webkitExitFullscreen();
        return;
      }
      if (arena.classList.contains("is-pseudo-fs")) {
        arena.classList.remove("is-pseudo-fs");
        syncFullscreenState();
        return;
      }
      var req = arena.requestFullscreen || arena.webkitRequestFullscreen;
      if (req) {
        try {
          var p = req.call(arena);
          if (p && p.catch) {
            p.catch(function () {
              clearTimeout(fsFallbackTimer);
              arena.classList.add("is-pseudo-fs");
              syncFullscreenState();
            });
          }
          fsFallbackTimer = setTimeout(function () {
            if (document.fullscreenElement !== arena && document.webkitFullscreenElement !== arena) {
              arena.classList.add("is-pseudo-fs");
              syncFullscreenState();
            }
          }, 220);
        } catch (e) {
          arena.classList.add("is-pseudo-fs");
          syncFullscreenState();
        }
      } else {
        arena.classList.add("is-pseudo-fs");
        syncFullscreenState();
      }
    }

    document.addEventListener("fullscreenchange", syncFullscreenState);
    document.addEventListener("webkitfullscreenchange", syncFullscreenState);

    if (fsBtn) {
      fsBtn.addEventListener("click", toggleFullscreen);
    }
    if (fsPosToggleBtn) {
      fsPosToggleBtn.addEventListener("click", function () {
        setFsDrawer(!state.fsDrawerOpen);
      });
    }

    if (fpsLockBtn) {
      fpsLockBtn.addEventListener("click", function () {
        if (!state.engine && !state.loading3d) {
          boot3D("walk");
          return;
        }
        if (state.engine) state.engine.togglePointerLock();
      });
    }

    // On-screen Walk D-Pad (Touch & Mouse hold)
    var walkPadBtns = root.querySelectorAll("[data-dm-move]");
    Array.prototype.forEach.call(walkPadBtns, function (btn) {
      var dir = btn.getAttribute("data-dm-move");
      function startMove(e) {
        e.preventDefault();
        if (!state.engine && !state.loading3d) boot3D("walk");
        if (state.engine) state.engine.setVirtualKey(dir, true);
        btn.classList.add("is-pressed");
      }
      function stopMove() {
        if (state.engine) state.engine.setVirtualKey(dir, false);
        btn.classList.remove("is-pressed");
      }
      btn.addEventListener("pointerdown", startMove);
      btn.addEventListener("pointerup", stopMove);
      btn.addEventListener("pointerleave", stopMove);
      btn.addEventListener("pointercancel", stopMove);
    });

    // POS Toolbar buttons
    if (scanBtn) {
      scanBtn.addEventListener("click", function () {
        for (var tries = 0; tries < PRODUCTS.length; tries++) {
          var p = PRODUCTS[state.scanCursor % PRODUCTS.length];
          state.scanCursor++;
          if (state.stockLeft[p.id] >= p.qtyStep - 0.001) {
            addProductToCart(p.id, "scan");
            if (state.engine) state.engine.focusProductBriefly(p);
            return;
          }
        }
      });
    }

    if (clearBtn) clearBtn.addEventListener("click", clearCart);
    if (checkoutBtn) checkoutBtn.addEventListener("click", completeCheckout);

    if (newSaleBtn) {
      newSaleBtn.addEventListener("click", function () {
        if (receiptBox) receiptBox.hidden = true;
        state.lastOrder = null;
        if (state.isFullscreen) setFsDrawer(false);
        if (state.engine) state.engine.setCameraPreset("walk");
        setActiveCamButton("walk");
        hideExitCard();
        updateExitCard();
      });
    }

    // Payment method buttons
    var payBtns = root.querySelectorAll("[data-dm-pay]");
    Array.prototype.forEach.call(payBtns, function (btn) {
      btn.addEventListener("click", function () {
        state.payMethod = btn.getAttribute("data-dm-pay") || "card";
        Array.prototype.forEach.call(payBtns, function (b) {
          var on = b === btn;
          b.classList.toggle("is-on", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
        renderCart();
        if (state.engine) state.engine.updatePosDisplay(computeTotals());
      });
    });

    // Quick shelf category filter buttons
    var filterBtns = root.querySelectorAll("[data-dm-filter]");
    Array.prototype.forEach.call(filterBtns, function (btn) {
      btn.addEventListener("click", function () {
        state.filter = btn.getAttribute("data-dm-filter") || "all";
        Array.prototype.forEach.call(filterBtns, function (b) {
          var on = b === btn;
          b.classList.toggle("is-on", on);
          b.setAttribute("aria-pressed", on ? "true" : "false");
        });
        renderQuickShelf();
        if (state.filter !== "all" && state.engine) {
          state.engine.setCameraPreset(state.filter);
          setActiveCamButton(state.filter);
        }
      });
    });

    function setActiveCamButton(camKey) {
      state.activePreset = camKey;
      var camBtns = root.querySelectorAll("[data-dm-cam]");
      Array.prototype.forEach.call(camBtns, function (b) {
        var on = b.getAttribute("data-dm-cam") === camKey;
        b.classList.toggle("is-on", on);
        b.setAttribute("aria-pressed", on ? "true" : "false");
      });
    }

    var camBtns = root.querySelectorAll("[data-dm-cam]");
    Array.prototype.forEach.call(camBtns, function (btn) {
      btn.addEventListener("click", function () {
        var key = btn.getAttribute("data-dm-cam") || "walk";
        setActiveCamButton(key);
        if (!state.engine && !state.loading3d) {
          boot3D(key);
        } else if (state.engine) {
          state.engine.setCameraPreset(key);
        }
      });
    });

    // Seed 1 starter product in the carried basket so visitor immediately sees an item inside their 3D basket!
    state.cart.set("milk", 1);
    state.stockLeft["milk"] -= 1;
    renderQuickShelf();
    renderCart();

    // Language & Theme live listeners
    window.addEventListener("mx-lang-change", function () {
      renderQuickShelf();
      renderCart();
      renderInspectHud();
      updateCarryBtn();
      updateViewBtn();
      updateExitCard();
      syncFullscreenState();
      if (state.engine) {
        state.engine.refreshLocale();
        state.engine.updatePosDisplay(computeTotals());
      }
    });

    window.addEventListener("mx-theme-change", function () {
      if (state.engine) state.engine.refreshTheme();
    });

    function isViewportOnScreen() {
      if (!viewport) return false;
      var r = viewport.getBoundingClientRect();
      return r.height > 0 && r.top < window.innerHeight * 0.65 && r.bottom > window.innerHeight * 0.35;
    }

    // Global keyboard shortcuts when inside or viewing Demo Market
    window.addEventListener("keydown", function (e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      var activeTag = document.activeElement ? document.activeElement.tagName : "";
      if (activeTag === "INPUT" || activeTag === "TEXTAREA" || activeTag === "SELECT") return;
      var focusedInDemo = state.isFullscreen || (document.pointerLockElement && root.contains(document.pointerLockElement)) || (document.activeElement && root.contains(document.activeElement));
      var onScreen = focusedInDemo || state.heldProductId !== null || isViewportOnScreen();
      if (!onScreen) return;

      var k = e.key.toLowerCase();
      if (k === "f") {
        e.preventDefault();
        toggleFullscreen();
      } else if ((k === " " || (k === "enter" && document.activeElement !== putBackBtn)) && state.heldProductId) {
        e.preventDefault();
        putHeldProductIntoBasket();
      } else if ((k === "q" || k === "backspace") && state.heldProductId) {
        e.preventDefault();
        returnHeldProductToShelf();
      } else if (k === "escape") {
        if (state.heldProductId) {
          returnHeldProductToShelf();
        } else if (arena.classList.contains("is-pseudo-fs")) {
          arena.classList.remove("is-pseudo-fs");
          syncFullscreenState();
        }
      } else if (k === "e") {
        e.preventDefault();
        if (state.heldProductId) {
          putHeldProductIntoBasket();
        } else if (state.engine) {
          state.engine.interactAimed();
        }
      } else if (k === "c" && state.cart.size > 0) {
        e.preventDefault();
        completeCheckout();
      } else if (k === "l" && state.engine) {
        e.preventDefault();
        state.engine.togglePointerLock();
      } else if (k === "v") {
        e.preventDefault();
        toggleViewMode();
      }
    });

    // Boot 3D WebGL Engine lazily
    function boot3D(initialCam) {
      if (state.engine || state.loading3d) return;
      state.loading3d = true;
      dmPrefetchPeople(true); // odamlar yuklanishi Three.js importi bilan parallel boshlanadi
      if (fpsBadge) fpsBadge.textContent = UI_TEXT[getLang()].loading3d;

      dmLoadThree()
        .then(function (THREE) {
          state.engine = createThreeSupermarket(THREE, {
            viewport: viewport,
            canvasWrap: canvasWrap,
            tooltip: tooltip,
            crosshair: crosshair,
            fpsLockBtn: fpsLockBtn,
            fpsBadge: fpsBadge,
            getProductState: function (id) {
              return {
                stockLeft: state.stockLeft[id],
                inCart: state.cart.get(id) || 0
              };
            },
            getHeldId: function () {
              return state.heldProductId;
            },
            onGrabProduct: function (id) {
              grabProductForInspect(id);
            },
            onPutHeldIntoBasket: function () {
              putHeldProductIntoBasket();
            },
            onQuickAddProduct: function (id) {
              addProductToCart(id, "3d");
            },
            onTriggerCheckout: function () {
              if (state.cart.size > 0 || state.heldProductId) {
                completeCheckout();
              } else if (state.isFullscreen) {
                setFsDrawer(true);
              }
            },
            onPointerLockToast: function () {
              showToastText(UI_TEXT[getLang()].fpsUnlockHint);
            },
            onOutsideChange: function (outside) {
              handleOutsideChange(outside);
            },
            onModeChanged: function (modeKey) {
              setActiveCamButton(modeKey);
            }
          });
          if (poster) poster.classList.add("is-hidden");
          state.engine.setActive(state.inViewport || state.isFullscreen);
          state.engine.setThirdPerson(state.thirdPerson);
          state.engine.setCarryMode(state.carryMode);
          state.engine.syncStockVisuals();
          state.engine.syncCarriedBasket(getBasketUnitList());
          state.engine.updatePosDisplay(computeTotals());
          if (initialCam) state.engine.setCameraPreset(initialCam);
        })
        .catch(function () {
          state.loading3d = false;
          if (fpsBadge) fpsBadge.textContent = UI_TEXT[getLang()].fallback2d;
          if (poster) poster.classList.add("is-fallback");
        });
    }

    if (startBtn) {
      startBtn.addEventListener("click", function () {
        boot3D(state.activePreset);
      });
    }

    var reducedMotion = false;
    try {
      reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch (e) {}

    if ("IntersectionObserver" in window) {
      var visObserver = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          state.inViewport = entry.isIntersecting;
          if (entry.isIntersecting && !reducedMotion && !state.engine && !state.loading3d) {
            boot3D(state.activePreset);
          }
          if (state.engine) state.engine.setActive(entry.isIntersecting || state.isFullscreen);
        });
      }, { rootMargin: "240px 0px", threshold: 0.02 });
      visObserver.observe(viewport || root);
    } else if (!reducedMotion) {
      state.inViewport = true;
      boot3D(state.activePreset);
    }

    // Sahifa yuklanib bo'lgach bo'sh paytda eng kerakli odamlarni oldindan yuklab qo'yamiz
    // (foydalanuvchi 3D ni ishga tushirganda o'yinchi/kassirlar darhol tayyor bo'lsin).
    var dmWarmStarted = false;
    function warmDemoPeople() {
      if (dmWarmStarted || dmLiteGpu()) return;
      dmWarmStarted = true;
      // 1-bosqich: darhol eng zarur kichik paket (o'yinchi/kassirlar + animatsiya) va Three moduli
      if ("requestIdleCallback" in window) window.requestIdleCallback(function () {
        dmPrefetchPeople(false);
        dmLoadThree().catch(function () {});
      }, { timeout: 2500 });
      else setTimeout(function () {
        dmPrefetchPeople(false);
        dmLoadThree().catch(function () {});
      }, 1200);
      // 2-bosqich: sahifa tinchigach qolgan odamlar, GLTF yuklagich va mashina GLB'lari fonda
      // yuklanadi — 3D ko'rinishga kelganda hammasi allaqachon keshda bo'ladi (GPU yuki yo'q).
      var fullWarm = function () {
        if (!dmCanPrefetchAll()) return;
        if ("requestIdleCallback" in window) window.requestIdleCallback(function () {
          dmPrefetchPeople(true);
          dmPrefetchCars();
          dmLoadGltf().catch(function () {});
        }, { timeout: 3000 });
        else setTimeout(function () {
          dmPrefetchPeople(true);
          dmPrefetchCars();
          dmLoadGltf().catch(function () {});
        }, 1200);
      };
      setTimeout(fullWarm, 700);
    }
    if (document.readyState === "complete") warmDemoPeople();
    else {
      window.addEventListener("load", warmDemoPeople, { once: true });
      setTimeout(warmDemoPeople, 800); // load sekinlashsa ham asosiy paket oldin boshlansin
    }
  }

  // ===========================================================================
  // THREE.JS FIRST-PERSON SUPERMARKET + CARRIED BASKET + 3D HAND INSPECTION
  // ===========================================================================
  function createThreeSupermarket(THREE, hooks) {
    var wrap = hooks.canvasWrap;
    var viewport = hooks.viewport;
    var tooltip = hooks.tooltip;
    var crosshair = hooks.crosshair;
    var fpsLockBtn = hooks.fpsLockBtn;
    var fpsBadge = hooks.fpsBadge;

    var testCanvas = document.createElement("canvas");
    var gl = testCanvas.getContext("webgl2") || testCanvas.getContext("webgl");
    if (!gl) throw new Error("WebGL unavailable");

    var renderer = new THREE.WebGLRenderer({
      antialias: true,
      powerPreference: "high-performance",
      alpha: false,
      stencil: false
    });
    // Kuchsiz qurilma (telefon / tor oyna): soya xaritasi kichik, pol aksi va yakuniy ishlov o'chiq
    var liteGpu = dmLiteGpu();
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, liteGpu ? 1.5 : 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.0;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap; // `shadow.radius` shu turda ishlaydi — yumshoq soya
    renderer.shadowMap.autoUpdate = false; // kadrga bir marta — `tick` o'zi so'raydi
    wrap.replaceChildren(renderer.domElement);

    var maxAniso = Math.min(8, renderer.capabilities.getMaxAnisotropy() || 1);

    var scene = new THREE.Scene();
    var camera = new THREE.PerspectiveCamera(56, 16 / 10, 0.08, 70);
    camera.rotation.order = "YXZ";
    scene.add(camera);

    // Shared Geometry Cache (120+ FPS: avoids duplicating thousands of GPU buffers across 810+ products & 25 people)
    var geoCache = {};
    function getBoxGeo(w, h, d) {
      var k = "b:" + w + ":" + h + ":" + d;
      if (!geoCache[k]) geoCache[k] = new THREE.BoxGeometry(w, h, d);
      return geoCache[k];
    }
    function getCylGeo(rt, rb, h, seg) {
      var s = seg || 12;
      var k = "c:" + rt + ":" + rb + ":" + h + ":" + s;
      if (!geoCache[k]) geoCache[k] = new THREE.CylinderGeometry(rt, rb, h, s);
      return geoCache[k];
    }
    function getSphGeo(r, ws, hs) {
      var w = ws || 14, h = hs || 10;
      var k = "s:" + r + ":" + w + ":" + h;
      if (!geoCache[k]) geoCache[k] = new THREE.SphereGeometry(r, w, h);
      return geoCache[k];
    }
    function getConeGeo(r, h, seg) {
      var s = seg || 4;
      var k = "k:" + r + ":" + h + ":" + s;
      if (!geoCache[k]) geoCache[k] = new THREE.ConeGeometry(r, h, s);
      return geoCache[k];
    }
    function getTorGeo(r, t, rs, ts) {
      var k = "t:" + r + ":" + t + ":" + rs + ":" + ts;
      if (!geoCache[k]) geoCache[k] = new THREE.TorusGeometry(r, t, rs, ts);
      return geoCache[k];
    }

    var reducedMotion = false;
    try {
      reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    } catch (e) {}

    // Shipdagi LED chiziqlar: yo'laklar ustidan zal bo'ylab (x o'qi) o'tadi
    var LIGHT_ROWS = [-7.0, -3.4, 0.9, 3.9, 7.2, 10.2, 13.2, 16.5, 19.1];

    // Muhit xaritasi (0 KB HDR): zalning o'zi — oq ship, LED chiziqlar, devorlar, pol.
    // Ko'z balandligidan olinadi, shuning uchun yaltiroq sirtlarda haqiqiy chiroqlar aks etadi.
    (function buildEnvironment() {
      var envScene = new THREE.Scene();
      var boxGeo = new THREE.BoxGeometry(1, 1, 1);
      var mats = [];
      function slab(x, y, z, sx, sy, sz, hex, k) {
        var m = new THREE.MeshBasicMaterial({ color: hex, side: THREE.DoubleSide });
        m.color.multiplyScalar(k);
        mats.push(m);
        var mesh = new THREE.Mesh(boxGeo, m);
        mesh.position.set(x, y, z);
        mesh.scale.set(sx, sy, sz);
        envScene.add(mesh);
      }
      slab(0, 2.56, ROOM_MID, 44, 0.1, ROOM_LEN, 0xf4f1ea, 1.0);     // ship
      slab(0, -1.66, ROOM_MID, 44, 0.1, ROOM_LEN, 0xcbc4b6, 0.62);   // pol
      slab(0, 0.45, -9.7, 44, 4.3, 0.1, 0xefece4, 0.82);
      slab(0, 0.45, FRONT_Z + 0.1, 44, 4.3, 0.1, 0xdde8f2, 0.95); // old devor: vitrina, kun yorug'i
      slab(-21.7, 0.45, ROOM_MID, 0.1, 4.3, ROOM_LEN, 0xe8f0f4, 0.86);
      slab(21.7, 0.45, ROOM_MID, 0.1, 4.3, ROOM_LEN, 0xf1ece2, 0.86);
      LIGHT_ROWS.forEach(function (lz) { slab(0, 2.5, lz, 39, 0.02, 0.3, 0xfffaf0, 16); });
      [6, 9, 12].forEach(function (rz) { slab(0, -0.6, rz - 0.32, 37, 2.1, 0.9, 0xb9b4a8, 0.5); }); // gondola qatorlari

      var pmrem = new THREE.PMREMGenerator(renderer);
      scene.environment = pmrem.fromScene(envScene, 0.03).texture;
      boxGeo.dispose();
      mats.forEach(function (m) { m.dispose(); });
      pmrem.dispose();
    })();

    var hemiLight = new THREE.HemisphereLight(0xffffff, 0xd6cebf, 0.4);
    scene.add(hemiLight);

    // Ikki yo'nalishli asosiy yorug'lik: biri old-o'ngdan, biri orqa-chapdan — gondolaning ikkala
    // yuzi ham yoritiladi, polka ostida va pol ustida yumshoq soya tushadi.
    var STORE_BOX = new THREE.Box3(new THREE.Vector3(-22, 0, BACK_Z), new THREE.Vector3(22, 4.2, FRONT_Z));
    var shadowRes = liteGpu ? 1024 : 2048;
    function makeKeyLight(hex, intensity, px, py, pz) {
      var light = new THREE.DirectionalLight(hex, intensity);
      light.position.set(px, py, pz);
      light.target.position.set(0, 0, 4);
      light.castShadow = true;
      light.shadow.mapSize.set(shadowRes, shadowRes);
      light.shadow.bias = -0.0005;
      light.shadow.normalBias = 0.03;
      light.shadow.radius = 2.4;
      // Soya kamerasi zal qutisiga aniq moslanadi (ortiqcha joyga piksel ketmaydi)
      var probe = new THREE.OrthographicCamera();
      probe.position.copy(light.position);
      probe.lookAt(light.target.position);
      probe.updateMatrixWorld();
      var inv = probe.matrixWorld.clone().invert();
      var lo = new THREE.Vector3(Infinity, Infinity, Infinity);
      var hi = new THREE.Vector3(-Infinity, -Infinity, -Infinity);
      var corner = new THREE.Vector3();
      for (var ci = 0; ci < 8; ci++) {
        corner.set(ci & 1 ? STORE_BOX.max.x : STORE_BOX.min.x, ci & 2 ? STORE_BOX.max.y : STORE_BOX.min.y,
                   ci & 4 ? STORE_BOX.max.z : STORE_BOX.min.z).applyMatrix4(inv);
        lo.min(corner);
        hi.max(corner);
      }
      var sc = light.shadow.camera;
      sc.left = lo.x - 0.5; sc.right = hi.x + 0.5;
      sc.bottom = lo.y - 0.5; sc.top = hi.y + 0.5;
      sc.near = Math.max(0.5, -hi.z - 1); sc.far = -lo.z + 1;
      sc.updateProjectionMatrix();
      scene.add(light);
      scene.add(light.target);
      return light;
    }
    var keyLight = makeKeyLight(0xfff4e4, 1.25, 7, 17, 17);
    var entranceFillLight = makeKeyLight(0xf1f6ff, 1.05, -7, 17, -9);

    var chillerLight = new THREE.PointLight(0xcfeeff, 1.6, 6.5, 1.8);
    chillerLight.position.set(-3.8, 2.3, -1.0);
    scene.add(chillerLight);

    var bakeryLight = new THREE.PointLight(0xffc98a, 2.4, 7.0, 1.8);
    bakeryLight.position.set(2.85, 2.6, -0.6);
    scene.add(bakeryLight);

    // -------------------------------------------------------------------------
    // Floor + Walls + Storefront Entrance Glass Doors + Ceiling
    // -------------------------------------------------------------------------
    function seeded(seed) { // takrorlanuvchi tasodif — do'kon har yuklashda bir xil
      var st = seed >>> 0;
      return function () { st = (st * 1664525 + 1013904223) >>> 0; return st / 4294967296; };
    }

    // Pol: 60x60 sm sayqallangan keramogranit. Bitta tekstura = 4x4 plitka (2,4 m), takrorlanadi.
    var TILE_REPEAT_X = 44 / 2.4;
    var TILE_REPEAT_Z = ROOM_LEN / 2.4;
    var floorCanvas = document.createElement("canvas");
    floorCanvas.width = 1024;
    floorCanvas.height = 1024;
    var floorTexture = new THREE.CanvasTexture(floorCanvas);
    floorTexture.colorSpace = THREE.SRGBColorSpace;
    floorTexture.wrapS = THREE.RepeatWrapping;
    floorTexture.wrapT = THREE.RepeatWrapping;
    floorTexture.repeat.set(TILE_REPEAT_X, TILE_REPEAT_Z);
    floorTexture.anisotropy = maxAniso;

    function paintFloor(isDark) {
      var ctx = floorCanvas.getContext("2d");
      var rnd = seeded(77);
      var T = 256;
      ctx.fillStyle = isDark ? "#1b1e21" : "#8f897e"; // chok
      ctx.fillRect(0, 0, 1024, 1024);
      for (var ty = 0; ty < 4; ty++) {
        for (var tx = 0; tx < 4; tx++) {
          var x0 = tx * T + 1.5, y0 = ty * T + 1.5, sz = T - 3;
          var tone = Math.round((rnd() - 0.5) * 9);
          var base = (isDark ? 60 : 182) + tone;
          ctx.fillStyle = isDark
            ? "rgb(" + base + "," + (base + 3) + "," + (base + 7) + ")"
            : "rgb(" + (base + 3) + "," + base + "," + (base - 9) + ")";
          ctx.fillRect(x0, y0, sz, sz);
          ctx.save();
          ctx.beginPath();
          ctx.rect(x0, y0, sz, sz);
          ctx.clip();
          for (var bl = 0; bl < 9; bl++) { // tosh ichidagi bulutsimon dog'lar
            var bx = x0 + rnd() * sz, by = y0 + rnd() * sz, br = 30 + rnd() * 95;
            var grad = ctx.createRadialGradient(bx, by, 0, bx, by, br);
            grad.addColorStop(0, rnd() > 0.5 ? "rgba(255,255,255," + (isDark ? 0.05 : 0.11) + ")"
                                             : "rgba(40,32,24," + (isDark ? 0.16 : 0.07) + ")");
            grad.addColorStop(1, "rgba(0,0,0,0)");
            ctx.fillStyle = grad;
            ctx.fillRect(x0, y0, sz, sz);
          }
          ctx.strokeStyle = isDark ? "rgba(170,180,190,0.09)" : "rgba(120,106,88,0.13)"; // nozik tomirlar
          ctx.lineWidth = 0.8;
          for (var vn = 0; vn < 3; vn++) {
            var vx = x0 + rnd() * sz, vy = y0 + rnd() * sz;
            ctx.beginPath();
            ctx.moveTo(vx, vy);
            for (var vk = 0; vk < 4; vk++) {
              vx += (rnd() - 0.5) * 120;
              vy += (rnd() - 0.5) * 120;
              ctx.lineTo(vx, vy);
            }
            ctx.stroke();
          }
          ctx.restore();
        }
      }
      floorTexture.needsUpdate = true;
    }

    // Yaltiroqlik xaritasi: plitka sayqallangan, chok xira (yashil kanal = g'adir-budurlik)
    var floorRoughCanvas = document.createElement("canvas");
    floorRoughCanvas.width = 256;
    floorRoughCanvas.height = 256;
    (function drawFloorRough() {
      var rc = floorRoughCanvas.getContext("2d");
      var rnd = seeded(19);
      rc.fillStyle = "rgb(225,225,225)";
      rc.fillRect(0, 0, 256, 256);
      for (var ry = 0; ry < 4; ry++) {
        for (var rx = 0; rx < 4; rx++) {
          var v = 26 + Math.round(rnd() * 12);
          rc.fillStyle = "rgb(" + v + "," + v + "," + v + ")";
          rc.fillRect(rx * 64 + 0.6, ry * 64 + 0.6, 62.8, 62.8);
        }
      }
    })();
    var floorRoughTex = new THREE.CanvasTexture(floorRoughCanvas);
    floorRoughTex.wrapS = THREE.RepeatWrapping;
    floorRoughTex.wrapT = THREE.RepeatWrapping;
    floorRoughTex.repeat.set(TILE_REPEAT_X, TILE_REPEAT_Z);
    floorRoughTex.anisotropy = maxAniso;

    // Pol aksi (planar reflection): sahna har kadrda poldan "ko'zgu" kamerasi bilan yarim o'lchamda
    // chiziladi va plitka yaltirog'iga Frenel bo'yicha qo'shiladi. Kuchsiz GPU'da o'chiq.
    var reflectOn = !liteGpu;
    var reflTarget = null;
    var reflCamera = new THREE.PerspectiveCamera();
    var reflUniforms = { tRefl: { value: null }, uReflMatrix: { value: new THREE.Matrix4() }, uReflGain: { value: 0 } };
    if (reflectOn) {
      // Chiroqlarning yorqinligi (1 dan katta) yo'qolmasligi uchun yarim-float; qo'llanmasa oddiy 8 bit
      var reflFloat = renderer.extensions.has("EXT_color_buffer_float") || renderer.extensions.has("EXT_color_buffer_half_float");
      reflTarget = new THREE.WebGLRenderTarget(256, 256, {
        type: reflFloat ? THREE.HalfFloatType : THREE.UnsignedByteType,
        generateMipmaps: true,
        minFilter: THREE.LinearMipmapLinearFilter
      });
      reflUniforms.tRefl.value = reflTarget.texture;
      reflUniforms.uReflGain.value = 2.0; // sayqallangan, mumlangan pol
    }
    var floorMat = new THREE.MeshPhysicalMaterial({
      map: floorTexture,
      roughnessMap: floorRoughTex,
      roughness: 1.0,
      metalness: 0.0,
      envMapIntensity: 0.85,
      specularIntensity: reflectOn ? 0 : 1 // aks yoqilgan bo'lsa yaltiroqni faqat haqiqiy aks beradi
    });
    if (reflectOn) {
      floorMat.onBeforeCompile = function (shader) {
        shader.uniforms.tRefl = reflUniforms.tRefl;
        shader.uniforms.uReflMatrix = reflUniforms.uReflMatrix;
        shader.uniforms.uReflGain = reflUniforms.uReflGain;
        shader.vertexShader = "uniform mat4 uReflMatrix;\nvarying vec4 vReflUv;\n" + shader.vertexShader.replace(
          "#include <project_vertex>",
          "#include <project_vertex>\n  vReflUv = uReflMatrix * modelMatrix * vec4(transformed, 1.0);"
        );
        shader.fragmentShader = "uniform sampler2D tRefl;\nuniform float uReflGain;\nvarying vec4 vReflUv;\n" + shader.fragmentShader.replace(
          "#include <opaque_fragment>",
          [
            "{",
            "  float reflNdv = saturate(dot(normal, normalize(vViewPosition)));",
            "  float reflFres = 0.06 + 0.94 * pow(1.0 - reflNdv, 5.0);",
            "  float reflGloss = 1.0 - roughnessFactor;",
            "  vec3 reflCol = textureLod(tRefl, vReflUv.xy / vReflUv.w, 0.6 + roughnessFactor * 9.0).rgb;",
            "  outgoingLight += reflCol * (reflFres * reflGloss * reflGloss * uReflGain);",
            "}",
            "#include <opaque_fragment>"
          ].join("\n")
        );
      };
    }
    var floorMesh = new THREE.Mesh(new THREE.PlaneGeometry(44, ROOM_LEN), floorMat);
    floorMesh.rotation.x = -Math.PI / 2;
    floorMesh.position.set(0, 0, ROOM_MID);
    floorMesh.receiveShadow = true;
    scene.add(floorMesh);

    // Jihozlar ostidagi yumshoq tutash soya — alohida shaffof qatlam (plitka teksturasi takrorlanadi,
    // soya esa butun zalga bitta). `shadowBlur` ishlatiladi: Safari canvas `filter` ni bilmaydi.
    var floorAoCanvas = document.createElement("canvas");
    floorAoCanvas.width = 1024;
    floorAoCanvas.height = 640;
    (function paintFloorAo() {
      var ctx = floorAoCanvas.getContext("2d");
      var W = 1024, H = 640;
      function ao(worldX, worldZ, widthM, depthM, alpha) {
        var rw = widthM / 44 * W, rh = depthM / ROOM_LEN * H;
        var cx = (worldX + 22) / 44 * W, cy = (worldZ - BACK_Z) / ROOM_LEN * H;
        ctx.save();
        ctx.shadowColor = "rgba(6,8,10," + alpha + ")";
        ctx.shadowBlur = 16;
        ctx.shadowOffsetX = 3000;
        ctx.fillStyle = "#000";
        ctx.fillRect(cx - rw / 2 - 3000, cy - rh / 2, rw, rh);
        ctx.restore();
      }
      ao(-4.65, -1.05, 1.1, 3.4, 0.5);
      ao(-0.55, -1.87, 2.6, 0.75, 0.5);
      ao(2.85, -0.65, 1.9, 2.0, 0.45);
      AISLE_ROWS.forEach(function (row) {
        [[-13.36, 7.9], [-4.45, 7.9], [4.45, 7.9], [13.36, 7.9]].forEach(function (blk) {
          ao(blk[0], row.z - 0.32, blk[1], 1.15, 0.55);
        });
      });
      ao(-21.2, 5.3, 1.0, 18.6, 0.5);
      ao(21.2, 5.3, 1.0, 18.6, 0.5);
      LANE_XS.forEach(function (lx) { ao(lx + 0.05, LANE_Z - 0.07, 1.35, 3.0, 0.5); });
    })();
    var floorAoTex = new THREE.CanvasTexture(floorAoCanvas);
    var floorAoMesh = new THREE.Mesh(
      new THREE.PlaneGeometry(44, ROOM_LEN),
      new THREE.MeshBasicMaterial({ map: floorAoTex, transparent: true, depthWrite: false, toneMapped: false })
    );
    floorAoMesh.rotation.x = -Math.PI / 2;
    floorAoMesh.position.set(0, 0.004, ROOM_MID);
    floorAoMesh.renderOrder = 1;
    scene.add(floorAoMesh);

    // Procedural warm oak wood grain texture for bakery island & architectural wall slats
    var oakCanvas = document.createElement("canvas");
    oakCanvas.width = 256;
    oakCanvas.height = 256;
    (function drawOak() {
      var oc = oakCanvas.getContext("2d");
      oc.fillStyle = "#b9834e";
      oc.fillRect(0, 0, 256, 256);
      for (var oy = 0; oy < 256; oy += 2) {
        var wave = Math.sin(oy * 0.14) * 10 + Math.cos(oy * 0.05) * 8;
        oc.fillStyle = oy % 4 === 0 ? "rgba(86,52,22,0.16)" : "rgba(235,194,136,0.11)";
        oc.fillRect(0, oy, 256, 1.5);
        if (oy % 18 === 0) {
          oc.fillStyle = "rgba(68,38,14,0.14)";
          oc.fillRect(Math.max(0, 60 + wave), oy, 130, 2);
        }
      }
    })();
    var oakTex = new THREE.CanvasTexture(oakCanvas);
    oakTex.colorSpace = THREE.SRGBColorSpace;
    oakTex.wrapS = THREE.RepeatWrapping;
    oakTex.wrapT = THREE.RepeatWrapping;
    oakTex.repeat.set(2, 2);

    var wallMat = new THREE.MeshStandardMaterial({ color: 0xf4f2ec, roughness: 0.82, metalness: 0.02 });
    // Ship pastga qaraydi — unga faqat poldan qaytgan nur tushadi; `emissive` shu qaytgan nurni beradi
    var ceilingMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.96, emissive: 0xffffff, emissiveIntensity: 0.34 });
    var darkMetalMat = new THREE.MeshStandardMaterial({ color: 0x1e262c, roughness: 0.30, metalness: 0.74 });
    var steelMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.20, metalness: 0.90 });
    var oakMat = new THREE.MeshStandardMaterial({ map: oakTex, bumpMap: oakTex, bumpScale: 0.01, color: 0xd4a472, roughness: 0.52, metalness: 0.04 });
    var glassMat = new THREE.MeshPhysicalMaterial({
      color: 0xdbeafe,
      transparent: true,
      opacity: 0.24,
      roughness: 0.04,
      metalness: 0.05,
      clearcoat: 1.0,
      clearcoatRoughness: 0.05,
      envMapIntensity: 1.7
    });

    // Osma ship: 60x60 sm mineral plitalar, T-profil to'ri
    var ceilCanvas = document.createElement("canvas");
    ceilCanvas.width = 256;
    ceilCanvas.height = 256;
    (function drawCeiling() {
      var cc = ceilCanvas.getContext("2d");
      var rnd = seeded(5);
      cc.fillStyle = "#efede7";
      cc.fillRect(0, 0, 256, 256);
      cc.fillStyle = "rgba(110,106,98,0.26)";
      for (var di = 0; di < 1100; di++) cc.fillRect(rnd() * 256, rnd() * 256, 1, 1);
      for (var gl2 = 0; gl2 <= 256; gl2 += 128) {
        cc.fillStyle = "#fbfaf7";
        cc.fillRect(gl2 - 2, 0, 4, 256);
        cc.fillRect(0, gl2 - 2, 256, 4);
        cc.fillStyle = "rgba(50,48,44,0.3)";
        cc.fillRect(gl2 + 2, 0, 1, 256);
        cc.fillRect(0, gl2 + 2, 256, 1);
      }
    })();
    var ceilTex = new THREE.CanvasTexture(ceilCanvas);
    ceilTex.colorSpace = THREE.SRGBColorSpace;
    ceilTex.wrapS = THREE.RepeatWrapping;
    ceilTex.wrapT = THREE.RepeatWrapping;
    ceilTex.repeat.set(44 / 1.2, ROOM_LEN / 1.2);
    ceilTex.anisotropy = maxAniso;
    ceilingMat.map = ceilTex;
    ceilingMat.emissiveMap = ceilTex;

    var ceilingMesh = new THREE.Mesh(new THREE.PlaneGeometry(44, ROOM_LEN), ceilingMat);
    ceilingMesh.rotation.x = Math.PI / 2;
    ceilingMesh.position.set(0, 4.12, ROOM_MID);
    scene.add(ceilingMesh);

    var backWall = new THREE.Mesh(new THREE.BoxGeometry(44, 4.2, 0.2), wallMat);
    backWall.position.set(0, 2.1, -9.6);
    scene.add(backWall);

    var leftWall = new THREE.Mesh(new THREE.BoxGeometry(0.2, 4.2, ROOM_LEN), wallMat);
    leftWall.position.set(-21.6, 2.1, ROOM_MID);
    scene.add(leftWall);

    var rightWall = new THREE.Mesh(new THREE.BoxGeometry(0.2, 4.2, ROOM_LEN), wallMat);
    rightWall.position.set(21.6, 2.1, ROOM_MID);
    scene.add(rightWall);

    // Front Storefront Entrance Wall + Panoramic Glass Doors (behind player at z = FRONT_Z)
    var frontHeader = new THREE.Mesh(new THREE.BoxGeometry(43.0, 1.3, 0.22), darkMetalMat);
    frontHeader.position.set(0, 3.55, FRONT_Z);
    scene.add(frontHeader);

    [-12.5, 12.5].forEach(function (fx) {
      var sideWall = new THREE.Mesh(new THREE.BoxGeometry(19.0, 2.9, 0.2), wallMat);
      sideWall.position.set(fx, 1.45, FRONT_Z);
      scene.add(sideWall);
    });

    // Kirish: chap yarmi qo'zg'almas oyna, o'ng yarmi — ikki tabaqali suriladigan eshik
    // (o'yinchi ham, xaridorlar ham yaqinlashsa ochiladi — `tick` / `simDoorOpen`)
    var entranceGlass = new THREE.Mesh(new THREE.BoxGeometry(2.6, 2.85, 0.05), glassMat);
    entranceGlass.position.set(-1.3, 1.42, FRONT_Z);
    scene.add(entranceGlass);
    var doorOpen = 0;
    var doorBandMat = new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.38, metalness: 0.08 });
    var doorHandleMat = new THREE.MeshStandardMaterial({ color: 0xd8dee6, roughness: 0.22, metalness: 0.85 });
    var doorLeaves = [0.65, 1.95].map(function (lx, i) {
      var leaf = new THREE.Mesh(new THREE.BoxGeometry(1.3, 2.85, 0.04), glassMat);
      leaf.position.set(lx, 1.42, FRONT_Z - 0.035);
      var edge = new THREE.Mesh(new THREE.BoxGeometry(0.035, 2.85, 0.05), darkMetalMat);
      edge.position.x = i ? -0.63 : 0.63;
      leaf.add(edge);
      // Eshik oynasidagi brend chizig'i va tortish dastasi (tashqaridan ham ko'rinadi)
      var safety = new THREE.Mesh(getBoxGeo(1.29, 0.055, 0.052), doorBandMat);
      safety.position.set(0, -0.34, 0);
      leaf.add(safety);
      var pull = new THREE.Mesh(getBoxGeo(0.028, 0.42, 0.07), doorHandleMat);
      pull.position.set(i ? -0.56 : 0.56, -0.08, 0.062);
      leaf.add(pull);
      var pullIn = pull.clone();
      pullIn.position.z = -0.062;
      leaf.add(pullIn);
      scene.add(leaf);
      return leaf;
    });
    var pavement = new THREE.Mesh(new THREE.BoxGeometry(6.9, 0.02, 1.0), new THREE.MeshStandardMaterial({ color: 0x8f949a, roughness: 0.95 }));
    pavement.position.set(0, -0.004, FRONT_Z + 0.56);
    pavement.receiveShadow = true;
    scene.add(pavement);

    // Osmon gumbazi: eshikdan chiqqanda 360° osmon (kunduz — quyosh/bulut, kechasi — yulduz/oy)
    var skyCanvas = document.createElement("canvas");
    skyCanvas.width = 1024;
    skyCanvas.height = 512;
    var skyTex = new THREE.CanvasTexture(skyCanvas);
    skyTex.colorSpace = THREE.SRGBColorSpace;
    function paintOutdoorSky(isDark) {
      var sc = skyCanvas.getContext("2d"), W = 1024, H = 512, hz = 282, rnd = seeded(77), i;
      var g = sc.createLinearGradient(0, 0, 0, hz);
      if (isDark) {
        g.addColorStop(0, "#03070f");
        g.addColorStop(0.65, "#0b1628");
        g.addColorStop(1, "#1d2d44");
      } else {
        g.addColorStop(0, "#2f7fc9");
        g.addColorStop(0.55, "#7bbdf0");
        g.addColorStop(1, "#dff0fc");
      }
      sc.fillStyle = g;
      sc.fillRect(0, 0, W, hz + 2);
      // Pastki yarim shar (gorizont ostidan) — yer rangida, gumbaz ko'rinib qolmasin
      var gg = sc.createLinearGradient(0, hz, 0, H);
      gg.addColorStop(0, isDark ? "#141a22" : "#a8adb3");
      gg.addColorStop(1, isDark ? "#0b0f14" : "#7b8188");
      sc.fillStyle = gg;
      sc.fillRect(0, hz, W, H - hz);
      if (isDark) {
        for (i = 0; i < 220; i++) {
          var sx = rnd() * W, sy = rnd() * (hz - 40), sr = rnd() < 0.86 ? 0.9 : 1.7;
          sc.fillStyle = "rgba(230,240,255," + (0.35 + rnd() * 0.6) + ")";
          sc.beginPath(); sc.arc(sx, sy, sr, 0, 6.2832); sc.fill();
        }
        // Oy va yumshoq nurlar
        var mx = W * 0.7, my = 96;
        var mg = sc.createRadialGradient(mx, my, 0, mx, my, 130);
        mg.addColorStop(0, "rgba(214,230,255,0.34)");
        mg.addColorStop(1, "rgba(214,230,255,0)");
        sc.fillStyle = mg;
        sc.fillRect(mx - 140, my - 140, 280, 280);
        sc.fillStyle = "#e8f1ff";
        sc.beginPath(); sc.arc(mx, my, 26, 0, 6.2832); sc.fill();
        sc.fillStyle = isDark ? "#0b1628" : "#fff";
        sc.beginPath(); sc.arc(mx + 11, my - 8, 22, 0, 6.2832); sc.fill();
      } else {
        // Quyosh va yorqin nurlar
        var sunX = W * 0.7, sunY = 108;
        var sg = sc.createRadialGradient(sunX, sunY, 0, sunX, sunY, 190);
        sg.addColorStop(0, "rgba(255,248,214,0.96)");
        sg.addColorStop(0.16, "rgba(255,242,190,0.66)");
        sg.addColorStop(1, "rgba(255,242,190,0)");
        sc.fillStyle = sg;
        sc.fillRect(sunX - 200, sunY - 200, 400, 400);
        sc.fillStyle = "#fffbe6";
        sc.beginPath(); sc.arc(sunX, sunY, 28, 0, 6.2832); sc.fill();
        // Bulutlar
        for (i = 0; i < 11; i++) {
          var cr = 36 + rnd() * 56, cxp = rnd() * W, cyp = 36 + rnd() * 150;
          sc.save();
          sc.translate(cxp, cyp);
          sc.scale(1.9, 0.55);
          var cg = sc.createRadialGradient(0, 0, 0, 0, 0, cr);
          cg.addColorStop(0, "rgba(255,255,255,0.86)");
          cg.addColorStop(0.6, "rgba(255,255,255,0.46)");
          cg.addColorStop(1, "rgba(255,255,255,0)");
          sc.fillStyle = cg;
          sc.fillRect(-cr, -cr, cr * 2, cr * 2);
          sc.restore();
        }
      }
      skyTex.needsUpdate = true;
    }
    paintOutdoorSky(false);
    var skyDome = new THREE.Mesh(
      new THREE.SphereGeometry(44, 32, 18),
      new THREE.MeshBasicMaterial({ map: skyTex, side: THREE.BackSide, fog: false, depthWrite: false })
    );
    skyDome.position.set(0, 0, 12);
    skyDome.renderOrder = -20;
    scene.add(skyDome);

    [-2.6, 0, 2.6].forEach(function (fx) {
      var doorFrameMid = new THREE.Mesh(new THREE.BoxGeometry(0.06, 2.85, 0.09), darkMetalMat);
      doorFrameMid.position.set(fx, 1.42, FRONT_Z);
      scene.add(doorFrameMid);
    });

    var welcomeMat = new THREE.Mesh(
      new THREE.BoxGeometry(5.2, 0.015, 1.8),
      new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.88 })
    );
    welcomeMat.position.set(0, 0.008, FRONT_Z - 0.95);
    scene.add(welcomeMat);

    // Warm architectural wood slats flush along the back wall (z = -9.46)
    var slatGeo = new THREE.BoxGeometry(0.09, 1.15, 0.08);
    var slatInst = new THREE.InstancedMesh(slatGeo, oakMat, 76);
    var dummy = new THREE.Object3D();
    for (var si = 0; si < 76; si++) {
      dummy.position.set(-10.5 + si * 0.28, 3.32, -9.46);
      dummy.rotation.set(0, 0, 0);
      dummy.scale.set(1, 1, 1);
      dummy.updateMatrix();
      slatInst.setMatrixAt(si, dummy.matrix);
    }
    scene.add(slatInst);

    // TezSavdo Illuminated Wall Brand Sign (mounted on back wall)
    var brandSignCanvas = document.createElement("canvas");
    brandSignCanvas.width = 512;
    brandSignCanvas.height = 128;
    (function drawBrandSign() {
      var c = brandSignCanvas.getContext("2d");
      c.fillStyle = "#11171b";
      c.fillRect(0, 0, 512, 128);
      c.strokeStyle = "#3fc0d4";
      c.lineWidth = 4;
      c.strokeRect(6, 6, 500, 116);
      c.fillStyle = "#0d7490";
      c.fillRect(22, 26, 76, 76);
      dmBrandMark(c, 22, 26, 76);
      c.textAlign = "left";
      c.font = "700 44px system-ui, sans-serif";
      c.fillStyle = "#ffffff";
      c.fillText("Tez", 118, 74);
      var tezW = c.measureText("Tez").width;
      c.fillStyle = "#3fc0d4";
      c.fillText("Savdo Market", 118 + tezW, 74, 380 - tezW);
      c.font = "600 16px monospace";
      c.fillStyle = "#94a3b8";
      c.fillText("POS · SYNC · E-POS · MXMANAGER", 120, 102);
    })();
    var brandTex = new THREE.CanvasTexture(brandSignCanvas);
    brandTex.colorSpace = THREE.SRGBColorSpace;
    brandTex.anisotropy = maxAniso;
    var brandBoard = new THREE.Mesh(
      new THREE.BoxGeometry(3.8, 0.92, 0.08),
      new THREE.MeshStandardMaterial({ map: brandTex, roughness: 0.3, emissive: 0xffffff, emissiveMap: brandTex, emissiveIntensity: 0.42 })
    );
    brandBoard.position.set(0, 3.22, -9.40);
    scene.add(brandBoard);

    // Shipga o'rnatilgan uzluksiz LED chiziqlar (yo'laklar ustida) — ikkita chizish chaqirig'i
    var ledMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(0xfffaf0).multiplyScalar(2.6) });
    var ledFrameMat = new THREE.MeshStandardMaterial({ color: 0xd9dcde, roughness: 0.4, metalness: 0.6 });
    var LED_SEGMENTS = 14;
    var ledStrips = new THREE.InstancedMesh(new THREE.BoxGeometry(2.8, 0.012, 0.2), ledMat, LIGHT_ROWS.length * LED_SEGMENTS);
    var ledFrames = new THREE.InstancedMesh(new THREE.BoxGeometry(2.88, 0.02, 0.28), ledFrameMat, LIGHT_ROWS.length * LED_SEGMENTS);
    var ledDummy = new THREE.Object3D();
    LIGHT_ROWS.forEach(function (lz, ri) {
      for (var ls = 0; ls < LED_SEGMENTS; ls++) {
        ledDummy.position.set(-19.5 + ls * 3.0, 4.106, lz);
        ledDummy.updateMatrix();
        ledStrips.setMatrixAt(ri * LED_SEGMENTS + ls, ledDummy.matrix);
        ledDummy.position.y = 4.114;
        ledDummy.updateMatrix();
        ledFrames.setMatrixAt(ri * LED_SEGMENTS + ls, ledDummy.matrix);
      }
    });
    scene.add(ledStrips);
    scene.add(ledFrames);

    // Hanging Department Signboards
    var signEntries = [];
    var signCoords = [
      [-4.22, 3.12, -1.05, Math.PI / 2],
      [-0.55, 3.05, -1.75, 0],
      [2.85, 3.05, -0.65, 0],
      [10, 3.05, 13.55, 0],
      [-12, 3.15, 5.55, 0],
      [0, 3.15, 5.55, 0],
      [12, 3.15, 5.55, 0],
      [0, 3.15, 11.55, 0],
      [3.4, 3.05, FRONT_Z - 1.5, Math.PI / 2] // chiqish yo'lagi ustida, eshik yonida — kassadan kelayotganga qarab
    ];
    for (var sIdx = 0; sIdx < signCoords.length; sIdx++) {
      var sc = document.createElement("canvas");
      sc.width = 512;
      sc.height = 96;
      var st = new THREE.CanvasTexture(sc);
      st.colorSpace = THREE.SRGBColorSpace;
      st.anisotropy = maxAniso;
      var sm = new THREE.MeshStandardMaterial({ map: st, roughness: 0.35, metalness: 0.1 });
      var sb = new THREE.Mesh(new THREE.BoxGeometry(1.75, 0.32, 0.05), sm);
      sb.position.set(signCoords[sIdx][0], signCoords[sIdx][1], signCoords[sIdx][2]);
      sb.rotation.y = signCoords[sIdx][3];
      scene.add(sb);

      for (var wx = -0.65; wx <= 0.66; wx += 1.3) {
        var wire = new THREE.Mesh(new THREE.CylinderGeometry(0.008, 0.008, 0.85), steelMat);
        wire.position.set(
          signCoords[sIdx][0] + (signCoords[sIdx][3] ? 0 : wx),
          3.62,
          signCoords[sIdx][2] + (signCoords[sIdx][3] ? wx : 0)
        );
        scene.add(wire);
      }
      signEntries.push({ canvas: sc, tex: st, index: sIdx });
    }

    // Eshik ustidagi yashil «CHIQISH →» belgisi (zal tomondan ko'rinadi)
    var exitSignCanvas = document.createElement("canvas");
    exitSignCanvas.width = 512;
    exitSignCanvas.height = 96;
    var exitSignTex = new THREE.CanvasTexture(exitSignCanvas);
    exitSignTex.colorSpace = THREE.SRGBColorSpace;
    exitSignTex.anisotropy = maxAniso;
    var exitSignBoard = new THREE.Mesh(
      new THREE.PlaneGeometry(2.05, 0.36),
      new THREE.MeshBasicMaterial({ map: exitSignTex })
    );
    exitSignBoard.rotation.y = Math.PI;
    exitSignBoard.position.set(1.3, 3.04, FRONT_Z - 0.16);
    scene.add(exitSignBoard);

    function paintSigns() {
      var labels = UI_TEXT[getLang()].signs;
      signEntries.forEach(function (entry) {
        var c = entry.canvas.getContext("2d");
        c.fillStyle = "#12191e";
        c.fillRect(0, 0, 512, 96);
        c.fillStyle = "#0d7490";
        c.fillRect(0, 0, 14, 96);
        c.strokeStyle = "#2b3942";
        c.lineWidth = 3;
        c.strokeRect(2, 2, 508, 92);
        c.fillStyle = "#f1f5f9";
        c.font = "700 24px system-ui, sans-serif";
        c.textBaseline = "middle";
        c.fillText(labels[entry.index] || "", 32, 49);
        entry.tex.needsUpdate = true;
      });
      var ec = exitSignCanvas.getContext("2d");
      ec.fillStyle = "#12703a";
      ec.fillRect(0, 0, 512, 96);
      ec.fillStyle = "#ffffff";
      ec.fillRect(0, 0, 16, 96);
      ec.strokeStyle = "rgba(255,255,255,0.55)";
      ec.lineWidth = 3;
      ec.strokeRect(3, 3, 506, 90);
      ec.font = "800 34px system-ui, sans-serif";
      ec.textBaseline = "middle";
      ec.fillText(UI_TEXT[getLang()].exitSign, 34, 50);
      exitSignTex.needsUpdate = true;
    }
    paintSigns();

    // -------------------------------------------------------------------------
    // Savdo jihozlari: gondolalar va sovutgich vitrinalar.
    // Hamma qism bir necha InstancedMesh ga yig'iladi — yuzlab polka sanoqli chizish chaqirig'i.
    // -------------------------------------------------------------------------
    var unitBox = new THREE.BoxGeometry(1, 1, 1);
    function Batch(geo, mat, cast, receive) {
      this.geo = geo;
      this.mat = mat;
      this.cast = cast !== false;
      this.receive = receive !== false;
      this.items = [];
    }
    Batch.prototype.add = function (x, y, z, rotY, sx, sy, sz) {
      this.items.push(x, y, z, rotY || 0, sx == null ? 1 : sx, sy == null ? 1 : sy, sz == null ? 1 : sz);
    };
    Batch.prototype.build = function () {
      var n = this.items.length / 7;
      if (!n) return null;
      var mesh = new THREE.InstancedMesh(this.geo, this.mat, n);
      var d = new THREE.Object3D();
      for (var i = 0; i < n; i++) {
        var o = i * 7;
        d.position.set(this.items[o], this.items[o + 1], this.items[o + 2]);
        d.rotation.set(0, this.items[o + 3], 0);
        d.scale.set(this.items[o + 4], this.items[o + 5], this.items[o + 6]);
        d.updateMatrix();
        mesh.setMatrixAt(i, d.matrix);
      }
      mesh.castShadow = this.cast;
      mesh.receiveShadow = this.receive;
      scene.add(mesh);
      return mesh;
    };
    // Jihozning mahalliy o'qlari: x — polka bo'ylab, +z — xaridor tomonga
    function placer(gx, gz, rot) {
      var c = Math.cos(rot), s = Math.sin(rot);
      return function (batch, lx, ly, lz, sx, sy, sz) {
        batch.add(gx + lx * c + lz * s, ly, gz - lx * s + lz * c, rot, sx, sy, sz);
      };
    }

    // Gondola orqa paneli — teshikli metall list
    var panelCanvas = document.createElement("canvas");
    panelCanvas.width = 128;
    panelCanvas.height = 128;
    (function drawPanel() {
      var pc = panelCanvas.getContext("2d");
      pc.fillStyle = "#dedcd5";
      pc.fillRect(0, 0, 128, 128);
      pc.fillStyle = "rgba(70,68,62,0.42)";
      for (var py = 8; py < 128; py += 16) {
        for (var px = 8; px < 128; px += 16) {
          pc.beginPath();
          pc.arc(px, py, 1.7, 0, Math.PI * 2);
          pc.fill();
        }
      }
    })();
    var panelTex = new THREE.CanvasTexture(panelCanvas);
    panelTex.colorSpace = THREE.SRGBColorSpace;
    panelTex.wrapS = THREE.RepeatWrapping;
    panelTex.wrapT = THREE.RepeatWrapping;
    panelTex.repeat.set(10, 8);
    panelTex.anisotropy = maxAniso;
    var panelMat = new THREE.MeshStandardMaterial({ map: panelTex, roughness: 0.7, metalness: 0.1 });
    var shelfMetalMat = new THREE.MeshStandardMaterial({ color: 0xe1e2de, roughness: 0.46, metalness: 0.2 });
    var railMat = new THREE.MeshStandardMaterial({ color: 0xf7f6f2, roughness: 0.5 });
    var kickMat = new THREE.MeshStandardMaterial({ color: 0x2a2e32, roughness: 0.6, metalness: 0.25 });
    var chillerWhiteMat = new THREE.MeshStandardMaterial({ color: 0xf2f3f1, roughness: 0.32, metalness: 0.06 });
    var chillerInnerMat = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.6, emissive: 0xeaf6ff, emissiveIntensity: 0.6 });
    var chillerLedMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(0xeef8ff).multiplyScalar(2.2) });
    var chillerBrandMat = new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.4, metalness: 0.15 });

    var metalB = new Batch(unitBox, shelfMetalMat);
    var panelB = new Batch(unitBox, panelMat);
    var railB = new Batch(unitBox, railMat, false);
    var kickB = new Batch(unitBox, kickMat, false);
    var chWhiteB = new Batch(unitBox, chillerWhiteMat);
    var chBrandB = new Batch(unitBox, chillerBrandMat, false);
    // Vitrina ichi o'z chirog'i bilan yoritiladi — soyabon soyasi tushmasin
    var chInnerB = new Batch(unitBox, chillerInnerMat, false, false);
    var chShelfB = new Batch(unitBox, shelfMetalMat, false, false);
    var chRailB = new Batch(unitBox, railMat, false, false);
    var chLedB = new Batch(unitBox, chillerLedMat, false, false);
    var chGlassB = new Batch(unitBox, glassMat, false, false);

    // Polka yuzlari ro'yxati — keyin shu bo'yicha tovar teriladi
    var shelfFaces = [];
    var GONDOLA_FRONT = [0.2, 0.13, 0.13, 0.13, 0.13];
    var CHILLER_FRONT = [0.25, 0.15, 0.15, 0.15, 0.15];

    function addGondolaFace(gx, gz, rot, withPanel, cat, chunk) {
      var put = placer(gx, gz, rot);
      put(kickB, 0, 0.025, -0.06, 2.5, 0.05, 0.46);
      put(metalB, 0, 0.105, -0.05, 2.54, 0.11, 0.5);
      for (var li = 1; li < SHELF_TOPS.length; li++) {
        put(metalB, 0, SHELF_TOPS[li] - 0.014, -0.085, 2.5, 0.028, 0.43);
      }
      SHELF_TOPS.forEach(function (top, ri) {
        put(railB, 0, top - 0.021, GONDOLA_FRONT[ri] + 0.006, 2.5, 0.042, 0.012);
      });
      if (withPanel) {
        put(panelB, 0, 1.14, -0.32, 2.54, 1.98, 0.03);
        put(metalB, 0, 2.145, -0.32, 2.6, 0.03, 0.08);
        put(metalB, -1.285, 1.08, -0.32, 0.05, 2.16, 0.09);
        put(metalB, 1.285, 1.08, -0.32, 0.05, 2.16, 0.09);
      }
      shelfFaces.push({ x: gx, z: gz, rot: rot, len: 2.46, tops: SHELF_TOPS, front: GONDOLA_FRONT, cat: cat, chunk: chunk, cold: false });
    }

    function addChiller(gx, gz, rot, len, cat, chunk) {
      var put = placer(gx, gz, rot);
      put(kickB, 0, 0.04, -0.14, len - 0.04, 0.08, 1.02);                 // taglik
      put(chWhiteB, 0, 0.245, -0.145, len, 0.33, 1.09);                   // pastki korpus
      put(kickB, 0, 0.425, 0.335, len - 0.06, 0.03, 0.1);                 // sovuq havo panjarasi
      put(metalB, 0, 0.3, 0.405, len, 0.05, 0.025);                       // bamper
      put(chWhiteB, 0, 1.51, -0.52, len, 2.2, 0.34);                      // orqa devor (izolyatsiya)
      put(chInnerB, 0, 1.43, -0.345, len - 0.06, 1.98, 0.012);            // yoritilgan ichki devor
      put(chWhiteB, 0, 2.52, -0.18, len, 0.2, 1.02);                      // soyabon
      put(chBrandB, 0, 2.52, 0.336, len, 0.2, 0.012);                     // soyabon old tasmasi
      put(chLedB, 0, 2.412, 0.24, len - 0.1, 0.014, 0.05);                // soyabon LED
      put(chShelfB, 0, 0.43, -0.04, len - 0.08, 0.02, 0.6);               // pastki tovoq
      put(chRailB, 0, 0.42, CHILLER_FRONT[0] + 0.006, len - 0.08, 0.04, 0.012);
      for (var li = 1; li < CHILLER_TOPS.length; li++) {
        var top = CHILLER_TOPS[li];
        put(chShelfB, 0, top - 0.01, -0.09, len - 0.08, 0.02, 0.48);
        put(chRailB, 0, top - 0.02, CHILLER_FRONT[li] + 0.006, len - 0.08, 0.04, 0.012);
        put(chLedB, 0, top - 0.026, 0.11, len - 0.14, 0.008, 0.016);      // polka ostidagi LED
      }
      [-1, 1].forEach(function (sd) {
        put(chGlassB, sd * (len / 2 - 0.012), 1.42, 0.0, 0.024, 2.0, 0.7);
      });
      shelfFaces.push({ x: gx, z: gz, rot: rot, len: len - 0.14, tops: CHILLER_TOPS, front: CHILLER_FRONT, cat: cat, chunk: chunk, cold: true });
    }

    // Eski zonalar (tez tanlov tovarlari shu yerda): sovutgich va bir tomonlama gondola
    addChiller(-4.55, -1.05, Math.PI / 2, 3.3, "dairy", "c-old");
    addGondolaFace(-0.55, -1.75, 0, true, "grocery", "g-old");

    // Uch uzun qator: har birida 4 blok x 3 seksiya, ikki tomonlama (orqa panel umumiy)
    var AISLE_CATS = [
      [["grocery", "cans", "cans", "drinks"], ["grocery", "grocery", "cans", "drinks"]],
      [["snacks", "grocery", "cans", "drinks"], ["snacks", "snacks", "grocery", "drinks"]],
      [["snacks", "home", "home", "drinks"], ["grocery", "home", "home", "snacks"]]
    ];
    AISLE_ROWS.forEach(function (row, ri) {
      AISLE_UNITS.forEach(function (ux, ui) {
        var blk = Math.floor(ui / 3);
        addGondolaFace(ux, row.z, 0, true, AISLE_CATS[ri][0][blk], "r" + ri + "b" + blk + "f");
        addGondolaFace(ux, row.z - 0.64, Math.PI, false, AISLE_CATS[ri][1][blk], "r" + ri + "b" + blk + "k");
        if (ui % 3 === 0) metalB.add(ux - 1.32, 1.07, row.z - 0.32, 0, 0.03, 2.14, 0.94); // blok chetidagi yon panel
        if (ui % 3 === 2) metalB.add(ux + 1.32, 1.07, row.z - 0.32, 0, 0.03, 2.14, 0.94);
      });
    });

    // Devor bo'ylab sovutgich vitrinalar (ikki tomonda)
    var WALL_CHILLERS = [
      [-2.3, 3.3, "dairy", "drinks"], [1, 3.3, "dairy", "dairy"], [4.3, 3.3, "dairy", "dairy"],
      [7.6, 3.3, "dairy", "drinks"], [10.9, 3.3, "drinks", "dairy"], [13.57, 2.0, "drinks", "drinks"]
    ];
    WALL_CHILLERS.forEach(function (wc, wi) {
      addChiller(-20.83, wc[0], Math.PI / 2, wc[1], wc[2], "cl" + wi);
      addChiller(20.83, wc[0], -Math.PI / 2, wc[1], wc[3], "cr" + wi);
    });

    // -------------------------------------------------------------------------
    // ZONE 3: Bakery & Produce Oak Island + 3D Electronic PLU Scale
    // -------------------------------------------------------------------------
    var islandGroup = new THREE.Group();
    islandGroup.position.set(2.85, 0, -0.65);
    scene.add(islandGroup);

    var islandBase = new THREE.Mesh(new THREE.BoxGeometry(1.72, 0.76, 1.82), oakMat);
    islandBase.position.set(0, 0.38, 0);
    islandGroup.add(islandBase);

    var islandTrim = new THREE.Mesh(new THREE.BoxGeometry(1.82, 0.07, 1.92), darkMetalMat);
    islandTrim.position.set(0, 0.78, 0);
    islandGroup.add(islandTrim);

    var scaleGroup = new THREE.Group();
    scaleGroup.position.set(3.48, 0.82, 0.06);
    scene.add(scaleGroup);

    var scaleBody = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.08, 0.42), darkMetalMat);
    scaleBody.position.y = 0.04;
    scaleGroup.add(scaleBody);

    var scalePan = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.02, 0.34), steelMat);
    scalePan.position.y = 0.095;
    scaleGroup.add(scalePan);

    var scalePole = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, 0.46), steelMat);
    scalePole.position.set(0, 0.28, -0.15);
    scaleGroup.add(scalePole);

    var scaleScreenCanvas = document.createElement("canvas");
    scaleScreenCanvas.width = 256;
    scaleScreenCanvas.height = 96;
    var scaleScreenTex = new THREE.CanvasTexture(scaleScreenCanvas);
    scaleScreenTex.colorSpace = THREE.SRGBColorSpace;
    function paintScaleScreen(text1, text2) {
      var c = scaleScreenCanvas.getContext("2d");
      c.fillStyle = "#061a14";
      c.fillRect(0, 0, 256, 96);
      c.strokeStyle = "#10b981";
      c.lineWidth = 3;
      c.strokeRect(3, 3, 250, 90);
      c.fillStyle = "#34d399";
      c.font = "700 26px monospace";
      c.fillText(text1 || "0.850 kg", 16, 40);
      c.fillStyle = "#a7f3d0";
      c.font = "600 18px monospace";
      c.fillText(text2 || "PLU 104 · MX", 16, 74);
      scaleScreenTex.needsUpdate = true;
    }
    paintScaleScreen("0.000 kg", "TAROZI · PLU");

    var scaleHead = new THREE.Mesh(
      new THREE.BoxGeometry(0.32, 0.13, 0.05),
      new THREE.MeshStandardMaterial({ map: scaleScreenTex, emissive: 0xffffff, emissiveMap: scaleScreenTex, emissiveIntensity: 0.75, roughness: 0.25 })
    );
    scaleHead.position.set(0, 0.52, -0.15);
    scaleHead.rotation.y = -0.35;
    scaleGroup.add(scaleHead);

    // -------------------------------------------------------------------------
    // ZONE 4: TezSavdo POS Checkout Counter (Interactive in 3D!)
    // -------------------------------------------------------------------------
    var posGroup = new THREE.Group();
    posGroup.position.set(LANE_XS[1], 0, LANE_Z);
    // Kassa yo'lagi xaridor oqimi bo'ylab turadi: mahalliy +x — chiqish tomon (dunyo +z),
    // mahalliy +z — xaridor yo'lagi (dunyo -x), kassir mahalliy -z tomonda o'tiradi.
    posGroup.rotation.y = -Math.PI / 2;
    scene.add(posGroup);

    // ---- Kassa peshtaxtasi: rangli laminat korpus, po'lat hoshiyali ust, uzun lenta ----
    var counterMat = new THREE.MeshStandardMaterial({ color: 0xe9e7e1, roughness: 0.52, metalness: 0.08 });
    var counterTopMat = new THREE.MeshStandardMaterial({ color: 0xc2c6ca, roughness: 0.26, metalness: 0.7 });
    var tealMat = new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.3, metalness: 0.06 });
    var plinthMat = new THREE.MeshStandardMaterial({ color: 0x191d22, roughness: 0.62, metalness: 0.1 });
    var rubberMat = new THREE.MeshStandardMaterial({ color: 0x14181d, roughness: 0.84, metalness: 0.03 });
    var whitePlastic = new THREE.MeshStandardMaterial({ color: 0xf2f1ec, roughness: 0.58 });

    function lanePart(geo, mat, x, y, z, parent) {
      var m = new THREE.Mesh(geo, mat);
      m.position.set(x, y, z);
      m.receiveShadow = true;
      (parent || posGroup).add(m);
      return m;
    }
    function laneBox(w, h, d, mat, x, y, z, parent) {
      return lanePart(new THREE.BoxGeometry(w, h, d), mat, x, y, z, parent);
    }
    // Burchaklari yumaloq plita (x0..x1 × ±hz), y0 dan yuqoriga h; `bevel` — yumaloq qirra (po'lat hoshiya)
    function laneSlab(x0, x1, hz, r, y0, h, mat, bevel) {
      var s = new THREE.Shape();
      s.moveTo(x0 + r, -hz);
      s.lineTo(x1 - r, -hz);
      s.absarc(x1 - r, -hz + r, r, -Math.PI / 2, 0, false);
      s.lineTo(x1, hz - r);
      s.absarc(x1 - r, hz - r, r, 0, Math.PI / 2, false);
      s.lineTo(x0 + r, hz);
      s.absarc(x0 + r, hz - r, r, Math.PI / 2, Math.PI, false);
      s.lineTo(x0, -hz + r);
      s.absarc(x0 + r, -hz + r, r, Math.PI, Math.PI * 1.5, false);
      var geo = new THREE.ExtrudeGeometry(s, {
        depth: h, bevelEnabled: !!bevel, bevelSize: bevel || 0, bevelThickness: bevel || 0, bevelSegments: 3, curveSegments: 6
      });
      geo.rotateX(-Math.PI / 2);
      var m = lanePart(geo, mat, 0, y0, 0);
      m.castShadow = true;
      return m;
    }

    laneSlab(-1.4, 1.26, 0.46, 0.12, 0, 0.1, plinthMat);                 // qora tsokol
    laneSlab(-1.44, 1.3, 0.5, 0.15, 0.1, 0.77, tealMat);                 // laminat korpus
    laneSlab(-1.47, 1.33, 0.53, 0.17, 0.8835, 0.02, counterTopMat, 0.014); // po'lat ust (sathi 0.9175)
    // Xaridor tomoni: panel choklari, aravachadan himoya tasmasi
    [-0.16, 0.5].forEach(function (sx) { laneBox(0.008, 0.76, 0.004, plinthMat, sx, 0.485, 0.501); });
    laneBox(1.4, 0.035, 0.012, counterTopMat, 0.5, 0.2, 0.505);
    // Kassir tomoni: oyoq joyi va pul tortmasi
    laneBox(0.8, 0.6, 0.012, plinthMat, 0.45, 0.46, -0.501);
    laneBox(0.44, 0.09, 0.014, counterMat, 0.45, 0.815, -0.506);
    var drawerLock = lanePart(new THREE.CylinderGeometry(0.012, 0.012, 0.012, 10), counterTopMat, 0.45, 0.815, -0.515);
    drawerLock.rotation.x = Math.PI / 2;
    // Korpusdagi brend yozuvi
    (function () {
      var c = document.createElement("canvas");
      c.width = 512;
      c.height = 112;
      var ctx = c.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.font = "800 74px system-ui, -apple-system, 'Segoe UI', sans-serif";
      ctx.textBaseline = "middle";
      ctx.fillText("TezSavdo", 8, 58);
      var tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = maxAniso;
      var logo = lanePart(new THREE.PlaneGeometry(0.5, 0.11), new THREE.MeshStandardMaterial({ map: tex, transparent: true, roughness: 0.45 }), 0.88, 0.6, 0.5015);
      logo.receiveShadow = false;
    })();

    // Konveyer: uzun qora lenta, po'lat yon to'siqlar, uchidagi rolik, skanerga o'tish plitasi
    laneBox(1.24, 0.02, 0.6, rubberMat, -0.72, 0.919, 0);
    [-0.32, 0.32].forEach(function (rz) { laneBox(1.3, 0.034, 0.04, counterTopMat, -0.72, 0.9345, rz); });
    var beltEnd = lanePart(new THREE.CylinderGeometry(0.03, 0.03, 0.68, 14), counterTopMat, -1.355, 0.922, 0);
    beltEnd.rotation.x = Math.PI / 2;
    laneBox(0.1, 0.014, 0.68, counterTopMat, -0.05, 0.9245, 0);
    // «Keyingi xaridor» ajratgichi (uchburchak profil)
    var divider = laneBox(0.05, 0.05, 0.56, tealMat, -0.22, 0.934, 0);
    divider.rotation.z = Math.PI / 4;
    divider.name = "lane-divider";
    // Skaner: stol oynasi + tik oyna (ikki tomonlama) + qizil lazer
    var scanGlassMat = new THREE.MeshStandardMaterial({ color: 0x0b1a1f, roughness: 0.12, metalness: 0.3, emissive: 0x0d3a44, emissiveIntensity: 0.28 });
    laneBox(0.36, 0.05, 0.4, counterTopMat, 0.34, 0.92, 0.02);
    laneBox(0.28, 0.018, 0.3, scanGlassMat, 0.34, 0.95, 0.02);
    laneBox(0.34, 0.2, 0.08, darkMetalMat, 0.34, 1.02, -0.25).castShadow = true;
    laneBox(0.27, 0.14, 0.006, scanGlassMat, 0.34, 1.025, -0.208);
    // Xaridlar tushadigan joy (rezina to'shama)
    laneBox(0.56, 0.004, 0.3, rubberMat, 0.94, 0.9195, 0.0);

    var laserMat = new THREE.MeshBasicMaterial({ color: 0xff2a2a, transparent: true, opacity: 0.0 });
    var laserPlane = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.16, 0.012), laserMat);
    laserPlane.position.set(0.34, 0.985, 0.02);
    posGroup.add(laserPlane);

    // ---- POS monitor (jonli ekran) ----
    var posScreenCanvas = document.createElement("canvas");
    posScreenCanvas.width = 512;
    posScreenCanvas.height = 320;
    var posScreenTex = new THREE.CanvasTexture(posScreenCanvas);
    posScreenTex.colorSpace = THREE.SRGBColorSpace;
    posScreenTex.anisotropy = maxAniso;

    // Xaridor ko'radigan kichik displey (jami summa)
    var custCanvas = document.createElement("canvas");
    custCanvas.width = 256;
    custCanvas.height = 128;
    var custTex = new THREE.CanvasTexture(custCanvas);
    custTex.colorSpace = THREE.SRGBColorSpace;
    custTex.anisotropy = maxAniso;

    function updatePosDisplay(totals) {
      var lang = getLang();
      var txt = UI_TEXT[lang];
      var c = posScreenCanvas.getContext("2d");
      c.fillStyle = "#0b141a";
      c.fillRect(0, 0, 512, 320);
      c.fillStyle = "#0d7490";
      c.fillRect(0, 0, 512, 54);
      c.fillStyle = "#ffffff";
      c.font = "700 22px system-ui, sans-serif";
      c.fillText(txt.posScreenTitle + " · #01", 20, 35);
      c.fillStyle = "#4ade80";
      c.font = "700 16px monospace";
      c.fillText("SYNC · E-POS", 390, 34, 112);

      c.fillStyle = "#94a3b8";
      c.font = "600 20px system-ui, sans-serif";
      c.fillText(txt.posItems + ": " + totals.units, 24, 108);

      c.fillStyle = "#3fc0d4";
      c.font = "700 18px system-ui, sans-serif";
      c.fillText(txt.posTotal, 24, 168);

      c.fillStyle = "#ffffff";
      c.font = "700 46px monospace";
      c.fillText(fmtMoney(totals.payable) + " " + txt.uzs, 24, 226);

      c.fillStyle = "#172630";
      c.fillRect(20, 256, 472, 44);
      c.fillStyle = "#eab308";
      c.font = "600 17px monospace";
      c.fillText("QQS 12%: " + fmtMoney(totals.vat) + "  |  +3%: " + fmtMoney(totals.cashback), 32, 284);
      posScreenTex.needsUpdate = true;

      var cu = custCanvas.getContext("2d");
      cu.fillStyle = "#0b141a";
      cu.fillRect(0, 0, 256, 128);
      cu.fillStyle = "#0d7490";
      cu.fillRect(0, 0, 256, 26);
      cu.fillStyle = "#ffffff";
      cu.font = "700 14px system-ui, sans-serif";
      cu.fillText("TEZSAVDO · KASSA", 12, 18);
      cu.fillStyle = "#94a3b8";
      cu.font = "600 13px system-ui, sans-serif";
      cu.fillText(txt.posTotal, 12, 50);
      cu.fillStyle = "#3fc0d4";
      cu.font = "700 30px monospace";
      cu.fillText(fmtMoney(totals.payable), 12, 86);
      cu.fillStyle = "#4ade80";
      cu.font = "600 12px monospace";
      cu.fillText(String(totals.units) + " " + txt.posItems.toLowerCase(), 12, 112);
      custTex.needsUpdate = true;
      if (simOn) simLanes.forEach(drawLaneScreens);
    }

    // ---- Ikki ekranli POS terminal: bir ekran kassirga, ikkinchisi xaridorga qaragan ----
    var fiscalBox = laneBox(0.22, 0.07, 0.2, darkMetalMat, 0.7, 0.9525, -0.36);   // fiskal modul — terminal tagligi
    laneBox(0.03, 0.012, 0.012, new THREE.MeshBasicMaterial({ color: 0x22c55e }), 0.7, 0.955, -0.257);
    lanePart(new THREE.CylinderGeometry(0.022, 0.028, 0.16, 12), counterTopMat, 0.7, 1.065, -0.36);
    var posHead = new THREE.Group();
    posHead.position.set(0.7, 1.3, -0.36);
    posHead.rotation.y = 0.16;
    posGroup.add(posHead);
    laneBox(0.56, 0.36, 0.05, darkMetalMat, 0, 0, 0, posHead).castShadow = true;
    var posScreenMat = new THREE.MeshStandardMaterial({ map: posScreenTex, emissive: 0xffffff, emissiveMap: posScreenTex, emissiveIntensity: 0.72, roughness: 0.2 });
    lanePart(new THREE.PlaneGeometry(0.5, 0.31), posScreenMat, 0, 0, 0.026, posHead);
    lanePart(new THREE.PlaneGeometry(0.5, 0.31), posScreenMat, 0, 0, -0.026, posHead).rotation.y = Math.PI;

    // Klaviatura
    laneBox(0.3, 0.02, 0.13, darkMetalMat, 0.38, 0.928, -0.36);

    // Chek printeri + chek qog'ozi (balandligi `tick` da: 0.98 + ...)
    laneBox(0.16, 0.14, 0.2, darkMetalMat, 1.0, 0.9875, -0.36);
    var paperReceipt = new THREE.Mesh(
      new THREE.BoxGeometry(0.09, 0.22, 0.006),
      new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.75 })
    );
    paperReceipt.name = "pos-receipt";
    paperReceipt.position.set(1.0, 0.96, -0.36);
    paperReceipt.scale.y = 0.01;
    posGroup.add(paperReceipt);

    // Bank kartasi terminallari (ikkita, tirgakda) va xaridor displeyi — xaridorga qaragan
    var pinCanvas = document.createElement("canvas");
    pinCanvas.width = 96;
    pinCanvas.height = 160;
    (function () {
      var c = pinCanvas.getContext("2d");
      c.fillStyle = "#1b2026";
      c.fillRect(0, 0, 96, 160);
      c.fillStyle = "#1f5a48";
      c.fillRect(9, 9, 78, 48);
      c.fillStyle = "#b9f5dc";
      c.font = "700 14px monospace";
      c.fillText("KARTA", 18, 30);
      c.font = "600 11px monospace";
      c.fillText("PIN ****", 18, 47);
      for (var k = 0; k < 12; k++) {
        c.fillStyle = k === 9 ? "#b0392f" : k === 11 ? "#2f9d58" : k === 10 ? "#c9a227" : "#4a515a";
        c.fillRect(11 + (k % 3) * 26, 68 + Math.floor(k / 3) * 22, 22, 16);
      }
    })();
    var pinTex = new THREE.CanvasTexture(pinCanvas);
    pinTex.colorSpace = THREE.SRGBColorSpace;
    var pinFaceMat = new THREE.MeshStandardMaterial({ map: pinTex, emissive: 0xffffff, emissiveMap: pinTex, emissiveIntensity: 0.22, roughness: 0.4 });
    var pinFaceGeo = new THREE.PlaneGeometry(0.086, 0.15);
    pinFaceGeo.rotateX(-Math.PI / 2);
    var pinStand = new THREE.Group();
    pinStand.position.set(1.08, 0.9175, 0.37);
    posGroup.add(pinStand);
    lanePart(new THREE.CylinderGeometry(0.05, 0.06, 0.012, 14), darkMetalMat, 0, 0.006, 0, pinStand);
    lanePart(new THREE.CylinderGeometry(0.013, 0.013, 0.5, 10), darkMetalMat, 0, 0.25, 0, pinStand);
    var pinDeck = new THREE.Group();
    pinDeck.position.set(0, 0.17, 0.03);
    pinDeck.rotation.x = 0.55;
    pinStand.add(pinDeck);
    laneBox(0.25, 0.012, 0.13, darkMetalMat, 0, 0, 0, pinDeck);
    [-0.062, 0.062].forEach(function (px) {
      laneBox(0.1, 0.032, 0.168, plinthMat, px, 0.022, 0, pinDeck);
      lanePart(pinFaceGeo, pinFaceMat, px, 0.0385, 0, pinDeck);
    });
    laneBox(0.27, 0.155, 0.03, darkMetalMat, 0, 0.47, 0, pinStand).castShadow = true;
    lanePart(
      new THREE.PlaneGeometry(0.24, 0.12),
      new THREE.MeshStandardMaterial({ map: custTex, emissive: 0xffffff, emissiveMap: custTex, emissiveIntensity: 0.6, roughness: 0.25 }),
      0, 0.47, 0.0155, pinStand
    );

    // Paket ilgichi — chiqish tomondagi uchida
    laneBox(0.012, 0.012, 0.5, counterTopMat, 1.325, 0.8, 0);
    [-0.17, 0, 0.17].forEach(function (bz) {
      laneBox(0.014, 0.3, 0.15, whitePlastic, 1.318 + (bz ? 0 : 0.008), 0.64, bz);
    });

    // Lenta yonidagi mayda tovarlar javoni — navbat tomonda (tovarlari pastda, `laneGoods` da)
    [-1.24, -0.2].forEach(function (rx) { laneBox(0.016, 0.66, 0.17, plinthMat, rx, 0.5, 0.585); });
    laneBox(1.04, 0.66, 0.008, plinthMat, -0.72, 0.5, 0.506);
    [0.2, 0.42, 0.64].forEach(function (sy) {
      laneBox(1.02, 0.012, 0.16, counterTopMat, -0.72, sy, 0.585);
      laneBox(1.02, 0.03, 0.006, whitePlastic, -0.72, sy + 0.012, 0.668);
    });

    // Kassir o'rindig'i
    var seatMat = new THREE.MeshStandardMaterial({ color: 0x20262d, roughness: 0.9 });
    lanePart(new THREE.CylinderGeometry(0.23, 0.25, 0.03, 18), plinthMat, 0.45, 0.015, -0.93);
    lanePart(new THREE.CylinderGeometry(0.02, 0.02, 0.42, 10), counterTopMat, 0.45, 0.24, -0.93);
    laneBox(0.4, 0.06, 0.4, seatMat, 0.45, 0.47, -0.93).castShadow = true;
    laneBox(0.37, 0.32, 0.045, seatMat, 0.45, 0.74, -1.135);
    laneBox(0.03, 0.2, 0.03, plinthMat, 0.45, 0.56, -1.15);

    // Qora kvadrat ustun — tepasida kassa raqami (belgi `addLaneSign` da)
    laneBox(0.05, 1.36, 0.05, plinthMat, 1.2, 1.5975, -0.43).castShadow = true;

    // Interactive Hit-box (kassaga yaqinlashib bosilsa — checkout)
    var checkoutHitBox = new THREE.Mesh(
      new THREE.BoxGeometry(1.5, 0.9, 1.0),
      new THREE.MeshBasicMaterial({ visible: false })
    );
    checkoutHitBox.name = "pos-hitbox";
    checkoutHitBox.position.set(0.6, 1.1, 0);
    checkoutHitBox.userData.isCheckout = true;
    checkoutHitBox.userData.laneNum = 2;
    posGroup.add(checkoutHitBox);

    var laneGroups = [];
    var checkoutHitBoxes = [];
    var paperReceipts = [];
    [LANE_XS[0], LANE_XS[2]].forEach(function (laneX) {
      var lane = posGroup.clone(true);
      lane.position.set(laneX, 0, LANE_Z);
      scene.add(lane);
      laneGroups.push(lane);
    });
    laneGroups.push(posGroup);
    laneGroups.sort(function (a, b) { return a.position.x - b.position.x; });
    laneGroups.forEach(function (lane, idx) {
      var hb = lane.getObjectByName("pos-hitbox");
      if (hb) {
        hb.userData = { isCheckout: true, laneNum: idx + 1 };
        checkoutHitBoxes.push(hb);
      }
      var rc = lane.getObjectByName("pos-receipt");
      if (rc) paperReceipts.push(rc);
    });

    // Kassa raqami: ustun tepasidagi yorug' kvadrat belgi (ikki tomondan o'qiladi) + «ochiq» chirog'i
    function addLaneSign(lane, num) {
      var c = document.createElement("canvas");
      c.width = 256;
      c.height = 256;
      var ctx = c.getContext("2d");
      ctx.fillStyle = "#0d7490";
      ctx.fillRect(0, 0, 256, 256);
      ctx.strokeStyle = "rgba(255,255,255,0.55)";
      ctx.lineWidth = 6;
      ctx.strokeRect(13, 13, 230, 230);
      ctx.fillStyle = "#ffffff";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = "800 168px system-ui, -apple-system, 'Segoe UI', sans-serif";
      ctx.fillText(String(num), 128, 116);
      ctx.font = "700 27px system-ui, -apple-system, 'Segoe UI', sans-serif";
      ctx.fillText("KASSA", 128, 214);
      var tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = maxAniso;
      var face = new THREE.MeshStandardMaterial({ map: tex, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 0.5, roughness: 0.4 });
      var sign = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.4, 0.4), [face, face, tealMat, tealMat, tealMat, tealMat]);
      sign.position.set(1.2, 2.4775, -0.43);
      sign.castShadow = true;
      lane.add(sign);
      var lamp = new THREE.Mesh(new THREE.BoxGeometry(0.07, 0.03, 0.4), new THREE.MeshBasicMaterial({ color: 0x35e07f }));
      lamp.position.set(1.2, 2.6925, -0.43);
      lane.add(lamp);
      var queueLine = new THREE.Mesh(
        new THREE.PlaneGeometry(2.6, 0.07),
        new THREE.MeshBasicMaterial({ color: 0x0d7490, transparent: true, opacity: 0.65 })
      );
      queueLine.rotation.x = -Math.PI / 2;
      queueLine.position.set(-0.07, 0.004, 0.82);
      lane.add(queueLine);
    }
    laneGroups.forEach(function (lane, i) { addLaneSign(lane, i + 1); });

    // Navbat to'siqlari (po'lat ustun + ikki qator quvur) — har kassir orqasida va birinchi yo'lak chetida.
    // Hammasi uchta InstancedMesh: ustunlar, tagliklar, quvurlar.
    (function () {
      var xs = LANE_XS.map(function (lx) { return lx + 1.22; });
      xs.push(LANE_XS[0] - 2.08);
      var postZ = [LANE_Z - 1.36, LANE_Z - 0.04, LANE_Z + 1.26];
      var posts = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.021, 0.021, 1, 12), counterTopMat, xs.length * 3);
      var bases = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.085, 0.095, 0.014, 18), counterTopMat, xs.length * 3);
      var railGeo = new THREE.CylinderGeometry(0.015, 0.015, 1, 10);
      railGeo.rotateX(Math.PI / 2);
      var rails = new THREE.InstancedMesh(railGeo, counterTopMat, xs.length * 2);
      var d = new THREE.Object3D();
      xs.forEach(function (bx, bi) {
        postZ.forEach(function (pz, pi) {
          d.position.set(bx, 0.5, pz);
          d.scale.set(1, 1, 1);
          d.updateMatrix();
          posts.setMatrixAt(bi * 3 + pi, d.matrix);
          d.position.y = 0.007;
          d.updateMatrix();
          bases.setMatrixAt(bi * 3 + pi, d.matrix);
        });
        [0.52, 0.95].forEach(function (ry, ri) {
          d.position.set(bx, ry, (postZ[0] + postZ[2]) / 2);
          d.scale.set(1, 1, postZ[2] - postZ[0]);
          d.updateMatrix();
          rails.setMatrixAt(bi * 2 + ri, d.matrix);
        });
      });
      posts.castShadow = true;
      rails.castShadow = true;
      scene.add(posts, bases, rails);

      // Savatlar ustuni — birinchi yo'lak yonida
      var shellGeo = new THREE.CylinderGeometry(0.27, 0.2, 0.2, 4, 1, true);
      shellGeo.rotateY(Math.PI / 4);
      var stack = new THREE.InstancedMesh(shellGeo, new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.42, side: THREE.DoubleSide }), 14);
      [BASKET_STACK[0] - 0.24, BASKET_STACK[0] + 0.24].forEach(function (sx, si) {
        for (var b = 0; b < 7; b++) {
          d.position.set(sx, 0.2 + b * 0.052, BASKET_STACK[1]);
          d.scale.set(1.08, 1, 1.42);
          d.rotation.set(0, (b % 2 ? 0.02 : -0.015) + si * 0.03, 0);
          d.updateMatrix();
          stack.setMatrixAt(si * 7 + b, d.matrix);
        }
      });
      stack.castShadow = true;
      scene.add(stack);
      var dolly = new THREE.Mesh(new THREE.BoxGeometry(0.98, 0.09, 0.62), plinthMat);
      dolly.position.set(BASKET_STACK[0], 0.055, BASKET_STACK[1]);
      scene.add(dolly);
    })();

    // -------------------------------------------------------------------------
    // Product Meshes & Shelf Displays
    // -------------------------------------------------------------------------
    // -------------------------------------------------------------------------
    // Qadoq dizayni: bitta chizuvchi — interaktiv tovarlar ham, polkani to'ldiruvchi tovarlar ham
    // shundan chiqadi (256 birlikli maydon; `PACK_PX` — haqiqiy piksel o'lchami).
    // Turlar: box (old yuz + yon panel), pouch (paket), can / jar (aylana yorliq), bottle (butilka).
    // -------------------------------------------------------------------------
    var PACK_FONT = "system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif";
    function luma(hex) {
      var n = parseInt(hex.slice(1), 16);
      return (0.299 * (n >> 16) + 0.587 * ((n >> 8) & 255) + 0.114 * (n & 255)) / 255;
    }
    function inkFor(hex) { return luma(hex) > 0.6 ? "#1c222a" : "#ffffff"; }
    function fitText(c, text, maxW, px, weight) {
      do {
        c.font = weight + " " + px + "px " + PACK_FONT;
        px -= 1;
      } while (px > 7 && c.measureText(text).width > maxW);
    }
    function drawArt(c, kind, cx, cy, r) {
      var i;
      c.save();
      c.translate(cx, cy);
      if (kind === "grain") {
        c.fillStyle = "#d39a2c";
        for (i = -1; i <= 1; i++) {
          for (var j = 0; j < 4; j++) {
            c.beginPath();
            c.ellipse(i * r * 0.42 + (j % 2 ? 0.1 : -0.1) * r, r * 0.52 - j * r * 0.3, r * 0.1, r * 0.2, (j % 2 ? 0.5 : -0.5), 0, Math.PI * 2);
            c.fill();
          }
        }
      } else if (kind === "leaf") {
        c.fillStyle = "#3d9a48";
        [-0.6, 0.6].forEach(function (a) {
          c.beginPath();
          c.ellipse(Math.sin(a) * r * 0.3, 0, r * 0.26, r * 0.62, a, 0, Math.PI * 2);
          c.fill();
        });
      } else if (kind === "fruit") {
        c.fillStyle = "#f0861a";
        c.beginPath(); c.arc(0, r * 0.1, r * 0.56, 0, Math.PI * 2); c.fill();
        c.fillStyle = "#3d9a48";
        c.beginPath(); c.ellipse(r * 0.2, -r * 0.52, r * 0.12, r * 0.28, 0.9, 0, Math.PI * 2); c.fill();
      } else if (kind === "berry") {
        c.fillStyle = "#b3123f";
        [[-0.3, 0.1], [0.3, 0.05], [0, -0.28], [0.02, 0.38]].forEach(function (q) {
          c.beginPath(); c.arc(q[0] * r, q[1] * r, r * 0.27, 0, Math.PI * 2); c.fill();
        });
      } else if (kind === "drop") {
        c.fillStyle = "#3a9fe4";
        c.beginPath();
        c.moveTo(0, -r * 0.7);
        c.bezierCurveTo(r * 0.75, r * 0.1, r * 0.5, r * 0.72, 0, r * 0.72);
        c.bezierCurveTo(-r * 0.5, r * 0.72, -r * 0.75, r * 0.1, 0, -r * 0.7);
        c.fill();
      } else if (kind === "bean") {
        c.fillStyle = "#5b3421";
        [[-0.3, -0.12, 0.5], [0.3, 0.02, -0.4], [-0.02, 0.42, 1.2]].forEach(function (q) {
          c.beginPath(); c.ellipse(q[0] * r, q[1] * r, r * 0.2, r * 0.32, q[2], 0, Math.PI * 2); c.fill();
        });
      } else if (kind === "chip") {
        [["#e9b13a", -0.2, 0.15, 0.3], ["#f3c95a", 0.2, -0.05, -0.4], ["#f7d87a", -0.02, -0.3, 0.1]].forEach(function (q) {
          c.fillStyle = q[0];
          c.beginPath(); c.ellipse(q[1] * r, q[2] * r, r * 0.52, r * 0.3, q[3], 0, Math.PI * 2); c.fill();
        });
      } else if (kind === "bubble") {
        c.fillStyle = "#6fbdf0";
        [[-0.28, 0.2, 0.34], [0.3, -0.05, 0.26], [-0.05, -0.38, 0.2], [0.22, 0.45, 0.15]].forEach(function (q) {
          c.beginPath(); c.arc(q[0] * r, q[1] * r, q[2] * r, 0, Math.PI * 2); c.fill();
        });
      } else {
        c.fillStyle = "#efb02e";
        c.beginPath();
        for (i = 0; i < 10; i++) {
          var rr = i % 2 ? r * 0.3 : r * 0.68, an = -Math.PI / 2 + i * Math.PI / 5;
          c.lineTo(Math.cos(an) * rr, Math.sin(an) * rr);
        }
        c.fill();
      }
      c.restore();
    }
    // Yorliq: rangli maydon, pastida to'lqinli tasma, o'rtada rasm, tepada so'z, pastda og'irlik
    function drawLabel(c, x, y, w, h, base, accent, word, sub, art) {
      var ink = inkFor(base);
      c.save();
      c.beginPath();
      c.rect(x, y, w, h);
      c.clip();
      c.fillStyle = base;
      c.fillRect(x, y, w, h);
      var sheen = c.createLinearGradient(x, y, x, y + h);
      sheen.addColorStop(0, "rgba(255,255,255,0.16)");
      sheen.addColorStop(0.5, "rgba(255,255,255,0)");
      sheen.addColorStop(1, "rgba(0,0,0,0.1)");
      c.fillStyle = sheen;
      c.fillRect(x, y, w, h);
      var tall = h > w * 0.72;
      c.fillStyle = accent;
      c.beginPath();
      c.moveTo(x, y + h * (tall ? 0.7 : 0.74));
      c.quadraticCurveTo(x + w * 0.5, y + h * (tall ? 0.5 : 0.56), x + w, y + h * (tall ? 0.66 : 0.7));
      c.lineTo(x + w, y + h);
      c.lineTo(x, y + h);
      c.fill();
      if (tall && art) {
        var r = Math.min(w, h) * 0.2;
        c.fillStyle = "rgba(255,255,255,0.94)";
        c.beginPath(); c.arc(x + w * 0.5, y + h * 0.58, r * 1.12, 0, Math.PI * 2); c.fill();
        drawArt(c, art, x + w * 0.5, y + h * 0.58, r);
      }
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillStyle = ink;
      fitText(c, word, w * 0.86, Math.round(Math.min(h * (tall ? 0.15 : 0.34), w * 0.3)), 800);
      c.fillText(word, x + w * 0.5, y + h * (tall ? 0.2 : 0.3));
      if (tall) {
        c.fillStyle = ink === "#ffffff" ? "rgba(255,255,255,0.75)" : "rgba(28,34,42,0.6)";
        c.fillRect(x + w * 0.36, y + h * 0.3, w * 0.28, Math.max(1, h * 0.008));
      }
      if (sub) {
        c.fillStyle = inkFor(accent);
        fitText(c, sub, w * 0.7, Math.round(Math.min(h * 0.09, w * 0.16) + 4), 700);
        c.fillText(sub, x + w * 0.5, y + h * (tall ? 0.9 : 0.86));
      }
      c.restore();
    }
    function paintPack(c, o) {
      var k, cap = o.cap || "#c9cdd2";
      c.textAlign = "center";
      c.textBaseline = "middle";
      if (o.type === "pouch") {
        drawLabel(c, 0, 0, 256, 256, o.base, o.accent, o.word, o.sub, o.art);
        c.fillStyle = "rgba(0,0,0,0.14)";
        c.fillRect(0, 0, 256, 13);
        c.fillRect(0, 243, 256, 13);
        c.fillStyle = "rgba(255,255,255,0.28)";
        for (k = 2; k < 256; k += 6) { c.fillRect(k, 0, 1.4, 13); c.fillRect(k, 243, 1.4, 13); }
      } else if (o.type === "can") {
        for (k = 0; k < 256; k += 128) drawLabel(c, k, 0, 128, 256, o.base, o.accent, o.word, o.sub, o.art);
        c.fillStyle = cap;
        c.fillRect(0, 0, 256, 16);
        c.fillStyle = "#b4b9bf";
        c.fillRect(0, 244, 256, 12);
      } else if (o.type === "jar" || o.type === "bottle") {
        // Shisha / plastik idish: ichidagi mahsulot rangi, ustida yorliq, tepada qopqoq
        c.fillStyle = o.base;
        c.fillRect(0, 0, 256, 256);
        var glass = c.createLinearGradient(0, 0, 128, 0);
        glass.addColorStop(0, "rgba(255,255,255,0)");
        glass.addColorStop(0.3, "rgba(255,255,255,0.3)");
        glass.addColorStop(0.42, "rgba(255,255,255,0)");
        glass.addColorStop(1, "rgba(0,0,0,0.12)");
        for (k = 0; k < 256; k += 128) {
          c.save(); c.translate(k, 0); c.fillStyle = glass; c.fillRect(0, 0, 128, 256); c.restore();
        }
        var ly = o.type === "jar" ? 72 : 96, lh = o.type === "jar" ? 130 : 72;
        for (k = 0; k < 256; k += 128) drawLabel(c, k + 4, ly, 120, lh, o.label || "#ffffff", o.accent, o.word, o.sub, o.type === "jar" ? o.art : null);
        c.fillStyle = cap;
        c.fillRect(0, 0, 256, o.type === "jar" ? 22 : 21);
      } else {
        drawLabel(c, 0, 0, 160, 256, o.base, o.accent, o.word, o.sub, o.art);
        // Yon panel: tarkib jadvali va shtrix-kod (old yuzda emas — haqiqiy qadoqdagidek)
        var ink = inkFor(o.base);
        c.fillStyle = o.base;
        c.fillRect(160, 0, 96, 256);
        c.fillStyle = "rgba(0,0,0,0.1)";
        c.fillRect(160, 0, 96, 256);
        c.fillStyle = ink === "#ffffff" ? "rgba(255,255,255,0.7)" : "rgba(28,34,42,0.55)";
        for (k = 0; k < 9; k++) c.fillRect(172, 26 + k * 13, k % 3 === 2 ? 44 : 70, 3);
        c.fillStyle = "#ffffff";
        c.fillRect(172, 160, 72, 50);
        c.fillStyle = "#14181d";
        for (k = 0; k < 22; k++) c.fillRect(176 + k * 3, 165, (k * 7 + o.word.length) % 3 ? 1.2 : 2.2, 34);
        c.fillRect(176, 202, 64, 3);
      }
    }
    var PACK_PX = liteGpu ? 256 : 512;
    function packTexture(o, px) {
      var cv = document.createElement("canvas");
      cv.width = px;
      cv.height = px;
      var c = cv.getContext("2d");
      c.scale(px / 256, px / 256);
      paintPack(c, o);
      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = Math.min(4, maxAniso);
      return tex;
    }

    // Quti UV: old / orqa yuz — teksturaning chap 62 %, yon yuzlar — o'ng tomondagi panel,
    // tepa / past — panelning bo'sh rangli burchagi.
    function remapBoxUV(geo, pouch) {
      var uv = geo.attributes.uv, idx = geo.index, seen = {};
      geo.groups.forEach(function (grp) {
        var r = grp.materialIndex >= 4 ? [0, 0.622, 0, 1] : (grp.materialIndex >= 2 ? [0.7, 0.74, 0.03, 0.07] : [0.64, 0.99, 0, 1]);
        if (pouch) r = grp.materialIndex >= 4 ? [0, 1, 0, 1] : [0.01, 0.03, 0.02, 0.04];
        for (var i = grp.start; i < grp.start + grp.count; i++) {
          var vi = idx.getX(i);
          if (seen[vi]) continue;
          seen[vi] = 1;
          uv.setXY(vi, r[0] + uv.getX(vi) * (r[1] - r[0]), r[2] + uv.getY(vi) * (r[3] - r[2]));
        }
      });
      geo.clearGroups();
      return geo;
    }
    function packBoxGeo(w, h, d) {
      var key = "pb:" + w + ":" + h + ":" + d;
      if (!geoCache[key]) geoCache[key] = remapBoxUV(new THREE.BoxGeometry(w, h, d), false);
      return geoCache[key];
    }
    // Aylana idishlar: balandligi 1, diametri 1, tagi y = 0; tekstura balandlik bo'yicha yotadi
    function latheUnit(profile, segs) {
      var geo = new THREE.LatheGeometry(profile.map(function (q) { return new THREE.Vector2(q[0], q[1]); }), segs);
      var pos = geo.attributes.position, uv = geo.attributes.uv;
      for (var i = 0; i < pos.count; i++) uv.setY(i, pos.getY(i));
      return geo;
    }
    var roundSegs = liteGpu ? 8 : 10;
    var canUnitGeo = latheUnit([[0, 0], [0.47, 0], [0.5, 0.03], [0.5, 0.93], [0.47, 0.965], [0.47, 1], [0, 1]], roundSegs);
    var jarUnitGeo = latheUnit([[0, 0], [0.46, 0], [0.5, 0.05], [0.5, 0.74], [0.41, 0.86], [0.41, 0.9], [0.44, 0.905], [0.44, 1], [0, 1]], roundSegs);
    var bottleUnitGeo = latheUnit([[0, 0], [0.44, 0], [0.5, 0.04], [0.5, 0.3], [0.47, 0.335], [0.5, 0.37], [0.5, 0.63],
      [0.42, 0.73], [0.2, 0.85], [0.15, 0.885], [0.15, 0.92], [0.185, 0.925], [0.185, 1], [0, 1]], roundSegs);
    var boxUnitGeo = remapBoxUV(new THREE.BoxGeometry(1, 1, 1), false).translate(0, 0.5, 0);
    var pouchUnitGeo;
    var PACK_GEO = { box: boxUnitGeo, pouch: pouchUnitGeo, can: canUnitGeo, jar: jarUnitGeo, bottle: bottleUnitGeo };
    // Javondagi minglab nusxa uchun yengil shakllar: tagi yo'q (polkada ko'rinmaydi), qirralar keskin.
    // Bo'lak — [r, y] nuqtalar zanjiri; bo'laklar orasida normal uzilgan (qopqoq cheti silliqlanmaydi).
    function revolveLite(sections, segs) {
      var pos = [], nor = [], uv = [], idx = [];
      sections.forEach(function (sec) {
        var base = pos.length / 3, n = sec.length;
        var segN = [];
        for (var j = 0; j < n - 1; j++) {
          var dr = sec[j + 1][0] - sec[j][0], dy = sec[j + 1][1] - sec[j][1];
          var l = Math.hypot(dr, dy) || 1;
          segN.push([dy / l, -dr / l]);
        }
        for (var i = 0; i <= segs; i++) {
          var phi = (i / segs) * Math.PI * 2, sn = Math.sin(phi), cs = Math.cos(phi);
          for (var k = 0; k < n; k++) {
            var a = segN[Math.max(0, k - 1)], b = segN[Math.min(n - 2, k)];
            var nr = a[0] + b[0], ny = a[1] + b[1], nl = Math.hypot(nr, ny) || 1;
            pos.push(sec[k][0] * sn, sec[k][1], sec[k][0] * cs);
            nor.push((nr / nl) * sn, ny / nl, (nr / nl) * cs);
            uv.push(i / segs, sec[k][1]);
          }
        }
        for (var i2 = 0; i2 < segs; i2++) {
          for (var k2 = 0; k2 < n - 1; k2++) {
            var va = base + i2 * n + k2, vb = va + n, vc = vb + 1, vd = va + 1;
            idx.push(va, vb, vd);
            if (sec[k2 + 1][0] > 0) idx.push(vc, vd, vb); // o'qdagi nuqtada to'rtburchak uchburchakka aylanadi
          }
        }
      });
      var geo = new THREE.BufferGeometry();
      geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      geo.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
      geo.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
      geo.setIndex(idx);
      return geo;
    }
    function pouchGeo(sx, sy) {
      var geo = remapBoxUV(new THREE.BoxGeometry(1, 1, 1, sx, sy, 1), true);
      var pos = geo.attributes.position;
      for (var i = 0; i < pos.count; i++) {
        var t = pos.getY(i) + 0.5;
        var puff = Math.pow(Math.sin(Math.PI * Math.min(1, Math.max(0, t))), 0.55);
        pos.setZ(i, pos.getZ(i) * (0.12 + 0.88 * puff));
        pos.setX(i, pos.getX(i) * (0.95 + 0.05 * puff));
      }
      geo.translate(0, 0.5, 0);
      geo.computeVertexNormals();
      return geo;
    }
    pouchUnitGeo = pouchGeo(2, 6);
    PACK_GEO.pouch = pouchUnitGeo;
    var STOCK_GEO = {
      box: boxUnitGeo,
      pouch: pouchGeo(1, 4),
      can: revolveLite([[[0.5, 0], [0.5, 1]], [[0.5, 1], [0, 1]]], roundSegs),
      jar: revolveLite([[[0.5, 0], [0.5, 0.74], [0.41, 0.87]], [[0.44, 0.87], [0.44, 1]], [[0.44, 1], [0, 1]]], roundSegs),
      bottle: revolveLite([[[0.5, 0], [0.5, 0.63], [0.42, 0.73], [0.2, 0.85], [0.15, 0.9]],
        [[0.185, 0.9], [0.185, 1]], [[0.185, 1], [0, 1]]], roundSegs)
    };
    var PACK_FINISH = { // [g'adir-budurlik, metall]
      box: [0.56, 0], pouch: [0.3, 0.08], can: [0.32, 0.22], jar: [0.12, 0], bottle: [0.16, 0]
    };

    // Interaktiv tovar: shakli → qadoq turi, nomidan og'irlik, id dan rasm
    var SHAPE_PACK = { carton: "box", box: "box", chocoBox: "box", tin: "can", jar: "jar",
      bottle: "bottle", glassBottle: "bottle", waterBottle: "bottle", bread: "box", apples: "box", lemons: "box" };
    var ART_HINTS = [
      [/tea|choy/, "leaf"], [/coffee|cocoa|choco|nougat|halva/, "bean"], [/water|milk|kefir|ayran|cream|yogurt|smetana|cottage|tvorog/, "drop"],
      [/juice|lemon|apple|jam|apricot|marmalade|jelly|ketchup|sauce|corn|peas/, "fruit"], [/raisin|candy|zefir/, "berry"],
      [/chips|popcorn|cracker|waffle|biscuit/, "chip"], [/soda|salt|sugar|starch|citric|vanilla/, "star"]
    ];
    function packSpecFor(p) {
      var weight = /(\d[\d.,]*\s?(?:kg|g|ml|l))\b/i.exec(p.names.uz);
      var art = "grain";
      for (var i = 0; i < ART_HINTS.length; i++) {
        if (ART_HINTS[i][0].test(p.id)) { art = ART_HINTS[i][1]; break; }
      }
      var type = SHAPE_PACK[p.shape] || "box";
      var round = type === "jar" || type === "bottle";
      return {
        type: type, word: p.brand, sub: weight ? weight[1] : "", art: art, cap: p.capColor,
        base: round ? p.color : (type === "can" ? p.color : p.accent),
        label: round ? p.accent : null,
        accent: round || type === "can" ? p.capColor : p.color
      };
    }
    function makePackagingTexture(p) {
      return packTexture(packSpecFor(p), PACK_PX);
    }

    function makePriceTagMesh(p) {
      var cv = document.createElement("canvas");
      cv.width = 256;
      cv.height = 96;
      var c = cv.getContext("2d");
      var promo = p.oldPrice > p.price;
      c.fillStyle = promo ? "#ffe34d" : "#ffffff";
      c.fillRect(0, 0, 256, 96);
      c.fillStyle = promo ? "#d7261e" : "#0d7490";
      c.fillRect(0, 0, 256, 12);
      c.fillStyle = "#14181d";
      c.textBaseline = "alphabetic";
      c.font = "800 44px " + PACK_FONT;
      c.fillText(fmtMoney(p.price), 12, 62);
      c.font = "600 15px " + PACK_FONT;
      c.fillStyle = "#56606b";
      c.fillText(p.plu ? "PLU " + p.plu : p.code.slice(-8), 13, 84);
      c.textAlign = "right";
      c.fillText("so'm", 244, 84);
      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = Math.min(4, maxAniso);
      return new THREE.Mesh(
        new THREE.PlaneGeometry(0.2, 0.075),
        new THREE.MeshBasicMaterial({ map: tex })
      );
    }

    // Golden baked Tandir Non texture (sesame seeds & traditional chekich center)
    var breadCanvas = document.createElement("canvas");
    breadCanvas.width = 256;
    breadCanvas.height = 256;
    (function drawBread() {
      var bc = breadCanvas.getContext("2d");
      var bg = bc.createRadialGradient(128, 128, 18, 128, 128, 128);
      bg.addColorStop(0, "#e5a349");
      bg.addColorStop(0.45, "#d47d2a");
      bg.addColorStop(0.85, "#b45819");
      bg.addColorStop(1, "#8c3d0f");
      bc.fillStyle = bg;
      bc.fillRect(0, 0, 256, 256);
      bc.fillStyle = "rgba(255,245,214,0.85)";
      for (var s = 0; s < 160; s++) {
        var ang = s * 2.39996;
        var rad = 18 + (s / 160) * 92;
        bc.beginPath();
        bc.ellipse(128 + Math.cos(ang) * rad, 128 + Math.sin(ang) * rad, 2.2, 1.1, ang, 0, Math.PI * 2);
        bc.fill();
      }
      bc.fillStyle = "rgba(110,48,12,0.55)";
      for (var ck = 0; ck < 24; ck++) {
        var ca = (ck / 24) * Math.PI * 2;
        bc.beginPath();
        bc.arc(128 + Math.cos(ca) * 28, 128 + Math.sin(ca) * 28, 2.3, 0, Math.PI * 2);
        bc.fill();
      }
    })();
    var breadTex = new THREE.CanvasTexture(breadCanvas);
    breadTex.colorSpace = THREE.SRGBColorSpace;

    var productMatCache = {};
    var sharedBreadCrustMat = new THREE.MeshStandardMaterial({ map: breadTex, bumpMap: breadTex, bumpScale: 0.008, roughness: 0.56 });
    var sharedBreadCenterMat = new THREE.MeshStandardMaterial({ map: breadTex, color: 0xf8d99a, roughness: 0.5 });
    var sharedAppleMat = new THREE.MeshPhysicalMaterial({ color: 0xdc2626, roughness: 0.16, metalness: 0.02, clearcoat: 0.9, clearcoatRoughness: 0.14, envMapIntensity: 1.45 });
    var sharedLemonMat = new THREE.MeshPhysicalMaterial({ color: 0xfacc15, roughness: 0.24, metalness: 0.02, clearcoat: 0.55, clearcoatRoughness: 0.28, envMapIntensity: 1.3 });
    var hiddenHitMat = new THREE.MeshBasicMaterial({ visible: false });
    var hitBoxGeo = getBoxGeo(0.68, 0.42, 0.52);

    function getProductMats(p, pkgTex) {
      if (!productMatCache[p.id]) {
        var finish = PACK_FINISH[SHAPE_PACK[p.shape] || "box"];
        productMatCache[p.id] = {
          body: new THREE.MeshStandardMaterial({
            map: pkgTex,
            roughness: p.shape === "chocoBox" ? 0.3 : finish[0],
            metalness: finish[1],
            envMapIntensity: 1.0
          }),
          cap: new THREE.MeshStandardMaterial({ color: p.capColor, roughness: 0.3, metalness: 0.2 }),
          roof: new THREE.MeshStandardMaterial({ color: p.accent, roughness: 0.5 })
        };
      }
      return productMatCache[p.id];
    }

    function buildSingleProductMesh(p, pkgTex, forHandOrBasket) {
      var g = new THREE.Group();
      var mats = getProductMats(p, pkgTex);
      var bodyMat = mats.body;
      var capMat = mats.cap;

      if (p.shape === "carton") {
        var box = new THREE.Mesh(packBoxGeo(0.15, 0.27, 0.15), bodyMat);
        box.position.y = 0.135;
        g.add(box);
        var roof = new THREE.Mesh(getConeGeo(0.11, 0.08, 4), mats.roof);
        roof.rotation.y = Math.PI / 4;
        roof.position.y = 0.31;
        g.add(roof);
        var cap = new THREE.Mesh(getCylGeo(0.022, 0.022, 0.025, 10), capMat);
        cap.position.set(0.03, 0.32, 0.03);
        g.add(cap);
      } else if (p.shape === "bottle" || p.shape === "glassBottle" || p.shape === "waterBottle") {
        // Bitta aylanma jism: tana, yelka, bo'g'iz va qopqoq — yorliq teksturaning o'zida
        var dia = p.shape === "waterBottle" ? 0.15 : 0.136;
        var bottle = new THREE.Mesh(bottleUnitGeo, bodyMat);
        bottle.scale.set(dia, 0.345, dia);
        g.add(bottle);
      } else if (p.shape === "tin" || p.shape === "jar") {
        var jar = new THREE.Mesh(p.shape === "jar" ? jarUnitGeo : canUnitGeo, bodyMat);
        if (p.shape === "jar") jar.scale.set(0.164, 0.232, 0.164);
        else jar.scale.set(0.156, 0.27, 0.156);
        g.add(jar);
      } else if (p.shape === "box" || p.shape === "chocoBox") {
        var w = p.shape === "chocoBox" ? 0.20 : 0.19;
        var bh = p.shape === "chocoBox" ? 0.23 : 0.24;
        var bd = p.shape === "chocoBox" ? 0.06 : 0.11;
        var teaBox = new THREE.Mesh(packBoxGeo(w, bh, bd), bodyMat);
        teaBox.position.y = bh / 2;
        g.add(teaBox);
      } else if (p.shape === "bread") {
        if (forHandOrBasket) {
          var singleLoaf = new THREE.Mesh(getSphGeo(0.145, 16, 10), sharedBreadCrustMat);
          singleLoaf.scale.set(1, 0.44, 1);
          singleLoaf.position.y = 0.07;
          g.add(singleLoaf);
          var sStamp = new THREE.Mesh(getCylGeo(0.065, 0.065, 0.025, 12), sharedBreadCenterMat);
          sStamp.position.y = 0.115;
          g.add(sStamp);
        } else {
          var crateB = new THREE.Mesh(getBoxGeo(0.54, 0.09, 0.44), oakMat);
          crateB.position.y = 0.045;
          g.add(crateB);
          [[-0.13, -0.09], [0.13, -0.09], [-0.13, 0.10], [0.13, 0.10]].forEach(function (xy) {
            var loaf = new THREE.Mesh(getSphGeo(0.115, 14, 10), sharedBreadCrustMat);
            loaf.scale.set(1, 0.42, 1);
            loaf.position.set(xy[0], 0.11, xy[1]);
            g.add(loaf);
            var stamp = new THREE.Mesh(getCylGeo(0.05, 0.05, 0.02, 10), sharedBreadCenterMat);
            stamp.position.set(xy[0], 0.145, xy[1]);
            g.add(stamp);
          });
        }
      } else if (p.shape === "apples" || p.shape === "lemons") {
        var fruitMat = p.shape === "apples" ? sharedAppleMat : sharedLemonMat;
        if (forHandOrBasket) {
          [[-0.055, 0.07, 0], [0.058, 0.07, 0.02], [0.0, 0.07, -0.055]].forEach(function (pos) {
            var fUnit = new THREE.Mesh(getSphGeo(0.066, 12, 10), fruitMat);
            if (p.shape === "lemons") fUnit.scale.set(1.22, 0.92, 0.92);
            fUnit.position.set(pos[0], pos[1], pos[2]);
            g.add(fUnit);
          });
          var pluTag = new THREE.Mesh(getBoxGeo(0.11, 0.07, 0.015), bodyMat);
          pluTag.position.set(0, 0.14, 0.06);
          g.add(pluTag);
        } else {
          var crateF = new THREE.Mesh(getBoxGeo(0.54, 0.11, 0.44), oakMat);
          crateF.position.y = 0.055;
          g.add(crateF);
          for (var fx = -1; fx <= 1; fx++) {
            for (var fz = -1; fz <= 1; fz++) {
              var fr = new THREE.Mesh(getSphGeo(0.068, 12, 10), fruitMat);
              if (p.shape === "lemons") fr.scale.set(1.22, 0.92, 0.92);
              fr.position.set(fx * 0.135, 0.135 + ((Math.abs(fx + fz) % 2) * 0.02), fz * 0.115);
              g.add(fr);
            }
          }
        }
      }
      return g;
    }

    var pickables = checkoutHitBoxes.slice();
    var productNodes = {};

    var haloMat = new THREE.MeshBasicMaterial({ color: 0x3fc0d4, transparent: true, opacity: 0.0, side: THREE.DoubleSide });
    var haloRing = new THREE.Mesh(new THREE.RingGeometry(0.18, 0.25, 32), haloMat);
    haloRing.rotation.x = -Math.PI / 2;
    scene.add(haloRing);

    PRODUCTS.forEach(function (p) {
      var pkgTex = makePackagingTexture(p);
      var slotGroup = new THREE.Group();
      slotGroup.position.set(p.pos[0], p.pos[1] - 0.18, p.pos[2]);
      slotGroup.rotation.y = p.rotY != null ? p.rotY : (p.zone === "chiller" ? Math.PI / 2 : 0);
      scene.add(slotGroup);

      var unitMeshes = [];
      if (p.zone === "bakery") {
        var crateMesh = buildSingleProductMesh(p, pkgTex, false);
        slotGroup.add(crateMesh);
        unitMeshes.push(crateMesh);
      } else {
        // Oldingi qator polka chetiga taqab qo'yiladi (do'kondagi "feysing")
        for (var row = 0; row < 2; row++) {
          for (var col = -1; col <= 1; col++) {
            var unit = buildSingleProductMesh(p, pkgTex, false);
            unit.position.set(col * 0.21, 0, 0.05 - row * 0.18);
            unit.userData.pRow = row;
            slotGroup.add(unit);
            unitMeshes.push(unit);
          }
        }
      }

      var tag = makePriceTagMesh(p);
      if (p.zone === "bakery") {
        tag.position.set(0, 0.06, 0.25);
        tag.rotation.x = -0.35;
      } else {
        tag.position.set(0, -0.03, 0.15); // polka chetidagi narx reykasida
      }
      tag.userData.pTag = true;
      slotGroup.add(tag);
      if (p.zone === "gondola") {
        slotGroup.traverse(function (o) { if (o.isMesh) o.receiveShadow = true; });
      }

      var hitBox = new THREE.Mesh(hitBoxGeo, hiddenHitMat);
      hitBox.name = "prod-hitbox";
      hitBox.position.set(0, 0.17, -0.04);
      hitBox.userData.productId = p.id;
      slotGroup.add(hitBox);
      pickables.push(hitBox);

      productNodes[p.id] = {
        product: p,
        group: slotGroup,
        backGroup: null,
        units: unitMeshes,
        backUnits: [],
        baseY: slotGroup.position.y,
        hoverT: 0,
        pkgTex: pkgTex
      };
    });

    // Faqat ikki tomonlama yo'lak gondolalarida (z > 2) orqa tomonga ham interaktiv tovar klonlanadi.
    PRODUCTS.forEach(function (p) {
      if (p.zone !== "gondola" || p.pos[2] <= 2) return;
      var node = productNodes[p.id];
      if (!node || node.backGroup) return;
      var back = node.group.clone(true);
      back.position.copy(node.group.position);
      back.position.z -= 0.64;
      back.rotation.y = node.group.rotation.y + Math.PI;
      var backHit = back.getObjectByName("prod-hitbox");
      if (backHit) {
        backHit.userData = { productId: p.id, isBackFace: true };
        pickables.push(backHit);
      }
      var backUnits = [];
      for (var bi = 0; bi < back.children.length; bi++) {
        if (back.children[bi].userData && back.children[bi].userData.pRow != null) {
          backUnits.push(back.children[bi]);
        }
      }
      node.backGroup = back;
      node.backUnits = backUnits;
      scene.add(back);
    });

    // -------------------------------------------------------------------------
    // Polkalarni to'ldiruvchi tovarlar ("to'la do'kon" ko'rinishi). Katalog / POS ga kirmaydi —
    // faqat ko'rinish; interaktiv tovarlar joyi band qilinadi va ular bosiladi.
    // Qator: [eni, tur, bo'yi, chuqurligi, ustma-ust, asos, urg'u, so'z, og'irlik, rasm, yorliq, qopqoq]
    // (eni birinchi: `["so'z",` bilan boshlangan qatorni test mahsulot ID si deb sanaydi)
    // -------------------------------------------------------------------------
    var SKU_TABLE = {
      grocery: [
        [0.16, "box", 0.25, 0.07, 1, "#f4c531", "#8a4513", "MAKARON", "450 g", "grain"],
        [0.13, "box", 0.2, 0.08, 1, "#1f6f43", "#e9dcb4", "KO'K CHOY", "100 g", "leaf"],
        [0.15, "pouch", 0.23, 0.075, 1, "#f6f1e6", "#b5121b", "GURUCH", "900 g", "grain"],
        [0.19, "box", 0.27, 0.07, 1, "#e8552d", "#ffe0a8", "SULI", "500 g", "grain"],
        [0.14, "pouch", 0.21, 0.085, 1, "#f3efe6", "#2f5fa8", "UN", "2 kg", "grain"],
        [0.11, "box", 0.16, 0.07, 2, "#3a2418", "#d9a441", "KOFE", "100 g", "bean"],
        [0.085, "jar", 0.15, 0.085, 2, "#8a1c1c", "#b5121b", "MURABBO", "400 g", "berry", "#fff8e7", "#c9a227"],
        [0.14, "box", 0.1, 0.09, 3, "#111c3a", "#e0b23c", "QORA CHOY", "25 x", "leaf"],
        [0.13, "pouch", 0.19, 0.06, 1, "#e9e2cf", "#3d7a2a", "MOSH", "500 g", "grain"]
      ],
      cans: [
        [0.076, "can", 0.11, 0.076, 3, "#1f8a4c", "#fff3c4", "NO'XAT", "400 g", "fruit"],
        [0.076, "can", 0.11, 0.076, 3, "#f2b90f", "#2f6b2f", "MAKKA", "340 g", "fruit"],
        [0.086, "can", 0.115, 0.086, 3, "#c62828", "#ffe9c9", "TOMAT", "380 g", "fruit"],
        [0.095, "jar", 0.165, 0.095, 2, "#5d7f2c", "#2e5a1c", "BODRING", "680 g", "leaf", "#fff8e7", "#2f3338"],
        [0.1, "can", 0.045, 0.1, 5, "#0f4c81", "#e8eef5", "BALIQ", "240 g", "star"],
        [0.07, "bottle", 0.23, 0.07, 1, "#a31515", "#7a0c0c", "KETCHUP", "350 g", null, "#ffffff", "#a31515"],
        [0.08, "jar", 0.12, 0.08, 2, "#e0a82e", "#b5731a", "ASAL", "250 g", "star", "#fffdf5", "#b5731a"],
        [0.076, "can", 0.11, 0.076, 3, "#6a1b9a", "#f3e5f5", "LOVIYA", "400 g", "fruit"],
        [0.09, "jar", 0.14, 0.09, 2, "#b3261e", "#7a140f", "ADJIKA", "300 g", "fruit", "#fff8e7", "#1f8a4c"]
      ],
      drinks: [
        [0.09, "bottle", 0.32, 0.09, 1, "#cfeaf7", "#084a85", "SUV", "1.5 L", null, "#0b63b0", "#0b63b0"],
        [0.085, "bottle", 0.3, 0.085, 1, "#2a1208", "#8f0b20", "KOLA", "1 L", null, "#c8102e", "#c8102e"],
        [0.085, "bottle", 0.3, 0.085, 1, "#f28c1a", "#136b33", "APELSIN", "1 L", null, "#1c8a43", "#f28c1a"],
        [0.075, "box", 0.22, 0.075, 1, "#f7f3ea", "#e2571c", "SHARBAT", "1 L", "fruit"],
        [0.058, "can", 0.145, 0.058, 2, "#15181f", "#9be22d", "ENERGY", "250 ml", "star", null, "#bfc4ca"],
        [0.07, "bottle", 0.24, 0.07, 1, "#c9a13b", "#2f6b2f", "ICE TEA", "0.5 L", null, "#f6f1df", "#2f6b2f"],
        [0.1, "bottle", 0.34, 0.1, 1, "#d6eef9", "#11795a", "TOG' SUVI", "2 L", null, "#1a9c74", "#1a9c74"],
        [0.075, "box", 0.22, 0.075, 1, "#f7f3ea", "#b3123f", "ANOR", "1 L", "berry"],
        [0.085, "bottle", 0.3, 0.085, 1, "#eef3d6", "#0d7a3e", "LIMON", "1 L", null, "#f2d21b", "#0d7a3e"],
        [0.066, "can", 0.122, 0.066, 2, "#c8102e", "#ffffff", "KOLA", "330 ml", "star", null, "#bfc4ca"]
      ],
      snacks: [
        [0.17, "pouch", 0.25, 0.07, 1, "#ffd21f", "#d81e1e", "CHIPS", "150 g", "chip"],
        [0.17, "pouch", 0.25, 0.07, 1, "#2a9d4b", "#f4f7e8", "CHIPS", "piyoz", "chip"],
        [0.2, "box", 0.065, 0.12, 4, "#6b3a1f", "#f6d38b", "PECHENYE", "300 g", "chip"],
        [0.12, "box", 0.2, 0.045, 1, "#4a1f6b", "#e7c35a", "SHOKOLAD", "100 g", "bean"],
        [0.13, "pouch", 0.19, 0.05, 1, "#e83e8c", "#fff0f6", "KONFET", "200 g", "berry"],
        [0.12, "box", 0.2, 0.05, 1, "#0e5aa7", "#ffe08a", "KRAKER", "180 g", "chip"],
        [0.12, "pouch", 0.17, 0.05, 1, "#6a4a2a", "#f1e3c6", "YONG'OQ", "150 g", "bean"],
        [0.15, "box", 0.22, 0.06, 1, "#c8102e", "#ffe9a8", "VAFLI", "200 g", "chip"],
        [0.15, "pouch", 0.22, 0.06, 1, "#1e88e5", "#fff3c4", "POPKORN", "90 g", "chip"],
        [0.18, "box", 0.05, 0.09, 5, "#2b2b2b", "#d4af37", "XOLVA", "250 g", "star"]
      ],
      home: [
        [0.11, "bottle", 0.27, 0.075, 1, "#1e66c7", "#f03a2e", "GEL", "1 L", null, "#ffffff", "#f03a2e"],
        [0.21, "box", 0.27, 0.08, 1, "#0d47a1", "#ffeb3b", "KIR KUKUNI", "1.5 kg", "bubble"],
        [0.07, "bottle", 0.23, 0.07, 1, "#37b34a", "#1b7a2b", "IDISH", "500 ml", null, "#ffffff", "#ffffff"],
        [0.22, "box", 0.11, 0.11, 3, "#f3f6fb", "#7fb2e5", "SALFETKA", "100 x", "bubble"],
        [0.065, "bottle", 0.2, 0.045, 1, "#f2e8d8", "#5e3d1c", "SHAMPUN", "400 ml", null, "#8a5a2b", "#8a5a2b"],
        [0.22, "pouch", 0.2, 0.11, 1, "#ffffff", "#f29bbd", "QOG'OZ", "8 x", "bubble"],
        [0.085, "bottle", 0.26, 0.085, 1, "#fafafa", "#8f1414", "OQARTGICH", "1 L", null, "#d32f2f", "#1565c0"],
        [0.09, "box", 0.14, 0.035, 2, "#00897b", "#e0f2f1", "SOVUN", "90 g", "bubble"],
        [0.09, "bottle", 0.25, 0.06, 1, "#7b1fa2", "#4a148c", "YUMSHATGICH", "1 L", null, "#f3e5f5", "#4a148c"]
      ],
      dairy: [
        [0.07, "box", 0.2, 0.07, 1, "#fdfdfb", "#1273c4", "SUT", "3.2%", "drop"],
        [0.07, "box", 0.2, 0.07, 1, "#fdfdfb", "#2e9e4f", "KEFIR", "2.5%", "drop"],
        [0.07, "can", 0.078, 0.07, 3, "#ffffff", "#e0457b", "YOGURT", "125 g", "berry", null, "#dfe3e8"],
        [0.075, "bottle", 0.24, 0.075, 1, "#fbfbf7", "#0d5fa8", "AYRON", "1 L", null, "#1273c4", "#1273c4"],
        [0.11, "box", 0.055, 0.07, 4, "#f6d24a", "#1d4f9c", "SARIYOG'", "200 g", "star"],
        [0.13, "box", 0.09, 0.045, 3, "#f2b632", "#7a1010", "PISHLOQ", "200 g", "star"],
        [0.095, "can", 0.07, 0.095, 3, "#ffffff", "#2e9e4f", "QAYMOQ", "20%", "drop", null, "#dfe3e8"],
        [0.08, "bottle", 0.26, 0.08, 1, "#f7f4ea", "#c2185b", "YOGURT", "ichimlik", null, "#f8bbd0", "#c2185b"],
        [0.09, "box", 0.17, 0.09, 2, "#fdfdfb", "#e0457b", "TVOROG", "9%", "drop"]
      ]
    };
    var SKUS = {};
    Object.keys(SKU_TABLE).forEach(function (cat) {
      SKUS[cat] = SKU_TABLE[cat].map(function (v, i) {
        return {
          id: cat + i, type: v[1], w: v[0], h: v[2], d: v[3], stack: v[4], mat: null,
          spec: { type: v[1], base: v[5], accent: v[6], word: v[7], sub: v[8], art: v[9], label: v[10], cap: v[11] }
        };
      });
    });

    // Interaktiv tovar turgan joy — to'ldiruvchi ustiga chiqmasin
    var reserved = shelfFaces.map(function () { return {}; });
    function reserveSlot(px, py, pz) {
      for (var fi = 0; fi < shelfFaces.length; fi++) {
        var f = shelfFaces[fi];
        var c = Math.cos(f.rot), s = Math.sin(f.rot);
        var dx = px - f.x, dz = pz - f.z;
        var lx = dx * c - dz * s, lz = dx * s + dz * c;
        if (Math.abs(lz) > 0.12 || Math.abs(lx) > f.len / 2 + 0.2) continue;
        for (var li = 0; li < f.tops.length; li++) {
          if (Math.abs(f.tops[li] - (py - 0.18)) < 0.04) {
            (reserved[fi][li] = reserved[fi][li] || []).push([lx - 0.34, lx + 0.34]);
            return;
          }
        }
      }
    }
    PRODUCTS.forEach(function (p) {
      if (p.zone === "bakery") return;
      reserveSlot(p.pos[0], p.pos[1], p.pos[2]);
      if (p.zone === "gondola" && p.pos[2] > 2) reserveSlot(p.pos[0], p.pos[1], p.pos[2] - 0.64);
    });

    // Narx yorliqlari (reykada): to'rt xil — bittasi sariq aksiya yorlig'i
    var shelfLabelGeo = new THREE.PlaneGeometry(0.066, 0.035);
    var labelBatches = ["12 900", "8 500", "24 000", "17 990"].map(function (price, li) {
      var cv = document.createElement("canvas");
      cv.width = 128;
      cv.height = 64;
      var c = cv.getContext("2d");
      c.fillStyle = li === 3 ? "#ffe34d" : "#ffffff";
      c.fillRect(0, 0, 128, 64);
      c.fillStyle = li === 3 ? "#d7261e" : "#0d7490";
      c.fillRect(0, 0, 128, 7);
      c.fillStyle = "#14181d";
      c.font = "800 32px " + PACK_FONT;
      c.textBaseline = "alphabetic";
      c.fillText(price, 7, 44);
      c.fillStyle = "#6b737d";
      c.fillRect(8, 52, 62, 3);
      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      return new Batch(shelfLabelGeo, new THREE.MeshBasicMaterial({ map: tex }), false, false);
    });

    function skuMat(sku) {
      if (!sku.mat) {
        var finish = PACK_FINISH[sku.type];
        sku.mat = new THREE.MeshStandardMaterial({ map: packTexture(sku.spec, 256), roughness: finish[0], metalness: finish[1] });
      }
      return sku.mat;
    }

    var STOCK_ROWS = liteGpu ? 1 : 2; // chuqurlikdagi qatorlar soni
    var stockLists = {};
    function stockFace(face, fi) {
      var rnd = seeded(1000 + fi * 7919);
      var c = Math.cos(face.rot), s = Math.sin(face.rot);
      var cat = SKUS[face.cat];
      var cursor = Math.floor(rnd() * cat.length);
      face.tops.forEach(function (top, li) {
        var room = (li + 1 < face.tops.length ? face.tops[li + 1] - top : 0.42) - 0.05;
        var fit = cat.filter(function (k) { return k.h * k.stack <= room; });
        if (!fit.length) return;
        var spans = reserved[fi][li] || [];
        var front = face.front[li];
        var end = face.len / 2 - 0.015;
        var x = -end;
        var guard = 0;
        while (x < end - 0.05 && guard++ < 300) {
          var sku = fit[cursor++ % fit.length];
          var facings = 2 + Math.floor(rnd() * 4);
          for (var fc = 0; fc < facings; fc++) {
            var x1 = x + sku.w;
            if (x1 > end) { x = end; break; }
            var block = null;
            for (var si = 0; si < spans.length; si++) {
              if (x < spans[si][1] && x1 > spans[si][0]) { block = spans[si]; break; }
            }
            if (block) { x = block[1] + 0.004; break; }
            var lx = x + sku.w / 2;
            if (fc === 0) {
              var lzL = front + 0.0135;
              labelBatches[Math.floor(rnd() * 4.6) % 4].add(
                face.x + (lx + 0.01) * c + lzL * s, top - 0.021, face.z - (lx + 0.01) * s + lzL * c, face.rot);
            }
            var key = face.chunk + "|" + sku.id;
            var list = stockLists[key] || (stockLists[key] = { sku: sku, cold: face.cold, items: [] });
            var gone = rnd() < 0.03; // sotib olingan joy — orqadagi tovar to'liq ko'rinadi
            for (var row = 0; row < STOCK_ROWS; row++) {
              if (row === 0 && gone) continue;
              var lz = front - 0.012 - sku.d / 2 - row * (sku.d + 0.008);
              var wx = face.x + lx * c + lz * s, wz = face.z - lx * s + lz * c;
              var turn = face.rot + (rnd() - 0.5) * 0.06;
              // Orqa qatorning pastki donalari oldingi tovar ortida — chizilmaydi
              for (var stk = row && !gone ? sku.stack - 1 : 0; stk < sku.stack; stk++) {
                list.items.push(wx, top + stk * (sku.h + 0.001), wz, turn);
              }
            }
            x = x1 + 0.006;
          }
          x += 0.012;
        }
      });
    }
    shelfFaces.forEach(stockFace);

    // Har (bo'lim × tovar) — bitta InstancedMesh: ko'rinmaydigan bo'limlar kesib tashlanadi
    var stockDummy = new THREE.Object3D();
    Object.keys(stockLists).forEach(function (key) {
      var entry = stockLists[key], sku = entry.sku, n = entry.items.length / 4;
      if (!n) return;
      var mesh = new THREE.InstancedMesh(STOCK_GEO[sku.type], skuMat(sku), n);
      for (var i = 0; i < n; i++) {
        var o = i * 4;
        stockDummy.position.set(entry.items[o], entry.items[o + 1], entry.items[o + 2]);
        stockDummy.rotation.set(0, entry.items[o + 3], 0);
        stockDummy.scale.set(sku.w, sku.h, sku.d);
        stockDummy.updateMatrix();
        mesh.setMatrixAt(i, stockDummy.matrix);
      }
      mesh.receiveShadow = !entry.cold;
      scene.add(mesh);
    });
    [metalB, panelB, railB, kickB, chWhiteB, chBrandB, chInnerB, chShelfB, chRailB, chLedB, chGlassB]
      .concat(labelBatches).forEach(function (batch) { batch.build(); });

    // Kassadagi tovarlar: lentadagi xaridlar va lenta yonidagi mayda tovarlar — polkadagi o'sha qadoqlar
    // (har tovar × o'lcham — bitta InstancedMesh). Yo'lak -90° burilgan: dunyo x = kassa x - lz, z = LANE_Z + lx.
    var beltStatic = [];
    (function laneGoods() {
      var lists = {};
      function put(sku, k, laneX, lx, y, lz, rot) {
        var e = lists[sku.id + "|" + k] || (lists[sku.id + "|" + k] = { sku: sku, k: k, items: [] });
        e.items.push(laneX - lz, y, LANE_Z + lx, rot - Math.PI / 2);
      }
      // [bo'lim, tovar, lenta bo'ylab x, ko'ndalang z, burilish]
      var BELT_SETS = [
        [["dairy", 0, -1.1, 0.1, 0.3], ["dairy", 1, -1.0, -0.09, -0.2], ["grocery", 0, -0.8, 0.1, 1.2], ["snacks", 0, -0.58, -0.06, 0.4], ["drinks", 1, -0.76, -0.16, 0], ["dairy", 8, -0.42, 0.12, 0.9], ["cans", 0, -0.4, -0.13, 0]],
        [["drinks", 0, -1.12, -0.06, 0], ["grocery", 2, -0.92, 0.1, 0.5], ["snacks", 2, -0.66, -0.08, 1.4], ["drinks", 3, -0.52, 0.15, -0.3], ["cans", 6, -0.38, -0.04, 0], ["dairy", 3, -0.86, -0.17, 0]],
        [["home", 1, -1.04, 0.02, 0.25], ["home", 0, -0.8, 0.16, 0], ["grocery", 7, -0.62, -0.1, -0.4], ["dairy", 2, -0.44, 0.1, 0], ["cans", 1, -0.4, -0.12, 0], ["drinks", 2, -0.78, -0.14, 0]]
      ];
      var IMPULSE = [["snacks", 3], ["snacks", 4], ["snacks", 5], ["snacks", 6], ["snacks", 7], ["drinks", 4], ["drinks", 9], ["grocery", 5]];
      var rnd = seeded(41);
      LANE_XS.forEach(function (laneX, li) {
        BELT_SETS[li].forEach(function (g) { put(SKUS[g[0]][g[1]], 1, laneX, g[2], 0.929, g[3], g[4]); });
        [0.2, 0.42, 0.64].forEach(function (sy) {
          var x = -1.215, pick = Math.floor(rnd() * IMPULSE.length);
          while (x < -0.3) {
            var it = IMPULSE[pick++ % IMPULSE.length], sku = SKUS[it[0]][it[1]], w = sku.w * 0.6;
            for (var f = 2 + Math.floor(rnd() * 3); f > 0 && x + w < -0.22; f--) {
              put(sku, 0.6, laneX, x + w / 2, sy + 0.006, 0.625, (rnd() - 0.5) * 0.08);
              put(sku, 0.6, laneX, x + w / 2, sy + 0.006, 0.575, 0);
              x += w + 0.005;
            }
            x += 0.012;
          }
        });
      });
      var d = new THREE.Object3D();
      Object.keys(lists).forEach(function (key) {
        var e = lists[key], n = e.items.length / 4;
        var mesh = new THREE.InstancedMesh(STOCK_GEO[e.sku.type], skuMat(e.sku), n);
        for (var i = 0; i < n; i++) {
          d.position.set(e.items[i * 4], e.items[i * 4 + 1], e.items[i * 4 + 2]);
          d.rotation.set(0, e.items[i * 4 + 3], 0);
          d.scale.set(e.sku.w * e.k, e.sku.h * e.k, e.sku.d * e.k);
          d.updateMatrix();
          mesh.setMatrixAt(i, d.matrix);
        }
        mesh.castShadow = e.k === 1;
        if (e.k === 1) beltStatic.push(mesh);
        mesh.receiveShadow = true;
        scene.add(mesh);
      });
    })();


    // -------------------------------------------------------------------------
    // Ultra-Realistic Supermarket Shopping Trolley Factory (Floor-Grounded)
    // Used by BOTH the player (1st-person) and NPC shoppers!
    // Front nose: -Z (-0.46m), Push handle: +Z (+0.45m), Tires touch y = 0.00m.
    // -------------------------------------------------------------------------
    var cartChromeMat = new THREE.MeshPhysicalMaterial({
      color: 0xdbe2e9,
      roughness: 0.16,
      metalness: 0.92,
      clearcoat: 0.65,
      clearcoatRoughness: 0.14,
      envMapIntensity: 1.45
    });
    var cartPlasticMat = new THREE.MeshPhysicalMaterial({
      color: 0x0d7490,
      roughness: 0.28,
      metalness: 0.08,
      clearcoat: 0.45,
      clearcoatRoughness: 0.22
    });
    var cartTireMat = new THREE.MeshStandardMaterial({ color: 0x151921, roughness: 0.88, metalness: 0.04 });
    var cartHubMat = new THREE.MeshStandardMaterial({ color: 0x94a3b8, roughness: 0.28, metalness: 0.78 });

    // Crisp rectangular chrome wire-grid texture (real European/Uzbek supermarket cart mesh)
    var wireCanvas = document.createElement("canvas");
    wireCanvas.width = 256;
    wireCanvas.height = 256;
    (function drawCartWire() {
      var wx = wireCanvas.getContext("2d");
      wx.clearRect(0, 0, 256, 256);
      // Horizontal chrome wires
      for (var wy = 8; wy < 256; wy += 24) {
        wx.fillStyle = "#9aa4ae";
        wx.fillRect(0, wy, 256, 4);
        wx.fillStyle = "#f1f5f9";
        wx.fillRect(0, wy, 256, 1.5);
      }
      // Vertical chrome wires
      for (var vx = 10; vx < 256; vx += 28) {
        wx.fillStyle = "#94a0ab";
        wx.fillRect(vx, 0, 3.5, 256);
        wx.fillStyle = "#ffffff";
        wx.fillRect(vx, 0, 1.4, 256);
      }
    })();
    var wireTex = new THREE.CanvasTexture(wireCanvas);
    wireTex.wrapS = THREE.RepeatWrapping;
    wireTex.wrapT = THREE.RepeatWrapping;
    wireTex.repeat.set(2.4, 1.4);
    wireTex.colorSpace = THREE.SRGBColorSpace;
    wireTex.anisotropy = maxAniso;
    var wireMat = new THREE.MeshStandardMaterial({
      map: wireTex,
      color: 0xd4dce3,
      transparent: true,
      alphaTest: 0.25,
      side: THREE.DoubleSide,
      metalness: 0.82,
      roughness: 0.24,
      envMapIntensity: 1.35
    });

    // Branded TezSavdo handle grip sleeve texture
    var handleCanvas = document.createElement("canvas");
    handleCanvas.width = 256;
    handleCanvas.height = 64;
    (function drawHandleBrand() {
      var hc = handleCanvas.getContext("2d");
      hc.fillStyle = "#0d7490";
      hc.fillRect(0, 0, 256, 64);
      hc.fillStyle = "#084d60";
      hc.fillRect(0, 0, 256, 10);
      hc.fillRect(0, 54, 256, 10);
      hc.fillStyle = "#ffffff";
      hc.font = "800 22px system-ui, sans-serif";
      hc.textAlign = "center";
      hc.textBaseline = "middle";
      hc.fillText("TEZSAVDO MARKET", 128, 33, 240);
    })();
    var handleTex = new THREE.CanvasTexture(handleCanvas);
    handleTex.colorSpace = THREE.SRGBColorSpace;
    var handleBrandMat = new THREE.MeshPhysicalMaterial({
      map: handleTex,
      roughness: 0.26,
      metalness: 0.05,
      clearcoat: 0.55
    });

    // Cached chrome chassis curved side tubes
    var cartSideTubeGeos = [-1, 1].map(function (side) {
      var curve = new THREE.CatmullRomCurve3([
        new THREE.Vector3(side * 0.265, 0.94, 0.45),
        new THREE.Vector3(side * 0.265, 0.72, 0.41),
        new THREE.Vector3(side * 0.255, 0.43, 0.36),
        new THREE.Vector3(side * 0.245, 0.135, 0.34),
        new THREE.Vector3(side * 0.22, 0.135, 0.0),
        new THREE.Vector3(side * 0.20, 0.135, -0.34),
        new THREE.Vector3(side * 0.21, 0.28, -0.39),
        new THREE.Vector3(side * 0.225, 0.45, -0.42)
      ]);
      return new THREE.TubeGeometry(curve, 26, 0.013, 8, false);
    });

    function buildShoppingTrolley(forPlayer, shadowMat) {
      var rig = new THREE.Group();
      var wheelRollGroups = [];

      // Soft ground AO shadow directly beneath the 4 caster wheels
      var sh = new THREE.Mesh(new THREE.PlaneGeometry(0.78, 1.14), shadowMat);
      sh.rotation.x = -Math.PI / 2;
      sh.position.set(0, 0.008, 0.0);
      rig.add(sh);

      // Continuous tubular chrome side chassis (left & right)
      for (var ti = 0; ti < 2; ti++) {
        var tubeMesh = new THREE.Mesh(cartSideTubeGeos[ti], cartChromeMat);
        tubeMesh.castShadow = true;
        rig.add(tubeMesh);
      }

      function cRod(r, len, x, y, z, axis, mat) {
        var m = new THREE.Mesh(getCylGeo(r, r, len, 10), mat || cartChromeMat);
        m.position.set(x, y, z);
        if (axis === "x") m.rotation.z = Math.PI / 2;
        if (axis === "z") m.rotation.x = Math.PI / 2;
        rig.add(m);
        return m;
      }

      // Lower chassis crossbars & lower bottle rack (y = 0.15m)
      cRod(0.012, 0.49, 0, 0.135, 0.34, "x");
      cRod(0.012, 0.40, 0, 0.135, -0.34, "x");
      cRod(0.010, 0.44, 0, 0.145, 0.0, "x");
      var lowerRack = new THREE.Mesh(new THREE.PlaneGeometry(0.41, 0.62), wireMat);
      lowerRack.rotation.x = -Math.PI / 2;
      lowerRack.position.set(0, 0.155, 0.0);
      rig.add(lowerRack);

      // 4 Swivel Caster Wheels touching y = 0.00 (tire spins independently from upright fork!)
      [
        [-0.24,  0.34],
        [ 0.24,  0.34],
        [-0.20, -0.34],
        [ 0.20, -0.34]
      ].forEach(function (wpos) {
        var caster = new THREE.Group();
        caster.position.set(wpos[0], 0.06, wpos[1]);
        rig.add(caster);

        // Upright chrome swivel fork + top plate (stays stationary)
        var plate = new THREE.Mesh(getCylGeo(0.022, 0.022, 0.012, 10), cartChromeMat);
        plate.position.y = 0.072;
        caster.add(plate);
        [-0.024, 0.024].forEach(function (fx) {
          var prong = new THREE.Mesh(getBoxGeo(0.006, 0.075, 0.024), cartChromeMat);
          prong.position.set(fx, 0.036, 0.004);
          caster.add(prong);
        });

        // Spinning tire + hubcap group
        var rollGrp = new THREE.Group();
        caster.add(rollGrp);
        var tire = new THREE.Mesh(getCylGeo(0.06, 0.06, 0.032, 16), cartTireMat);
        tire.rotation.z = Math.PI / 2;
        tire.castShadow = true;
        rollGrp.add(tire);
        var hub = new THREE.Mesh(getCylGeo(0.028, 0.028, 0.036, 12), cartHubMat);
        hub.rotation.z = Math.PI / 2;
        rollGrp.add(hub);
        wheelRollGroups.push(rollGrp);
      });

      // Tapered Chrome Wire-Mesh Basket (narrower front, wider rear, sitting at y = 0.43..0.85m)
      var bFloor = new THREE.Mesh(new THREE.PlaneGeometry(0.49, 0.78), wireMat);
      bFloor.rotation.x = -Math.PI / 2;
      bFloor.position.set(0, 0.43, -0.04);
      bFloor.castShadow = true;
      rig.add(bFloor);

      // Left & right tapered wire walls
      [-1, 1].forEach(function (s) {
        var sideWall = new THREE.Mesh(new THREE.PlaneGeometry(0.82, 0.40), wireMat);
        sideWall.position.set(s * 0.255, 0.63, -0.04);
        sideWall.rotation.y = Math.PI / 2 + s * 0.045;
        sideWall.rotation.order = "YXZ";
        sideWall.rotation.x = -s * 0.06;
        sideWall.castShadow = true;
        rig.add(sideWall);
      });
      // Front wire wall (sloped slightly outward)
      var frontWall = new THREE.Mesh(new THREE.PlaneGeometry(0.46, 0.37), wireMat);
      frontWall.position.set(0, 0.615, -0.445);
      frontWall.rotation.x = -0.11;
      frontWall.castShadow = true;
      rig.add(frontWall);
      // Rear wire gate
      var rearWall = new THREE.Mesh(new THREE.PlaneGeometry(0.53, 0.42), wireMat);
      rearWall.position.set(0, 0.64, 0.365);
      rearWall.rotation.x = 0.08;
      rig.add(rearWall);

      // Thick tubular chrome top rim + teal corner bumpers
      cRod(0.011, 0.54, 0, 0.85, 0.37, "x");
      cRod(0.011, 0.46, 0, 0.79, -0.455, "x");
      [-1, 1].forEach(function (s) {
        var rimCurve = new THREE.CatmullRomCurve3([
          new THREE.Vector3(s * 0.27, 0.85, 0.37),
          new THREE.Vector3(s * 0.23, 0.79, -0.455)
        ]);
        var rimSide = new THREE.Mesh(new THREE.TubeGeometry(rimCurve, 8, 0.011, 8, false), cartChromeMat);
        rig.add(rimSide);

        // Front & rear teal plastic corner guards
        var frontGuard = new THREE.Mesh(getBoxGeo(0.045, 0.045, 0.055), cartPlasticMat);
        frontGuard.position.set(s * 0.23, 0.79, -0.455);
        rig.add(frontGuard);
        var lowerGuard = new THREE.Mesh(getBoxGeo(0.04, 0.04, 0.05), cartPlasticMat);
        lowerGuard.position.set(s * 0.22, 0.44, -0.425);
        rig.add(lowerGuard);
      });

      // Foldable teal plastic child-seat flap inside rear of basket
      var seatFlap = new THREE.Mesh(getBoxGeo(0.46, 0.16, 0.016), cartPlasticMat);
      seatFlap.position.set(0, 0.72, 0.24);
      seatFlap.rotation.x = -0.18;
      rig.add(seatFlap);
      var seatBase = new THREE.Mesh(getBoxGeo(0.46, 0.014, 0.14), cartChromeMat);
      seatBase.position.set(0, 0.64, 0.30);
      rig.add(seatBase);

      // Branded TezSavdo Push Handlebar (y = 0.94m, z = +0.45m)
      var handleBar = new THREE.Mesh(getCylGeo(0.021, 0.021, 0.48, 16), handleBrandMat);
      handleBar.rotation.z = Math.PI / 2;
      handleBar.rotation.x = -0.45;
      handleBar.position.set(0, 0.94, 0.45);
      rig.add(handleBar);
      [-0.255, 0.255].forEach(function (hx) {
        var endCap = new THREE.Mesh(getSphGeo(0.028, 10, 8), cartPlasticMat);
        endCap.position.set(hx, 0.94, 0.45);
        rig.add(endCap);
      });

      // Container for 3D products sitting SOLIDLY ON THE WIRE FLOOR (y = 0.438m)
      var itemsGroup = new THREE.Group();
      itemsGroup.position.set(0, 0.438, -0.06);
      rig.add(itemsGroup);

      return { rig: rig, itemsGroup: itemsGroup, wheelGroups: wheelRollGroups };
    }

    // -------------------------------------------------------------------------
    // Store people: ultra-realistic sculpted shoppers & cashiers
    // 40x30 anatomical head, 512x512 portrait face + skin pores, glossy corneas,
    // eye blinking, TubeGeometry flowing hair / draped silk hijab, layered 3D
    // jackets/collars/tunics, sculpted limbs, 5-finger hands & realistic shoes.
    // -------------------------------------------------------------------------
    var people = [];
    var personMats = {};
    var faceTexCache = {};
    var outfitTexCache = {};
    var hairTexCache = {};

    // Soft radial contact shadow under feet & trolley
    var personShadowCanvas = document.createElement("canvas");
    personShadowCanvas.width = 64;
    personShadowCanvas.height = 64;
    (function drawPersonShadow() {
      var pc = personShadowCanvas.getContext("2d");
      var grd = pc.createRadialGradient(32, 32, 4, 32, 32, 30);
      grd.addColorStop(0, "rgba(6,10,16,0.44)");
      grd.addColorStop(0.55, "rgba(6,10,16,0.20)");
      grd.addColorStop(1, "rgba(6,10,16,0)");
      pc.fillStyle = grd;
      pc.fillRect(0, 0, 64, 64);
    })();
    var personShadowTex = new THREE.CanvasTexture(personShadowCanvas);
    var personShadowMat = new THREE.MeshBasicMaterial({
      map: personShadowTex,
      transparent: true,
      depthWrite: false,
      opacity: 0.82
    });

    // -------------------------------------------------------------------------
    // DO'KON TASHQARISI — eshikdan chiqqanda haqiqiy ko'cha: yo'lak, avtoturargoh, xarid aravachalari,
    // daraxtlar, ko'cha chiroqlari, mashinalar, asfalt yo'l va narigi betdagi shaharcha.
    // Hammasi protsedura geometriya (tashqi tarmoq yo'q); yorug'lik mavzuga qarab `refreshOutdoorTheme` da.
    // -------------------------------------------------------------------------
    var refreshOutdoorTheme = function () {};
    var loadExteriorCars = function () {};
    (function buildExterior() {
      var CURB_Z = FRONT_Z + 12.5;          // 32.9 — kengaytirilgan yo'lak cheti
      var ROAD_Z0 = CURB_Z + 0.24;          // 33.14 — keng ko'cha (4 qator) boshi
      var ROAD_Z1 = ROAD_Z0 + 13.2;         // 46.34 — narigi yo'lak boshi
      var FAR_WALK_Z1 = ROAD_Z1 + 3.4;      // 49.74
      var BUILDING_Z = FAR_WALK_Z1 - 0.15;  // 49.59 — binolar jabhasi

      function makeCanvasTex(w, h, paint) {
        var cv = document.createElement("canvas");
        cv.width = w; cv.height = h;
        var tx = new THREE.CanvasTexture(cv);
        tx.colorSpace = THREE.SRGBColorSpace;
        tx.anisotropy = maxAniso;
        return { canvas: cv, tex: tx, paint: paint };
      }
      function drawTex(t) { t.paint(t.canvas.getContext("2d")); t.tex.needsUpdate = true; }
      function box(parent, mat, w, h, d, x, y, z) {
        var m = new THREE.Mesh(getBoxGeo(w, h, d), mat);
        m.position.set(x, y, z);
        (parent || scene).add(m);
        return m;
      }
      function cyl(parent, mat, rt, rb, h, seg, x, y, z) {
        var m = new THREE.Mesh(getCylGeo(rt, rb, h, seg), mat);
        m.position.set(x, y, z);
        (parent || scene).add(m);
        return m;
      }
      function blobShadow(parent, w, d, x, y, z, opacity) {
        var mat = new THREE.MeshBasicMaterial({ map: personShadowTex, transparent: true, depthWrite: false, opacity: opacity == null ? 0.58 : opacity });
        var m = new THREE.Mesh(new THREE.PlaneGeometry(w, d), mat);
        m.rotation.x = -Math.PI / 2;
        m.position.set(x, y == null ? 0.012 : y, z);
        m.renderOrder = 2;
        parent.add(m);
        return m;
      }
      function instanced(list, mat) {
        if (!list.length) return null;
        var mesh = new THREE.InstancedMesh(getBoxGeo(1, 1, 1), mat, list.length);
        var d = new THREE.Object3D();
        for (var i = 0; i < list.length; i++) {
          var it = list[i];
          d.position.set(it[0], it[1], it[2]);
          d.rotation.set(0, it[6] || 0, 0);
          d.scale.set(it[3], it[4], it[5]);
          d.updateMatrix();
          mesh.setMatrixAt(i, d.matrix);
        }
        mesh.receiveShadow = false;
        scene.add(mesh);
        return mesh;
      }

      // --- Yer qoplamalari -------------------------------------------------
      var paverT = makeCanvasTex(512, 512, function (ctx) {
        var rnd = seeded(11);
        ctx.fillStyle = "#9a978f";
        ctx.fillRect(0, 0, 512, 512);
        for (var gy = 0; gy < 4; gy++) {
          for (var gx = 0; gx < 4; gx++) {
            var tone = 188 + Math.round((rnd() - 0.5) * 22);
            ctx.fillStyle = "rgb(" + tone + "," + (tone - 2) + "," + (tone - 9) + ")";
            ctx.fillRect(gx * 128 + 3, gy * 128 + 3, 122, 122);
            for (var k = 0; k < 24; k++) {
              ctx.fillStyle = rnd() > 0.5 ? "rgba(255,255,255,0.12)" : "rgba(40,38,34,0.10)";
              var sz = 1 + rnd() * 2.6;
              ctx.fillRect(gx * 128 + 5 + rnd() * 112, gy * 128 + 5 + rnd() * 112, sz, sz);
            }
          }
        }
      });
      paverT.tex.wrapS = paverT.tex.wrapT = THREE.RepeatWrapping;
      paverT.tex.repeat.set(24, 5.4);
      drawTex(paverT);
      var paverMat = new THREE.MeshStandardMaterial({ map: paverT.tex, roughness: 0.9, metalness: 0.02 });

      var asphaltT = makeCanvasTex(256, 256, function (ctx) {
        var rnd = seeded(23);
        ctx.fillStyle = "#40454c";
        ctx.fillRect(0, 0, 256, 256);
        for (var i = 0; i < 2400; i++) {
          var v = 46 + Math.round(rnd() * 42);
          ctx.fillStyle = "rgba(" + v + "," + (v + 3) + "," + (v + 7) + ",0.7)";
          ctx.fillRect(rnd() * 256, rnd() * 256, 1.4, 1.4);
        }
        for (var j = 0; j < 7; j++) {
          ctx.fillStyle = "rgba(18,20,24,0.16)";
          ctx.fillRect(rnd() * 256, rnd() * 256, 36 + rnd() * 70, 8 + rnd() * 20);
        }
      });
      asphaltT.tex.wrapS = asphaltT.tex.wrapT = THREE.RepeatWrapping;
      asphaltT.tex.repeat.set(22, 4.4);
      drawTex(asphaltT);
      var asphaltMat = new THREE.MeshStandardMaterial({ map: asphaltT.tex, roughness: 0.94, metalness: 0.03 });

      var concreteMat = new THREE.MeshStandardMaterial({ color: 0xc9c7c0, roughness: 0.88, metalness: 0.02 });
      var whitePaintMat = new THREE.MeshStandardMaterial({ color: 0xe9eaec, roughness: 0.7 });
      var yellowPaintMat = new THREE.MeshStandardMaterial({ color: 0xe2b53b, roughness: 0.66 });

      var plazaDepth = CURB_Z - FRONT_Z - 0.02;
      var plaza = new THREE.Mesh(new THREE.PlaneGeometry(52, plazaDepth), paverMat);
      plaza.rotation.x = -Math.PI / 2;
      plaza.position.set(0, 0.004, FRONT_Z + 0.01 + plazaDepth / 2);
      scene.add(plaza);

      var farWalkDepth = FAR_WALK_Z1 - ROAD_Z1;
      var farWalk = new THREE.Mesh(new THREE.PlaneGeometry(104, farWalkDepth), paverMat);
      farWalk.rotation.x = -Math.PI / 2;
      farWalk.position.set(0, 0.004, ROAD_Z1 + farWalkDepth / 2);
      scene.add(farWalk);

      var roadDepth = ROAD_Z1 - ROAD_Z0;
      var road = new THREE.Mesh(new THREE.PlaneGeometry(104, roadDepth), asphaltMat);
      road.rotation.x = -Math.PI / 2;
      road.position.set(0, -0.03, ROAD_Z0 + roadDepth / 2);
      scene.add(road);

      // Yo'lak cheti (bort) va narigi tomon bordyuri
      box(scene, concreteMat, 100, 0.16, 0.28, 0, 0.06, CURB_Z);
      box(scene, concreteMat, 100, 0.16, 0.26, 0, 0.06, ROAD_Z1);
      box(scene, concreteMat, 100, 0.14, 0.22, 0, 0.05, FAR_WALK_Z1);

      // --- Keng ko'cha chiziqlari: 4 qator, qo'sh sariq markaz, piyodalar o'tish yo'lagi ---
      var stripes = [];
      stripes.push([0, 0.006, ROAD_Z0 + 0.22, 100, 0.005, 0.14]);
      stripes.push([0, 0.006, ROAD_Z1 - 0.22, 100, 0.005, 0.14]);
      var roadMidZ = (ROAD_Z0 + ROAD_Z1) / 2;
      for (var dx = -46; dx <= 46; dx += 4.6) {
        if (dx > -3.6 && dx < 6.4) continue;
        stripes.push([dx, 0.006, ROAD_Z0 + (roadMidZ - ROAD_Z0) / 2, 2.5, 0.005, 0.15]);
        stripes.push([dx, 0.006, (roadMidZ + ROAD_Z1) / 2, 2.5, 0.005, 0.15]);
      }
      var zwX = 1.3;
      var zwW = 2.9;
      var zwCount = 0;
      for (var zi = 0; zi < 20; zi++) {
        var zz = ROAD_Z0 + 0.62 + zi * 0.86;
        if (zz > ROAD_Z1 - 0.45) break;
        stripes.push([zwX, 0.006, zz, zwW, 0.006, 0.44]);
        zwCount++;
      }
      instanced(stripes, whitePaintMat);
      // Qo'sh sariq markaz chizig'i (o'tish yo'lagi oldida uziladi)
      var yellowLines = [];
      yellowLines.push([-24.2, 0.006, roadMidZ - 0.19, 47, 0.005, 0.12]);
      yellowLines.push([-24.2, 0.006, roadMidZ + 0.19, 47, 0.005, 0.12]);
      yellowLines.push([27.0, 0.006, roadMidZ - 0.19, 46, 0.005, 0.12]);
      yellowLines.push([27.0, 0.006, roadMidZ + 0.19, 46, 0.005, 0.12]);
      instanced(yellowLines, yellowPaintMat);
      // To'xtash chiziqlari (o'tish yo'lagi oldida)
      var stopLines = [];
      stopLines.push([-3.2, 0.006, ROAD_Z0 + 0.8, 9.0, 0.005, 0.24]);
      stopLines.push([8.6, 0.006, ROAD_Z1 - 0.8, 9.0, 0.005, 0.24]);
      instanced(stopLines, whitePaintMat);

      var bayZ = FRONT_Z + 4.65;
      var bayLen = 5.8;
      var bayLeftBounds = [-21.2, -18.3, -15.4, -12.5, -9.6, -6.7];
      var bayRightBounds = [8.8, 11.7, 14.6, 17.5, 20.4];
      var bayLeftCenters = [-19.75, -16.85, -13.95, -11.05, -8.15];
      var bayRightCenters = [10.25, 13.15, 16.05, 18.95];
      var bayLines = [];
      bayLeftBounds.concat(bayRightBounds).forEach(function (lx) {
        bayLines.push([lx, 0.012, bayZ, 0.1, 0.004, bayLen]);
      });
      bayLines.push([-13.95, 0.012, bayZ - bayLen / 2, 14.5, 0.005, 0.1]);
      bayLines.push([14.6, 0.012, bayZ - bayLen / 2, 11.6, 0.005, 0.1]);
      bayLines.push([-13.95, 0.012, bayZ + bayLen / 2, 14.5, 0.005, 0.1]);
      bayLines.push([14.6, 0.012, bayZ + bayLen / 2, 11.6, 0.005, 0.1]);
      instanced(bayLines, whitePaintMat);
      // Beton g'ildirak to'xtatgichlari (har to'xtash joyida)
      bayLeftCenters.concat(bayRightCenters).forEach(function (cx) {
        box(scene, concreteMat, 1.65, 0.1, 0.2, cx, 0.062, bayZ - bayLen / 2 + 0.38);
        box(scene, yellowPaintMat, 0.42, 0.012, 0.21, cx, 0.118, bayZ - bayLen / 2 + 0.38);
      });

      // --- Tashqi jabhani bezash: qoplama panellar, katta sildli TezSavdo belgisi, reklama lightboxlari ---
      var cladT = makeCanvasTex(512, 256, function (ctx) {
        ctx.fillStyle = "#343c44";
        ctx.fillRect(0, 0, 512, 256);
        var rnd = seeded(41);
        for (var i = 0; i < 900; i++) {
          var v = 44 + Math.round(rnd() * 26);
          ctx.fillStyle = "rgba(" + v + "," + (v + 5) + "," + (v + 9) + ",0.5)";
          ctx.fillRect(rnd() * 512, rnd() * 256, 2, 2);
        }
        ctx.strokeStyle = "rgba(15,20,25,0.55)";
        ctx.lineWidth = 3;
        for (var x = 0; x <= 512; x += 128) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, 256); ctx.stroke(); }
        for (var y = 0; y <= 256; y += 128) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(512, y); ctx.stroke(); }
        ctx.strokeStyle = "rgba(255,255,255,0.06)";
        ctx.lineWidth = 1;
        for (var x2 = 2; x2 <= 512; x2 += 128) { ctx.beginPath(); ctx.moveTo(x2, 0); ctx.lineTo(x2, 256); ctx.stroke(); }
      });
      cladT.tex.wrapS = cladT.tex.wrapT = THREE.RepeatWrapping;
      cladT.tex.repeat.set(5, 1.2);
      drawTex(cladT);
      var cladMat = new THREE.MeshStandardMaterial({ map: cladT.tex, roughness: 0.56, metalness: 0.24 });
      [-12.55, 12.55].forEach(function (cx) {
        var panel = new THREE.Mesh(new THREE.PlaneGeometry(18.7, 2.95), cladMat);
        panel.position.set(cx, 1.47, FRONT_Z + 0.116);
        scene.add(panel);
      });
      var plinthMat = new THREE.MeshStandardMaterial({ color: 0x1c2329, roughness: 0.5, metalness: 0.3 });
      box(scene, plinthMat, 18.7, 0.2, 0.1, -12.55, 0.1, FRONT_Z + 0.12);
      box(scene, plinthMat, 18.7, 0.2, 0.1, 12.55, 0.1, FRONT_Z + 0.12);

      // Katta yoritilgan do'kon belgisi (jabha tepasida)
      var bigSignT = makeCanvasTex(1024, 128, function (ctx) {
        ctx.fillStyle = "#10181d";
        ctx.fillRect(0, 0, 1024, 128);
        ctx.fillStyle = "#0d7490";
        ctx.fillRect(0, 0, 1024, 6);
        ctx.fillRect(0, 122, 1024, 6);
        ctx.fillStyle = "#0d7490";
        ctx.beginPath();
        ctx.roundRect(44, 26, 76, 76, 16);
        ctx.fill();
        dmBrandMark(ctx, 44, 26, 76);
        ctx.textBaseline = "middle";
        ctx.textAlign = "left";
        ctx.fillStyle = "#ffffff";
        ctx.font = "800 54px system-ui, sans-serif";
        ctx.fillText("Tez", 136, 64);
        var tezW = ctx.measureText("Tez").width;
        ctx.fillStyle = "#3fc0d4";
        ctx.fillText("Savdo", 136 + tezW, 64);
        var brandEnd = 136 + tezW + ctx.measureText("Savdo").width;
        ctx.font = "700 30px system-ui, sans-serif";
        ctx.fillText("SUPERMARKET", brandEnd + 20, 65);
        ctx.fillStyle = "#cbd5e1";
        ctx.font = "600 21px monospace";
        ctx.textAlign = "right";
        ctx.fillText("E-POS · PLU · SYNC · 24/7", 980, 65);
        ctx.textAlign = "left";
      });
      drawTex(bigSignT);
      var bigSignMat = new THREE.MeshStandardMaterial({ map: bigSignT.tex, roughness: 0.35, metalness: 0.1, emissive: 0xffffff, emissiveMap: bigSignT.tex, emissiveIntensity: 0.3 });
      var bigSign = new THREE.Mesh(new THREE.PlaneGeometry(13.6, 1.55), bigSignMat);
      bigSign.position.set(1.3, 3.56, FRONT_Z + 0.285);
      scene.add(bigSign);

      // Jabhadagi reklama lightboxlari
      var ad1T = makeCanvasTex(512, 220, function (ctx) {
        ctx.fillStyle = "#0b4f64";
        ctx.fillRect(0, 0, 512, 220);
        ctx.fillStyle = "#0d7490";
        ctx.fillRect(0, 0, 512, 14);
        ctx.fillStyle = "#3fc0d4";
        ctx.fillRect(30, 38, 10, 144);
        ctx.fillStyle = "#ffffff";
        ctx.font = "800 36px system-ui, sans-serif";
        ctx.fillText("TezSavdo Market", 58, 86);
        ctx.fillStyle = "#bdeaf3";
        ctx.font = "600 23px system-ui, sans-serif";
        ctx.fillText("Kassa · Ombor · Hisobot", 58, 126);
        ctx.fillStyle = "#ffffff";
        ctx.font = "600 18px monospace";
        ctx.fillText("E-POS · SYNC · PLU · 24/7", 58, 170);
        ctx.fillStyle = "#0d7490";
        ctx.beginPath(); ctx.arc(438, 112, 44, 0, 6.2832); ctx.fill();
        dmBrandMark(ctx, 402, 76, 72);
      });
      drawTex(ad1T);
      var ad2T = makeCanvasTex(512, 220, function (ctx) {
        ctx.fillStyle = "#f6f7f4";
        ctx.fillRect(0, 0, 512, 220);
        ctx.fillStyle = "#0d7490";
        ctx.fillRect(0, 0, 512, 16);
        ctx.fillStyle = "#0f172a";
        ctx.font = "800 34px system-ui, sans-serif";
        ctx.fillText("Xarid qilish oson!", 34, 86);
        ctx.fillStyle = "#475569";
        ctx.font = "600 22px system-ui, sans-serif";
        ctx.fillText("Tez kassa · Yangi mahsulotlar", 34, 126);
        ctx.fillStyle = "#0d7490";
        ctx.fillRect(34, 152, 200, 38);
        ctx.fillStyle = "#ffffff";
        ctx.font = "700 20px system-ui, sans-serif";
        ctx.fillStyle = "#ffffff";
        ctx.fillText("TezSavdo · POS", 54, 178);
        ctx.fillStyle = "#e2e8f0";
        ctx.beginPath(); ctx.arc(432, 118, 54, 0, 6.2832); ctx.fill();
        ctx.fillStyle = "#0d7490";
        ctx.fillRect(400, 104, 64, 10);
        ctx.fillRect(400, 122, 64, 10);
        ctx.fillStyle = "#3fc0d4";
        ctx.fillRect(400, 86, 64, 10);
      });
      drawTex(ad2T);
      var lightboxMats = [];
      [[-9.4, 2.4, ad1T], [10.2, 2.4, ad2T]].forEach(function (it) {
        var mat = new THREE.MeshStandardMaterial({ map: it[2].tex, roughness: 0.4, metalness: 0.05, emissive: 0xffffff, emissiveMap: it[2].tex, emissiveIntensity: 0.5 });
        lightboxMats.push(mat);
        var m = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 1.8), mat);
        m.position.set(it[0], it[1], FRONT_Z + 0.14);
        scene.add(m);
        box(scene, darkMetalMat, 4.6, 2.0, 0.06, it[0], it[1], FRONT_Z + 0.1);
      });

      // Eshik usti soyaboni (cantilever canopy) va uning LED chiroqlari
      var canopyGlass = box(scene, glassMat, 6.2, 0.035, 1.32, 1.3, 3.0, FRONT_Z + 0.72);
      canopyGlass.castShadow = false;
      box(scene, darkMetalMat, 6.34, 0.11, 1.36, 1.3, 3.065, FRONT_Z + 0.72);
      box(scene, darkMetalMat, 6.34, 0.16, 0.07, 1.3, 3.04, FRONT_Z + 1.4);
      // Osma tirgak qo'yilmaydi: konsolli soyabon, tirgak esa belgi yozuvini kesib o'tardi
      var canopyLampMat = new THREE.MeshStandardMaterial({ color: 0xfff6df, emissive: 0xffedc2, emissiveIntensity: 0.5, roughness: 0.3 });
      [[-0.8], [1.3], [3.4]].forEach(function (it) {
        var lamp = box(scene, canopyLampMat, 0.42, 0.025, 0.12, it[0], 2.995, FRONT_Z + 0.78);
        lamp.castShadow = false;
      });

      // Eshik oldidagi tashqi gilamcha
      var matT = makeCanvasTex(256, 128, function (ctx) {
        ctx.fillStyle = "#0b4f64";
        ctx.fillRect(0, 0, 256, 128);
        ctx.strokeStyle = "#3fc0d4";
        ctx.lineWidth = 6;
        ctx.strokeRect(9, 9, 238, 110);
        ctx.fillStyle = "#e6f7fb";
        ctx.font = "800 30px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("TezSavdo", 128, 54);
        ctx.font = "600 14px monospace";
        ctx.fillStyle = "#9fe4f0";
        ctx.fillText("WELCOME · 24/7", 128, 88);
      });
      drawTex(matT);
      var outMat = new THREE.Mesh(new THREE.PlaneGeometry(2.75, 1.15), new THREE.MeshStandardMaterial({ map: matT.tex, roughness: 0.95 }));
      outMat.rotation.set(-Math.PI / 2, 0, Math.PI);
      outMat.position.set(1.3, 0.009, FRONT_Z + 0.92);
      scene.add(outMat);

      // --- Xarid aravachalari to'xtash joyi (kirish o'ng tomonida, devor yonida) ---
      box(scene, darkMetalMat, 2.9, 0.02, 0.08, 6.9, 0.014, FRONT_Z + 0.55);
      box(scene, darkMetalMat, 2.9, 0.02, 0.08, 6.9, 0.014, FRONT_Z + 1.55);
      [[6.25, 1.1], [7.05, 1.1]].forEach(function (tpos) {
        var tr = buildShoppingTrolley(false, personShadowMat);
        tr.rig.position.set(tpos[0], 0, FRONT_Z + tpos[1]);
        tr.rig.rotation.y = 0.04 * (tpos[0] - 6.6);
        scene.add(tr.rig);
      });
      OUT_BLOCKERS.push([5.55, 8.25, FRONT_Z + 0.45, FRONT_Z + 1.85]);

      // --- Ko'cha jihozlari: skameyka, axlat qutisi, gul tuvaklari, A-frame e'lon ---
      var benchG = new THREE.Group();
      benchG.position.set(-6.3, 0, FRONT_Z + 0.95);
      [-0.55, 0.55].forEach(function (lx) {
        box(benchG, darkMetalMat, 0.085, 0.42, 0.58, lx, 0.21, 0);
        box(benchG, darkMetalMat, 0.085, 0.78, 0.07, lx, 0.39, 0.27);
        box(benchG, darkMetalMat, 0.085, 0.06, 0.62, lx, 0.62, -0.02);
      });
      for (var bs = 0; bs < 4; bs++) box(benchG, oakMat, 1.55, 0.045, 0.12, 0, 0.43, -0.22 + bs * 0.145);
      for (var bs2 = 0; bs2 < 3; bs2++) box(benchG, oakMat, 1.55, 0.12, 0.045, 0, 0.55 + bs2 * 0.135, 0.29);
      scene.add(benchG);
      blobShadow(benchG, 2.1, 1.2, 0, 0.012, 0.05, 0.42);
      OUT_BLOCKERS.push([-7.15, -5.45, FRONT_Z + 0.62, FRONT_Z + 1.32]);

      var binG = new THREE.Group();
      binG.position.set(3.75, 0, FRONT_Z + 0.86);
      var binMat = new THREE.MeshStandardMaterial({ color: 0x1f4f46, roughness: 0.55, metalness: 0.25 });
      cyl(binG, binMat, 0.27, 0.23, 0.78, 14, 0, 0.39, 0);
      cyl(binG, darkMetalMat, 0.29, 0.29, 0.06, 14, 0, 0.8, 0);
      cyl(binG, new THREE.MeshStandardMaterial({ color: 0x0b1210, roughness: 0.9 }), 0.19, 0.19, 0.03, 12, 0, 0.835, 0);
      scene.add(binG);
      blobShadow(binG, 0.85, 0.85, 3.75, 0.011, FRONT_Z + 0.86, 0.5);
      OUT_BLOCKERS.push([3.42, 4.08, FRONT_Z + 0.55, FRONT_Z + 1.18]);

      var potMat = new THREE.MeshStandardMaterial({ color: 0x515a61, roughness: 0.72, metalness: 0.08 });
      var bushMat = new THREE.MeshStandardMaterial({ color: 0x2f6b3f, roughness: 0.86 });
      var bushGeo = new THREE.SphereGeometry(1, 8, 6);
      function makePot(x, z, s) {
        var g = new THREE.Group();
        g.position.set(x, 0, z);
        cyl(g, potMat, 0.31 * s, 0.24 * s, 0.5 * s, 12, 0, 0.25 * s, 0);
        var b1 = new THREE.Mesh(bushGeo, bushMat);
        b1.position.set(0, 0.82 * s, 0); b1.scale.setScalar(0.36 * s); g.add(b1);
        var b2 = new THREE.Mesh(bushGeo, bushMat);
        b2.position.set(0.17 * s, 0.72 * s, 0.08 * s); b2.scale.setScalar(0.24 * s); g.add(b2);
        var b3 = new THREE.Mesh(bushGeo, bushMat);
        b3.position.set(-0.16 * s, 0.7 * s, -0.07 * s); b3.scale.setScalar(0.22 * s); g.add(b3);
        scene.add(g);
        blobShadow(g, 1.0 * s, 1.0 * s, 0, 0.011, 0, 0.45);
        OUT_BLOCKERS.push([x - 0.32 * s, x + 0.32 * s, z - 0.32 * s, z + 0.32 * s]);
      }
      makePot(-3.65, FRONT_Z + 0.85, 1.05);
      makePot(9.35, FRONT_Z + 0.85, 1.0);

      // A-frame reklama taxtasi (chap tomonda, vitrina oldida)
      var afT = makeCanvasTex(256, 300, function (ctx) {
        ctx.fillStyle = "#0f2a33";
        ctx.fillRect(0, 0, 256, 300);
        ctx.strokeStyle = "#d4a472";
        ctx.lineWidth = 10;
        ctx.strokeRect(8, 8, 240, 284);
        ctx.fillStyle = "#f8fafc";
        ctx.font = "800 40px system-ui, sans-serif";
        ctx.textAlign = "center";
        ctx.fillText("TezSavdo", 128, 86);
        ctx.fillStyle = "#3fc0d4";
        ctx.fillRect(34, 108, 188, 6);
        ctx.fillStyle = "#f8fafc";
        ctx.font = "800 52px system-ui, sans-serif";
        ctx.fillText("-30%", 128, 176);
        ctx.fillStyle = "#bdeaf3";
        ctx.font = "700 22px system-ui, sans-serif";
        ctx.fillText("CHEGIRMALAR", 128, 218);
        ctx.font = "600 15px monospace";
        ctx.fillStyle = "#9fe4f0";
        ctx.fillText("POS · E-POS", 128, 250);
        ctx.textAlign = "left";
      });
      drawTex(afT);
      var afFrame = new THREE.Group();
      afFrame.position.set(-1.75, 0, FRONT_Z + 2.05);
      afFrame.rotation.y = 0.26;
      var afBoardMat = new THREE.MeshStandardMaterial({ map: afT.tex, roughness: 0.65 });
      var afFront = new THREE.Mesh(new THREE.PlaneGeometry(0.86, 1.02), afBoardMat);
      afFront.position.set(0, 0.62, 0.17);
      afFront.rotation.x = -0.18;
      afFrame.add(afFront);
      var afBack = new THREE.Mesh(new THREE.PlaneGeometry(0.86, 1.02), afBoardMat);
      afBack.position.set(0, 0.62, -0.17);
      afBack.rotation.y = Math.PI;
      afBack.rotation.x = 0.18;
      afFrame.add(afBack);
      box(afFrame, oakMat, 0.92, 0.05, 0.06, 0, 1.13, 0);
      scene.add(afFrame);
      blobShadow(afFrame, 1.3, 0.9, 0, 0.012, 0, 0.4);
      OUT_BLOCKERS.push([-2.35, -1.15, FRONT_Z + 1.7, FRONT_Z + 2.4]);

      // --- Daraxtlar (kursi yonida, kvadrat guldon ichida) ---
      var planterMat = new THREE.MeshStandardMaterial({ color: 0x8c8f93, roughness: 0.86 });
      var soilMat = new THREE.MeshStandardMaterial({ color: 0x3d2f24, roughness: 0.96 });
      var trunkMat = new THREE.MeshStandardMaterial({ color: 0x5b4636, roughness: 0.9 });
      var leafT = makeCanvasTex(128, 128, function (ctx) {
        var rnd = seeded(91);
        ctx.fillStyle = "#3b6a3b";
        ctx.fillRect(0, 0, 128, 128);
        for (var li = 0; li < 900; li++) {
          ctx.fillStyle = rnd() > 0.5 ? "rgba(94,146,74,0.5)" : "rgba(26,58,30,0.5)";
          ctx.beginPath();
          ctx.arc(rnd() * 128, rnd() * 128, 1.5 + rnd() * 4.5, 0, 6.2832);
          ctx.fill();
        }
      });
      leafT.tex.wrapS = leafT.tex.wrapT = THREE.RepeatWrapping;
      leafT.tex.repeat.set(2, 2);
      drawTex(leafT);
      var leafMats = [
        new THREE.MeshStandardMaterial({ map: leafT.tex, roughness: 0.9, metalness: 0.0 }),
        new THREE.MeshStandardMaterial({ map: leafT.tex, color: 0xd7e6c8, roughness: 0.9, metalness: 0.0 })
      ];
      var leafGeo = new THREE.SphereGeometry(1, 10, 7);
      function makeTree(x, z, s, seed) {
        var g = new THREE.Group();
        g.position.set(x, 0, z);
        box(g, planterMat, 1.05 * s, 0.32, 1.05 * s, 0, 0.16, 0);
        box(g, soilMat, 0.92 * s, 0.04, 0.92 * s, 0, 0.33, 0);
        var tr = cyl(g, trunkMat, 0.068 * s, 0.108 * s, 2.1 * s, 8, 0, 1.38 * s, 0);
        tr.castShadow = false;
        var rnd = seeded(seed);
        for (var i = 0; i < 7; i++) {
          var r = (0.46 + rnd() * 0.3) * s;
          var leaf = new THREE.Mesh(leafGeo, leafMats[i % 2]);
          leaf.position.set((rnd() - 0.5) * 0.74 * s, (2.15 + rnd() * 1.0) * s, (rnd() - 0.5) * 0.68 * s);
          leaf.scale.set(r, r * 0.88, r);
          leaf.castShadow = false;
          g.add(leaf);
        }
        scene.add(g);
        blobShadow(g, 2.35 * s, 2.35 * s, 0, 0.012, 0.15, 0.45);
        OUT_BLOCKERS.push([x - 0.56 * s, x + 0.56 * s, z - 0.56 * s, z + 0.56 * s]);
      }
      makeTree(-19.65, CURB_Z - 1.65, 1.12, 51);
      makeTree(-13.25, CURB_Z - 1.65, 1.04, 52);
      makeTree(-6.35, CURB_Z - 1.65, 1.08, 53);
      makeTree(8.9, CURB_Z - 1.65, 1.06, 54);
      makeTree(15.25, CURB_Z - 1.65, 1.0, 55);
      makeTree(20.35, CURB_Z - 1.65, 1.1, 56);

      // --- Ko'cha chiroqlari (kechasi yonadi, 4 ta ustun yo'l tomon egilgan) ---
      var lampPoleMat = new THREE.MeshStandardMaterial({ color: 0x3a424b, roughness: 0.42, metalness: 0.6 });
      var lampHeadMat = new THREE.MeshStandardMaterial({ color: 0xfff4d8, emissive: 0xffe9b5, emissiveIntensity: 0.0, roughness: 0.3 });
      [[-17.3, -1], [-4.2, -1], [6.4, -1], [18.1, -1]].forEach(function (lp) {
        var g = new THREE.Group();
        g.position.set(lp[0], 0, CURB_Z - 0.7);
        cyl(g, lampPoleMat, 0.075, 0.11, 5.3, 10, 0, 2.65, 0);
        box(g, lampPoleMat, 0.07, 0.07, 1.15, 0, 5.25, lp[1] * -0.5);
        var head = box(g, lampHeadMat, 0.26, 0.07, 0.62, 0, 5.19, lp[1] * -0.95);
        head.castShadow = false;
        scene.add(g);
        OUT_BLOCKERS.push([lp[0] - 0.18, lp[0] + 0.18, CURB_Z - 0.88, CURB_Z - 0.52]);
      });

      // Yo'lak chetidagi ustunlar (bollardlar) — piyodalar o'tish joyidan tashqari
      var bollardMat = new THREE.MeshStandardMaterial({ color: 0x27313a, roughness: 0.42, metalness: 0.6 });
      var bollardGeo = new THREE.CylinderGeometry(0.075, 0.095, 0.86, 10);
      var bollardPos = [];
      for (var bx2 = -20.6; bx2 <= 20.9; bx2 += 2.55) {
        if (bx2 > -1.0 && bx2 < 3.8) continue;
        bollardPos.push(bx2);
      }
      var bollards = new THREE.InstancedMesh(bollardGeo, bollardMat, bollardPos.length);
      var bd = new THREE.Object3D();
      var bBandMat = new THREE.MeshStandardMaterial({ color: 0xdfe6ee, roughness: 0.28, metalness: 0.5 });
      var bollardBands = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.08, 0.08, 0.07, 10), bBandMat, bollardPos.length);
      bollardPos.forEach(function (bx3, bi) {
        bd.position.set(bx3, 0.56, CURB_Z - 0.08);
        bd.updateMatrix();
        bollards.setMatrixAt(bi, bd.matrix);
        bd.position.y = 0.8;
        bd.updateMatrix();
        bollardBands.setMatrixAt(bi, bd.matrix);
      });
      scene.add(bollards);
      scene.add(bollardBands);

      // --- Chetlardagi past gulzollar (chegara) ---
      var hedgeMat = new THREE.MeshStandardMaterial({ color: 0x2d5f3a, roughness: 0.9, flatShading: true });
      [-21.78, 21.78].forEach(function (hx) {
        box(scene, concreteMat, 0.58, 0.5, 11.7, hx, 0.25, FRONT_Z + 6.1);
        box(scene, hedgeMat, 0.5, 0.66, 11.45, hx, 0.83, FRONT_Z + 6.1);
      });

      // --- Parklangan O'ZBEKISTON MAHALLIY MASHINALARI: Nexia, Damas, Cobalt, Onix, Tracker, BYD ---
      // Har biri o'z nisbatlari, bo'y profili (ExtrudeGeometry + haqiqiy g'ildirak arkalari), kuzov chiziqlari,
      // shisha, chiroqlar, panjara, disklar va davlat raqami bilan protsedura quriladi (tashqi tarmoq yo'q).
      var carGlassMat = new THREE.MeshPhysicalMaterial({
        color: 0x0a1117, roughness: 0.05, metalness: 0.55, clearcoat: 1.0, clearcoatRoughness: 0.03,
        envMapIntensity: 2.1, side: THREE.DoubleSide
      });
      var tireMat = new THREE.MeshStandardMaterial({ color: 0x131519, roughness: 0.86, metalness: 0.02, side: THREE.DoubleSide });
      var darkTrimMat = new THREE.MeshStandardMaterial({ color: 0x181c20, roughness: 0.5, metalness: 0.3 });
      var claddingMat = new THREE.MeshStandardMaterial({ color: 0x1d2125, roughness: 0.8, metalness: 0.08 });
      var chromeMat = new THREE.MeshStandardMaterial({ color: 0xd7dee6, roughness: 0.14, metalness: 0.96, envMapIntensity: 1.6 });
      var silverMat = new THREE.MeshStandardMaterial({ color: 0xb6bec6, roughness: 0.34, metalness: 0.78, envMapIntensity: 1.4 });
      var seamMat = new THREE.MeshStandardMaterial({ color: 0x14171a, roughness: 0.7, metalness: 0.1 });
      var wheelWellMat = new THREE.MeshStandardMaterial({ color: 0x0c0e10, roughness: 0.95, metalness: 0.0 });
      var rimBarrelMat = new THREE.MeshStandardMaterial({ color: 0x181b1e, roughness: 0.55, metalness: 0.55 });
      var headLens = new THREE.MeshPhysicalMaterial({ color: 0xc8d3dc, roughness: 0.06, metalness: 0.7, clearcoat: 1.0, clearcoatRoughness: 0.04, emissive: 0xfff4d4, emissiveIntensity: 0.05, envMapIntensity: 2.0 });
      var tailLens = new THREE.MeshPhysicalMaterial({ color: 0x8f0b12, roughness: 0.08, metalness: 0.25, clearcoat: 1.0, clearcoatRoughness: 0.04, emissive: 0xff1515, emissiveIntensity: 0.16, envMapIntensity: 1.8 });
      var amberLens = new THREE.MeshStandardMaterial({ color: 0xd98a16, roughness: 0.14, metalness: 0.15, emissive: 0xff9400, emissiveIntensity: 0.12, envMapIntensity: 1.4 });
      var drlLens = new THREE.MeshStandardMaterial({ color: 0xe8f6ff, roughness: 0.08, metalness: 0.1, emissive: 0xd6efff, emissiveIntensity: 0.55 });

      var plateMatCache = {};
      function plateMaterial(text) {
        if (plateMatCache[text]) return plateMatCache[text];
        var cv = document.createElement("canvas");
        cv.width = 256;
        cv.height = 64;
        var c = cv.getContext("2d");
        c.fillStyle = "#f4f5f2";
        c.fillRect(0, 0, 256, 64);
        c.fillStyle = "#0099b5";
        c.fillRect(0, 0, 26, 16);
        c.fillStyle = "#ffffff";
        c.fillRect(0, 16, 26, 16);
        c.fillStyle = "#1eb53a";
        c.fillRect(0, 32, 26, 32);
        c.fillStyle = "#ce1126";
        c.fillRect(0, 14, 26, 2);
        c.fillRect(0, 30, 26, 2);
        c.fillStyle = "#ffffff";
        c.fillRect(13, 21, 4, 4);
        c.fillStyle = "#101216";
        c.font = "800 33px ui-monospace, Menlo, monospace";
        c.textBaseline = "middle";
        c.fillText(text, 34, 33);
        c.strokeStyle = "#1a1d20";
        c.lineWidth = 5;
        c.strokeRect(2.5, 2.5, 251, 59);
        var tx = new THREE.CanvasTexture(cv);
        tx.colorSpace = THREE.SRGBColorSpace;
        tx.anisotropy = maxAniso;
        var mat = new THREE.MeshStandardMaterial({ map: tx, roughness: 0.42, metalness: 0.15 });
        plateMatCache[text] = mat;
        return mat;
      }
      var badgeMatCache = {};
      function badgeMaterial(name) {
        if (badgeMatCache[name]) return badgeMatCache[name];
        var cv = document.createElement("canvas");
        cv.width = 256;
        cv.height = 56;
        var c = cv.getContext("2d");
        c.clearRect(0, 0, 256, 56);
        c.font = "800 34px system-ui, sans-serif";
        c.textAlign = "center";
        c.textBaseline = "middle";
        c.fillStyle = "rgba(0,0,0,0.4)";
        c.fillText(name, 130, 30);
        c.fillStyle = "#e7eef5";
        c.fillText(name, 128, 27);
        var tx = new THREE.CanvasTexture(cv);
        tx.colorSpace = THREE.SRGBColorSpace;
        tx.anisotropy = maxAniso;
        var mat = new THREE.MeshBasicMaterial({ map: tx, transparent: true, depthWrite: false, alphaTest: 0.06 });
        badgeMatCache[name] = mat;
        return mat;
      }
      var rimMats = {};
      function rimMaterial(style) {
        if (rimMats[style]) return rimMats[style];
        var cv = document.createElement("canvas");
        cv.width = 128;
        cv.height = 128;
        var c = cv.getContext("2d");
        var cx = 64, cy = 64;
        c.fillStyle = "#0e1012";
        c.fillRect(0, 0, 128, 128);
        if (style === "steel") {
          c.fillStyle = "#b7bec6";
          c.beginPath(); c.arc(cx, cy, 59, 0, 6.2832); c.fill();
          c.fillStyle = "#8f979f";
          c.beginPath(); c.arc(cx, cy, 53, 0, 6.2832); c.fill();
          c.fillStyle = "#c7ced5";
          c.beginPath(); c.arc(cx, cy, 47, 0, 6.2832); c.fill();
          c.fillStyle = "#202428";
          for (var st = 0; st < 5; st++) {
            c.save();
            c.translate(cx, cy);
            c.rotate(st * 1.2566);
            c.beginPath();
            c.ellipse(0, -31, 8, 15, 0, 0, 6.2832);
            c.fill();
            c.restore();
          }
          c.fillStyle = "#9aa3ac";
          c.beginPath(); c.arc(cx, cy, 13, 0, 6.2832); c.fill();
          c.fillStyle = "#cfd6dc";
          c.beginPath(); c.arc(cx, cy, 7, 0, 6.2832); c.fill();
        } else {
          var bright = style === "sport" ? "#c8d2dc" : "#b8c1ca";
          var dark = style === "sport" ? "#1b2025" : "#22282e";
          c.strokeStyle = bright;
          c.lineWidth = 6;
          c.beginPath(); c.arc(cx, cy, 56, 0, 6.2832); c.stroke();
          c.strokeStyle = "#7c858e";
          c.lineWidth = 2;
          c.beginPath(); c.arc(cx, cy, 44, 0, 6.2832); c.stroke();
          c.fillStyle = dark;
          c.beginPath(); c.arc(cx, cy, 42, 0, 6.2832); c.fill();
          var nSpokes = style === "sport" ? 10 : 5;
          for (var sp = 0; sp < nSpokes; sp++) {
            c.save();
            c.translate(cx, cy);
            c.rotate((sp / nSpokes) * 6.2832);
            c.fillStyle = bright;
            if (style === "sport") {
              c.beginPath();
              c.moveTo(-3, -11); c.lineTo(-7, -54); c.lineTo(7, -54); c.lineTo(3, -11);
              c.closePath(); c.fill();
              c.fillStyle = "#6e7780";
              c.beginPath();
              c.moveTo(-1, -16); c.lineTo(-3, -50); c.lineTo(-1, -50); c.lineTo(1, -16);
              c.closePath(); c.fill();
            } else {
              c.beginPath();
              c.moveTo(-5, -12);
              c.quadraticCurveTo(-11, -34, -9, -54);
              c.lineTo(0, -54);
              c.quadraticCurveTo(-2, -34, 0, -16);
              c.lineTo(1, -12);
              c.closePath(); c.fill();
              c.beginPath();
              c.moveTo(5, -12);
              c.quadraticCurveTo(11, -34, 9, -54);
              c.lineTo(0, -54);
              c.quadraticCurveTo(2, -34, 0, -16);
              c.lineTo(-1, -12);
              c.closePath(); c.fill();
            }
            c.restore();
          }
          c.fillStyle = "#2b3138";
          c.beginPath(); c.arc(cx, cy, 15, 0, 6.2832); c.fill();
          c.fillStyle = bright;
          c.beginPath(); c.arc(cx, cy, 10, 0, 6.2832); c.fill();
          c.fillStyle = "#4a525b";
          for (var lug = 0; lug < 5; lug++) {
            var la = lug * 1.2566 + 0.3;
            c.beginPath();
            c.arc(cx + Math.cos(la) * 10, cy + Math.sin(la) * 10, 2.2, 0, 6.2832);
            c.fill();
          }
        }
        var tx = new THREE.CanvasTexture(cv);
        tx.colorSpace = THREE.SRGBColorSpace;
        tx.anisotropy = maxAniso;
        var faceMat = new THREE.MeshStandardMaterial({ map: tx, roughness: 0.34, metalness: 0.62, envMapIntensity: 1.4 });
        rimMats[style] = [rimBarrelMat, faceMat, faceMat];
        return rimMats[style];
      }
      var tireGeoCache = {};
      function tireGeometry(R, tw) {
        var key = R.toFixed(3) + ":" + tw.toFixed(3);
        if (tireGeoCache[key]) return tireGeoCache[key];
        var rimR = R * 0.63, hw = tw / 2;
        var pts = [
          new THREE.Vector2(rimR, -hw),
          new THREE.Vector2(R * 0.84, -hw - 0.004),
          new THREE.Vector2(R * 0.96, -hw + 0.016),
          new THREE.Vector2(R, -hw + 0.052),
          new THREE.Vector2(R, hw - 0.052),
          new THREE.Vector2(R * 0.96, hw - 0.016),
          new THREE.Vector2(R * 0.84, hw + 0.004),
          new THREE.Vector2(rimR, hw)
        ];
        var geo = new THREE.LatheGeometry(pts, 26);
        geo.rotateZ(Math.PI / 2);
        tireGeoCache[key] = geo;
        return geo;
      }
      var paintCache = {};
      function carPaint(hex) {
        if (paintCache[hex]) return paintCache[hex];
        paintCache[hex] = new THREE.MeshPhysicalMaterial({
          color: hex, roughness: 0.32, metalness: 0.42, clearcoat: 1.0, clearcoatRoughness: 0.055,
          envMapIntensity: 1.35
        });
        return paintCache[hex];
      }
      function extrudeProfileGeo(shape, width, bevel) {
        var geo = new THREE.ExtrudeGeometry(shape, {
          depth: Math.max(0.05, width - bevel * 2),
          bevelEnabled: true,
          bevelSegments: 2,
          bevelSize: bevel,
          bevelThickness: bevel,
          curveSegments: 10,
          steps: 1
        });
        geo.rotateY(-Math.PI / 2);
        geo.computeBoundingBox();
        var bb = geo.boundingBox;
        var wNow = bb.max.x - bb.min.x;
        if (wNow > 0.001) geo.scale(width / wNow, 1, 1);
        geo.computeBoundingBox();
        var cx = (geo.boundingBox.min.x + geo.boundingBox.max.x) / 2;
        geo.translate(-cx, 0, 0);
        return geo;
      }
      function sideWindowGeo(shape, side, xFace, thickness) {
        var geo = new THREE.ExtrudeGeometry(shape, { depth: thickness, bevelEnabled: false, curveSegments: 10, steps: 1 });
        geo.rotateY(-Math.PI / 2);
        if (side > 0) geo.translate(xFace + thickness, 0, 0);
        else geo.translate(xFace, 0, 0);
        return geo;
      }
      function quadMesh(parent, mat, pts) {
        var geo = new THREE.BufferGeometry();
        var arr = new Float32Array(12);
        for (var i = 0; i < 4; i++) {
          arr[i * 3] = pts[i][0];
          arr[i * 3 + 1] = pts[i][1];
          arr[i * 3 + 2] = pts[i][2];
        }
        geo.setAttribute("position", new THREE.BufferAttribute(arr, 3));
        geo.setIndex([0, 1, 2, 0, 2, 3]);
        geo.computeVertexNormals();
        var m = new THREE.Mesh(geo, mat);
        parent.add(m);
        return m;
      }
      function lineAt(z0, y0, z1, y1, y) {
        if (Math.abs(y1 - y0) < 1e-4) return z0;
        return z0 + (z1 - z0) * ((y - y0) / (y1 - y0));
      }
      function mixVal(a, b, t) {
        return a + (b - a) * t;
      }

      // Mahalliy avtomobillar spetsifikatsiyasi (o'lchamlar real modellarga yaqin, metr)
      var localCars = [
        {
          key: "nexia", badge: "NEXIA", plate: "01 A 777 NA", color: 0xb9bec4, rim: "steel",
          L: 4.48, W: 1.68, H: 1.42, frontOver: 0.86, wb: 2.52, wheelR: 0.30, tireW: 0.185, gc: 0.16,
          hoodFrontY: 0.74, cowlZ: -0.82, cowlY: 0.88, beltY: 0.91, deckY: 0.95,
          roofFrontZ: -0.15, roofRearZ: 0.90, roofY: 1.39, rearBaseZ: 1.38, rearBaseY: 0.93,
          bPillarZ: 0.02, cabinW: 1.56, bevel: 0.032, cabinBevel: 0.04,
          winTopY: 1.275, grilleY: 0.66, grilleW: 0.62, grilleH: 0.15, lightY: 0.68, lightW: 0.34, lightH: 0.15,
          tailY: 0.80, tailW: 0.42, tailH: 0.15, trim: "dark", handle: "chrome", grille: "slats",
          antenna: "pole", rearInset: 0.16
        },
        {
          key: "cobalt", badge: "COBALT", plate: "01 B 420 CB", color: 0x253f6b, rim: "alloy",
          L: 4.48, W: 1.73, H: 1.51, frontOver: 0.85, wb: 2.62, wheelR: 0.31, tireW: 0.195, gc: 0.17,
          hoodFrontY: 0.84, cowlZ: -0.86, cowlY: 0.93, beltY: 0.96, deckY: 1.00,
          roofFrontZ: -0.20, roofRearZ: 0.90, roofY: 1.48, rearBaseZ: 1.33, rearBaseY: 1.00,
          bPillarZ: 0.08, cabinW: 1.60, bevel: 0.032, cabinBevel: 0.04,
          winTopY: 1.36, grilleY: 0.78, grilleW: 0.72, grilleH: 0.13, lightY: 0.79, lightW: 0.37, lightH: 0.14,
          tailY: 0.87, tailW: 0.40, tailH: 0.17, trim: "dark", handle: "chrome", grille: "bar",
          antenna: "pole", rearInset: 0.16
        },
        {
          key: "onix", badge: "ONIX", plate: "01 C 310 ON", color: 0xe2e4e7, rim: "sport",
          L: 4.47, W: 1.73, H: 1.50, frontOver: 0.87, wb: 2.60, wheelR: 0.32, tireW: 0.205, gc: 0.15,
          hoodFrontY: 0.78, cowlZ: -0.92, cowlY: 0.92, beltY: 0.95, deckY: 0.99,
          roofFrontZ: -0.25, roofRearZ: 0.82, roofY: 1.47, rearBaseZ: 1.40, rearBaseY: 0.99,
          bPillarZ: 0.04, cabinW: 1.58, bevel: 0.03, cabinBevel: 0.045,
          winTopY: 1.35, grilleY: 0.70, grilleW: 0.82, grilleH: 0.20, lightY: 0.72, lightW: 0.38, lightH: 0.10,
          tailY: 0.90, tailW: 0.42, tailH: 0.10, trim: "black", handle: "body", grille: "sport",
          drl: true, antenna: "shark", rearInset: 0.15
        },
        {
          key: "tracker", badge: "TRACKER", plate: "01 T 555 TR", color: 0xb32626, rim: "sport",
          L: 4.27, W: 1.78, H: 1.61, frontOver: 0.82, wb: 2.57, wheelR: 0.36, tireW: 0.23, gc: 0.21,
          hoodFrontY: 0.90, cowlZ: -0.78, cowlY: 1.00, beltY: 1.03, deckY: 1.10,
          roofFrontZ: -0.12, roofRearZ: 1.20, roofY: 1.58, rearBaseZ: 1.82, rearBaseY: 1.08,
          bPillarZ: 0.20, cabinW: 1.62, bevel: 0.034, cabinBevel: 0.05,
          winTopY: 1.45, grilleY: 0.86, grilleW: 0.78, grilleH: 0.19, lightY: 0.85, lightW: 0.36, lightH: 0.14,
          tailY: 0.96, tailW: 0.32, tailH: 0.22, trim: "dark", handle: "body", grille: "suv",
          roofRails: true, skid: true, cladding: true, drl: true, antenna: "shark", rearInset: 0.14
        },
        {
          key: "damas", badge: "DAMAS", plate: "01 D 182 DM", color: 0xe6e8e9, rim: "steel",
          L: 3.50, W: 1.40, H: 1.92, frontOver: 0.58, wb: 1.84, wheelR: 0.24, tireW: 0.155, gc: 0.19,
          hoodFrontY: 0.96, cowlZ: -1.36, cowlY: 1.01, beltY: 1.02, deckY: 1.08,
          roofFrontZ: -1.02, roofRearZ: 1.42, roofY: 1.88, rearBaseZ: 1.68, rearBaseY: 1.07,
          bPillarZ: -0.26, midPillarZ: 0.46, cabinW: 1.34, bevel: 0.03, cabinBevel: 0.035,
          winTopY: 1.75, grilleY: 0.72, grilleW: 0.52, grilleH: 0.16, lightY: 0.72, lightW: 0.26, lightH: 0.15,
          tailY: 0.92, tailW: 0.17, tailH: 0.34, trim: "black", handle: "black", grille: "van",
          bumperBlack: true, boxy: true, antenna: "pole", rearInset: 0.15, badgeY: 1.0
        },
        {
          key: "byd", badge: "BYD", plate: "01 E 905 BY", color: 0x1d2b3b, rim: "sport",
          L: 4.78, W: 1.84, H: 1.49, frontOver: 0.90, wb: 2.77, wheelR: 0.34, tireW: 0.23, gc: 0.14,
          hoodFrontY: 0.80, cowlZ: -0.97, cowlY: 0.93, beltY: 0.95, deckY: 1.00,
          roofFrontZ: -0.22, roofRearZ: 0.74, roofY: 1.46, rearBaseZ: 1.56, rearBaseY: 0.99,
          bPillarZ: 0.02, cabinW: 1.66, bevel: 0.032, cabinBevel: 0.05,
          winTopY: 1.33, grilleY: 0.68, grilleW: 0.86, grilleH: 0.10, lightY: 0.72, lightW: 0.44, lightH: 0.08,
          tailY: 0.92, tailW: 0.52, tailH: 0.10, trim: "black", handle: "body", grille: "ev",
          fullBar: true, drl: true, antenna: "shark", rearInset: 0.15, badgeY: 0.79, flush: true
        }
      ];

      function buildLocalCar(s) {
        var g = new THREE.Group();
        var paint = carPaint(s.color);
        var zN = -s.L / 2, zT = s.L / 2;
        var frontAxleZ = zN + s.frontOver;
        var rearAxleZ = frontAxleZ + s.wb;
        var archR = s.wheelR + 0.07;
        var cabinW = s.cabinW || (s.W - 0.12);
        var archDx = Math.sqrt(Math.max(0.002, archR * archR - (s.wheelR - s.gc) * (s.wheelR - s.gc)));
        var archA = Math.atan2(s.gc - s.wheelR, archDx);
        var archEnd = Math.PI - archA;

        function addBox(mat, w, h, d, x, y, z, rx, ry, rz) {
          var m = new THREE.Mesh(getBoxGeo(w, h, d), mat);
          m.position.set(x, y, z);
          if (rx) m.rotation.x = rx;
          if (ry) m.rotation.y = ry;
          if (rz) m.rotation.z = rz;
          g.add(m);
          return m;
        }

        // 1) Pastki kuzov profili: haqiqiy g'ildirak arkalari bilan
        var bodyShape = new THREE.Shape();
        bodyShape.moveTo(zN + 0.02, s.gc + 0.01);
        bodyShape.quadraticCurveTo(zN - 0.018, s.gc + 0.14, zN - 0.006, s.gc + 0.34);
        bodyShape.quadraticCurveTo(zN - 0.004, s.hoodFrontY, zN + 0.16, s.hoodFrontY + 0.015);
        bodyShape.quadraticCurveTo(s.cowlZ - 0.44, s.hoodFrontY + 0.05, s.cowlZ, s.cowlY);
        bodyShape.lineTo(s.rearBaseZ, s.beltY);
        bodyShape.quadraticCurveTo(zT - 0.22, s.deckY, zT - 0.03, s.deckY - 0.015);
        bodyShape.quadraticCurveTo(zT + 0.014, s.deckY - 0.16, zT + 0.006, s.gc + 0.46);
        bodyShape.quadraticCurveTo(zT, s.gc + 0.18, zT - 0.05, s.gc + 0.01);
        bodyShape.lineTo(rearAxleZ + archDx, s.gc);
        bodyShape.absarc(rearAxleZ, s.wheelR, archR, archA, archEnd, false);
        bodyShape.lineTo(frontAxleZ + archDx, s.gc);
        bodyShape.absarc(frontAxleZ, s.wheelR, archR, archA, archEnd, false);
        bodyShape.lineTo(zN + 0.02, s.gc + 0.01);
        var bodyMesh = new THREE.Mesh(extrudeProfileGeo(bodyShape, s.W, s.bevel), paint);
        g.add(bodyMesh);

        // 2) Kabina (tom) profili
        var cabinShape = new THREE.Shape();
        cabinShape.moveTo(s.cowlZ, s.beltY - 0.04);
        cabinShape.lineTo(s.roofFrontZ, s.roofY - 0.02);
        cabinShape.quadraticCurveTo((s.roofFrontZ + s.roofRearZ) / 2, s.roofY + 0.015, s.roofRearZ, s.roofY - 0.015);
        cabinShape.lineTo(s.rearBaseZ, s.rearBaseY);
        cabinShape.lineTo(s.rearBaseZ, s.beltY - 0.05);
        cabinShape.lineTo(s.cowlZ, s.beltY - 0.05);
        cabinShape.closePath();
        var cabinMesh = new THREE.Mesh(extrudeProfileGeo(cabinShape, cabinW, s.cabinBevel), paint);
        g.add(cabinMesh);

        // 3) Old va orqa oynalar (qiyalikka aniq yotqizilgan)
        function addSlopeGlass(zBot, yBot, zTop, yTop, halfWBot, halfWTop, outSign) {
          var dz = zTop - zBot, dy = yTop - yBot, len = Math.hypot(dz, dy) || 1;
          var nz = outSign < 0 ? -dy / len : dy / len;
          var ny = outSign < 0 ? dz / len : -dz / len;
          var o = 0.018;
          var zb = zBot + nz * o, yb = yBot + ny * o;
          var zt = zTop + nz * o, yt = yTop + ny * o;
          quadMesh(g, carGlassMat, [
            [-halfWBot, yb, zb], [halfWBot, yb, zb], [halfWTop, yt, zt], [-halfWTop, yt, zt]
          ]);
        }
        addSlopeGlass(
          mixVal(s.cowlZ, s.roofFrontZ, 0.06), mixVal(s.beltY, s.roofY, 0.06),
          mixVal(s.cowlZ, s.roofFrontZ, 0.95), mixVal(s.beltY, s.roofY, 0.95),
          cabinW * 0.40, cabinW * 0.345, -1
        );
        addSlopeGlass(
          mixVal(s.roofRearZ, s.rearBaseZ, 0.94), mixVal(s.roofY, s.rearBaseY, 0.94),
          mixVal(s.roofRearZ, s.rearBaseZ, 0.06), mixVal(s.roofY, s.rearBaseY, 0.06),
          cabinW * 0.38, cabinW * 0.345, 1
        );
        // Old oyna pastidagi kichik "dvigatel qopqog'i" chizig'i (cornice) va qamchi (wipers)
        if (!s.boxy) {
          addBox(darkTrimMat, 0.045, 0.022, 0.66, -cabinW * 0.22, s.beltY + 0.042, s.cowlZ + 0.065, 0.14, 0.05, 0);
          addBox(darkTrimMat, 0.045, 0.022, 0.66, cabinW * 0.22, s.beltY + 0.042, s.cowlZ + 0.065, 0.14, 0.05, 0);
        }
        // Kuzov yon chizig'i (bel chizig'i) va kapot bo'g'ini
        var trimMatSide = s.trim === "chrome" ? chromeMat : (s.trim === "cladding" ? claddingMat : darkTrimMat);
        var beltLen = s.rearBaseZ - s.cowlZ - 0.26;
        var beltZ = (s.cowlZ + s.rearBaseZ) / 2;
        [-1, 1].forEach(function (side) {
          addBox(trimMatSide, 0.018, 0.032, beltLen, side * (s.W / 2 + 0.006), s.beltY - 0.005, beltZ);
        });

        // 4) Yon oynalar (A/B/C ustunlari orasida)
        var bottomY = s.beltY + 0.062;
        var topY = s.winTopY || (s.roofY - 0.12);
        var zFb = lineAt(s.cowlZ, s.beltY, s.roofFrontZ, s.roofY, bottomY) + 0.14;
        var zFm = lineAt(s.cowlZ, s.beltY, s.roofFrontZ, s.roofY, (bottomY + topY) / 2) + 0.18;
        var zFt = lineAt(s.cowlZ, s.beltY, s.roofFrontZ, s.roofY, topY) + 0.11;
        var bP = s.bPillarZ;
        var frontWin = new THREE.Shape();
        frontWin.moveTo(zFb, bottomY);
        frontWin.quadraticCurveTo(zFm, (bottomY + topY) / 2, zFt, topY);
        frontWin.lineTo(bP + 0.02, topY);
        frontWin.lineTo(bP - 0.03, bottomY);
        frontWin.closePath();
        var midWin = null;
        if (s.midPillarZ != null) {
          midWin = new THREE.Shape();
          midWin.moveTo(bP + 0.055, bottomY);
          midWin.lineTo(bP + 0.075, topY);
          midWin.lineTo(s.midPillarZ - 0.055, topY);
          midWin.lineTo(s.midPillarZ - 0.035, bottomY);
          midWin.closePath();
        }
        var zRStart = s.midPillarZ != null ? s.midPillarZ : bP;
        var zRbRaw = lineAt(s.roofRearZ, s.roofY, s.rearBaseZ, s.rearBaseY, bottomY) - (s.rearInset || 0.15);
        var zRmRaw = lineAt(s.roofRearZ, s.roofY, s.rearBaseZ, s.rearBaseY, (bottomY + topY) / 2) - (s.rearInset || 0.15) * 0.82;
        var zRtRaw = lineAt(s.roofRearZ, s.roofY, s.rearBaseZ, s.rearBaseY, topY) - (s.rearInset || 0.15) * 0.62;
        var zRb = Math.max(zRbRaw, zRStart + 0.22);
        var zRm = Math.max(zRmRaw, zRStart + 0.20);
        var zRt = Math.max(zRtRaw, zRStart + 0.16);
        var rearWin = new THREE.Shape();
        rearWin.moveTo(zRStart + 0.055, bottomY);
        rearWin.lineTo(zRStart + 0.08, topY);
        rearWin.lineTo(zRt, topY);
        rearWin.quadraticCurveTo(zRm, (bottomY + topY) / 2, zRb, bottomY);
        rearWin.closePath();
        [-1, 1].forEach(function (side) {
          var xFace = side * (cabinW / 2 + 0.004);
          var gF = new THREE.Mesh(sideWindowGeo(frontWin, side, xFace, 0.012), carGlassMat);
          g.add(gF);
          if (midWin) g.add(new THREE.Mesh(sideWindowGeo(midWin, side, xFace, 0.012), carGlassMat));
          g.add(new THREE.Mesh(sideWindowGeo(rearWin, side, xFace, 0.012), carGlassMat));
        });

        // 5) Eshik bo'g'inlari, dastalar, oynalar
        var frontSeamZ = frontAxleZ + archR + 0.12;
        var rearSeamZ = rearAxleZ - archR - 0.10;
        var seamTop = s.beltY - 0.015, seamBot = s.gc + 0.25;
        var seamH = seamTop - seamBot, seamY = (seamTop + seamBot) / 2;
        var seamList = [frontSeamZ, bP, rearSeamZ];
        var handleMat = s.handle === "chrome" ? chromeMat : (s.handle === "body" ? paint : darkTrimMat);
        var handleLen = s.flush ? 0.17 : 0.19;
        var handleH = s.flush ? 0.028 : 0.038;
        var zExtraHandle = s.midPillarZ != null ? s.midPillarZ - 0.16 : bP + 0.21;
        [-1, 1].forEach(function (side) {
          var sx = side * (s.W / 2 + 0.004);
          for (var si = 0; si < seamList.length; si++) {
            addBox(seamMat, 0.008, seamH, 0.016, sx, seamY, seamList[si]);
          }
          addBox(handleMat, 0.036, handleH, handleLen, side * (s.W / 2 + 0.014), s.beltY - 0.13, bP - 0.17);
          addBox(handleMat, 0.036, handleH, handleLen, side * (s.W / 2 + 0.014), s.beltY - 0.13, zExtraHandle);

          // Yon ko'zgu
          var mz = s.cowlZ + 0.23;
          addBox(paint, 0.10, 0.035, 0.05, side * (cabinW / 2 + 0.025), s.beltY + 0.10, mz);
          addBox(paint, 0.15, 0.092, 0.105, side * (s.W / 2 + 0.075), s.beltY + 0.13, mz + 0.01);
          addBox(carGlassMat, 0.12, 0.066, 0.012, side * (s.W / 2 + 0.078), s.beltY + 0.132, mz + 0.064);
        });

        // 6) G'ildiraklar va g'ildirak arkalari
        function addWheel(side, axleZ) {
          var x = side * (s.W / 2 - s.tireW / 2 - 0.022);
          var tire = new THREE.Mesh(tireGeometry(s.wheelR, s.tireW), tireMat);
          tire.position.set(x, s.wheelR, axleZ);
          g.add(tire);
          var rimR = s.wheelR * 0.63;
          var rim = new THREE.Mesh(getCylGeo(rimR, rimR, s.tireW * 0.78, 22), rimMaterial(s.rim || "alloy"));
          rim.position.set(x, s.wheelR, axleZ);
          rim.rotation.z = Math.PI / 2;
          g.add(rim);
        }
        [-1, 1].forEach(function (side) {
          addWheel(side, frontAxleZ);
          addWheel(side, rearAxleZ);
        });
        addBox(wheelWellMat, s.W - 0.36, archR * 1.8, archR * 2.0, 0, s.wheelR + 0.06, frontAxleZ);
        addBox(wheelWellMat, s.W - 0.36, archR * 1.8, archR * 2.0, 0, s.wheelR + 0.06, rearAxleZ);

        // 7) Old qism: panjara, faralar, bamper, raqam
        var zF = zN - 0.045;
        var lowerBumperMat = s.bumperBlack ? claddingMat : darkTrimMat;
        addBox(lowerBumperMat, s.W * 0.62, 0.12, 0.06, 0, s.gc + 0.17, zF + 0.012);
        if (s.grille === "slats") {
          addBox(darkTrimMat, s.grilleW, s.grilleH, 0.05, 0, s.grilleY, zN - 0.045);
          for (var gi = 0; gi < 3; gi++) addBox(chromeMat, s.grilleW * 0.94, 0.022, 0.06, 0, s.grilleY - s.grilleH * 0.3 + gi * s.grilleH * 0.3, zN - 0.052);
          addBox(chromeMat, 0.085, 0.06, 0.065, 0, s.grilleY, zN - 0.06);
        } else if (s.grille === "bar") {
          addBox(darkTrimMat, s.grilleW, s.grilleH, 0.05, 0, s.grilleY, zN - 0.045);
          addBox(chromeMat, s.grilleW * 0.96, 0.028, 0.065, 0, s.grilleY, zN - 0.054);
          addBox(chromeMat, 0.10, 0.055, 0.07, 0, s.grilleY, zN - 0.062);
        } else if (s.grille === "sport") {
          addBox(darkTrimMat, s.grilleW, s.grilleH, 0.05, 0, s.grilleY - 0.02, zN - 0.04);
          addBox(darkTrimMat, s.grilleW * 0.72, 0.08, 0.06, 0, s.grilleY - s.grilleH / 2 - 0.03, zN - 0.045);
          addBox(chromeMat, s.grilleW * 0.92, 0.03, 0.065, 0, s.grilleY + s.grilleH / 2 - 0.01, zN - 0.054);
          addBox(silverMat, 0.11, 0.05, 0.07, 0, s.grilleY - 0.01, zN - 0.06);
        } else if (s.grille === "suv") {
          addBox(darkTrimMat, s.grilleW, s.grilleH, 0.05, 0, s.grilleY, zN - 0.045);
          addBox(chromeMat, s.grilleW * 0.95, 0.035, 0.065, 0, s.grilleY + 0.03, zN - 0.054);
          addBox(chromeMat, 0.11, 0.05, 0.07, 0, s.grilleY, zN - 0.062);
          addBox(silverMat, s.W * 0.52, 0.055, 0.07, 0, s.gc + 0.055, zN - 0.03);
        } else if (s.grille === "ev") {
          addBox(darkTrimMat, s.grilleW * 0.62, 0.10, 0.05, 0, s.gc + 0.16, zN - 0.045);
          addBox(drlLens, s.W * 0.72, 0.025, 0.04, 0, s.lightY + 0.055, zN - 0.052);
          addBox(silverMat, 0.10, 0.045, 0.06, 0, s.lightY - 0.005, zN - 0.057);
        } else if (s.grille === "van") {
          addBox(darkTrimMat, s.grilleW, s.grilleH, 0.05, 0, s.grilleY, zN - 0.04);
          for (var gj = 0; gj < 4; gj++) addBox(chromeMat, s.grilleW * 0.9, 0.014, 0.055, 0, s.grilleY - 0.045 + gj * 0.03, zN - 0.045);
          addBox(claddingMat, s.W + 0.04, 0.15, 0.13, 0, s.gc + 0.13, zN - 0.025);
        }
        [-1, 1].forEach(function (side) {
          var hx = side * (s.W / 2 - 0.275);
          if (s.boxy) {
            addBox(darkTrimMat, s.lightW + 0.035, s.lightH + 0.03, 0.042, hx, s.lightY, zF + 0.012, 0, -side * 0.04, 0);
            addBox(headLens, s.lightW * 0.88, s.lightH * 0.8, 0.05, hx, s.lightY, zF, 0, -side * 0.04, 0);
            addBox(silverMat, s.lightW * 0.26, s.lightH * 0.46, 0.052, hx - side * 0.02, s.lightY + 0.005, zF - 0.005, 0, -side * 0.04, 0);
            addBox(amberLens, 0.07, s.lightH * 0.62, 0.052, side * (s.W / 2 - 0.062), s.lightY, zF - 0.004, 0, -side * 0.05, 0);
          } else {
            addBox(darkTrimMat, s.lightW + 0.03, s.lightH + 0.022, 0.042, hx, s.lightY, zF + 0.012, 0, -side * 0.14, 0);
            addBox(headLens, s.lightW * 0.88, s.lightH * 0.76, 0.05, hx, s.lightY, zF - 0.001, 0, -side * 0.14, 0);
            addBox(silverMat, s.lightW * 0.24, s.lightH * 0.44, 0.052, hx + side * 0.015, s.lightY, zF - 0.006, 0, -side * 0.14, 0);
            if (s.drl) addBox(drlLens, s.lightW * 0.82, 0.02, 0.036, hx + side * 0.012, s.lightY + s.lightH * 0.4, zF - 0.01, 0, -side * 0.14, 0);
            else addBox(amberLens, 0.07, s.lightH * 0.6, 0.05, side * (s.W / 2 - 0.067), s.lightY, zF - 0.005, 0, -side * 0.16, 0);
          }
          if (!s.bumperBlack) {
            addBox(darkTrimMat, 0.10, 0.065, 0.04, side * (s.W / 2 - 0.38), s.gc + 0.235, zF - 0.005);
            addBox(headLens, 0.06, 0.04, 0.045, side * (s.W / 2 - 0.38), s.gc + 0.235, zF - 0.01);
          }
        });
        var frontPlateY = s.plateY || (s.gc + 0.43);
        addBox(darkTrimMat, 0.56, 0.145, 0.018, 0, frontPlateY, zN - 0.062);
        var frontPlate = new THREE.Mesh(new THREE.PlaneGeometry(0.52, 0.115), plateMaterial(s.plate));
        frontPlate.position.set(0, frontPlateY, zN - 0.073);
        frontPlate.rotation.y = Math.PI;
        g.add(frontPlate);

        // 8) Orqa qism: stoplar, bamper, raqam, model yozuvi, egzoz
        var zR = zT + 0.05;
        if (s.fullBar) {
          addBox(darkTrimMat, s.W * 0.78, 0.095, 0.038, 0, s.tailY, zR - 0.008);
          addBox(tailLens, s.W * 0.74, 0.062, 0.05, 0, s.tailY, zR);
          addBox(tailLens, 0.16, 0.145, 0.055, -(s.W / 2 - 0.155), s.tailY - 0.04, zR - 0.005);
          addBox(tailLens, 0.16, 0.145, 0.055, (s.W / 2 - 0.155), s.tailY - 0.04, zR - 0.005);
        } else {
          [-1, 1].forEach(function (side) {
            var tx = side * (s.W / 2 - s.tailW / 2 - 0.05);
            addBox(darkTrimMat, s.tailW + 0.026, s.tailH + 0.022, 0.036, tx, s.tailY, zR - 0.006, 0, side * 0.07);
            addBox(tailLens, s.tailW * 0.93, s.tailH * 0.86, 0.05, tx, s.tailY, zR, 0, side * 0.07);
            if (!s.boxy && s.tailH > 0.11) {
              addBox(amberLens, 0.072, s.tailH * 0.3, 0.052, tx + side * (s.tailW / 2 - 0.055), s.tailY - s.tailH * 0.2, zR + 0.004, 0, side * 0.07);
            }
            if (s.boxy) addBox(amberLens, 0.072, 0.075, 0.052, tx, s.tailY - s.tailH * 0.22, zR + 0.004);
          });
        }
        if (s.bumperBlack) {
          addBox(claddingMat, s.W + 0.04, 0.15, 0.13, 0, s.gc + 0.13, zT + 0.025);
        } else {
          addBox(lowerBumperMat, s.W * 0.66, 0.085, 0.05, 0, s.gc + 0.14, zR - 0.01);
          if (s.skid) addBox(silverMat, s.W * 0.46, 0.055, 0.07, 0, s.gc + 0.055, zT + 0.03);
          // Orqa bamperda nozik kumush chiziq
          addBox(silverMat, s.W * 0.62, 0.02, 0.025, 0, s.gc + 0.195, zR - 0.004);
        }
        var rearPlateY = s.bumperBlack ? (s.gc + 0.34) : (s.plateY || (s.gc + 0.44));
        addBox(darkTrimMat, 0.56, 0.145, 0.02, 0, rearPlateY, zT + 0.06);
        var rearPlate = new THREE.Mesh(new THREE.PlaneGeometry(0.52, 0.115), plateMaterial(s.plate));
        rearPlate.position.set(0, rearPlateY, zT + 0.079);
        g.add(rearPlate);
        var badge = new THREE.Mesh(new THREE.PlaneGeometry(0.44, 0.095), badgeMaterial(s.badge));
        badge.position.set(0, s.badgeY || s.tailY, zT + 0.085);
        g.add(badge);
        if (!s.boxy && s.grille !== "ev") {
          var exhaust = new THREE.Mesh(getCylGeo(0.034, 0.040, 0.17, 10), chromeMat);
          exhaust.position.set(s.W / 2 - 0.34, s.gc + 0.075, zT + 0.09);
          exhaust.rotation.x = Math.PI / 2;
          g.add(exhaust);
        }

        // 9) Modelga xos qismlar: SUV plastik qoplama, tom relslari, antenna
        if (s.cladding) {
          var rockerLen = rearAxleZ - frontAxleZ - archR * 2 - 0.08;
          [-1, 1].forEach(function (side) {
            addBox(claddingMat, 0.055, 0.17, rockerLen, side * (s.W / 2 + 0.018), s.gc + 0.075, (frontAxleZ + rearAxleZ) / 2);
          });
          addBox(claddingMat, s.W * 0.78, 0.13, 0.055, 0, s.gc + 0.17, zN - 0.035);
          addBox(claddingMat, s.W * 0.78, 0.11, 0.055, 0, s.gc + 0.16, zT + 0.04);
        }
        if (s.roofRails) {
          var railLen = s.roofRearZ - s.roofFrontZ - 0.18;
          var railZ = (s.roofFrontZ + s.roofRearZ) / 2;
          [-1, 1].forEach(function (side) {
            addBox(darkTrimMat, 0.05, 0.045, railLen, side * (cabinW / 2 - 0.14), s.roofY + 0.055, railZ);
            addBox(darkTrimMat, 0.055, 0.04, 0.1, side * (cabinW / 2 - 0.14), s.roofY + 0.02, s.roofFrontZ + 0.28);
            addBox(darkTrimMat, 0.055, 0.04, 0.1, side * (cabinW / 2 - 0.14), s.roofY + 0.02, s.roofRearZ - 0.22);
          });
        }
        if (s.antenna === "shark") {
          addBox(paint, 0.055, 0.075, 0.19, 0, s.roofY + 0.03, s.roofRearZ - 0.16);
        } else if (s.antenna === "pole") {
          var ant = new THREE.Mesh(getCylGeo(0.006, 0.004, 0.46, 6), darkTrimMat);
          ant.position.set(-s.cabinW * 0.32, s.roofY + 0.19, s.roofRearZ - 0.25);
          ant.rotation.x = -0.42;
          g.add(ant);
          addBox(darkTrimMat, 0.035, 0.035, 0.06, -s.cabinW * 0.32, s.roofY + 0.02, s.roofRearZ - 0.16);
        }

        // 10) Yumshoq kontakt soya
        blobShadow(g, s.W + 0.75, s.L + 0.5, 0, 0.015, 0.02, 0.74);
        return g;
      }

      var carLayout = [
        { spec: localCars[0], x: bayLeftCenters[0] },
        { spec: localCars[4], x: bayLeftCenters[1] },
        { spec: localCars[1], x: bayLeftCenters[3] },
        { spec: localCars[3], x: bayRightCenters[0] },
        { spec: localCars[2], x: bayRightCenters[1] },
        { spec: localCars[5], x: bayRightCenters[2] }
      ];
      carLayout.forEach(function (entry) {
        var cs = entry.spec;
        var carGroup = buildLocalCar(cs);
        carGroup.position.set(entry.x, 0, bayZ);
        carGroup.rotation.y = 0;
        scene.add(carGroup);
        entry.group = carGroup;
        OUT_BLOCKERS.push([entry.x - cs.W / 2 - 0.12, entry.x + cs.W / 2 + 0.12, bayZ - cs.L / 2 - 0.12, bayZ + cs.L / 2 + 0.12]);
      });

      // TAYYOR 3D AVTOMOBILLAR — CC BY 4.0 litsenziyali modellar (static/landing/cars/, manba va
      // mualliflar cars/CREDITS.txt da). Faqat kompyuterda yuklanadi; telefonda (liteGpu) va fayl
      // kelmasa protsedura `buildLocalCar` avtomobillari qoladi. Barcha modellar Meshopt bilan
      // siqilgan — GLTFLoader + MeshoptDecoder (static/landing/gltf/) faqat kerak bo'lganda olinadi.
      var carGlbConfig = {
        nexia: { file: "nexia.glb", turn: Math.PI, paint: null },
        cobalt: { file: "cobalt.glb", turn: Math.PI, paint: { mat: "paint", color: 0x1e3a66 } },
        onix: { file: "onix.glb", turn: Math.PI, paint: null },
        tracker: { file: "tracker.glb", turn: -Math.PI / 2, paint: { mat: "carpaint", color: 0xb32626 }, plate: "01 T 555 TR" },
        damas: { file: "damas.glb", turn: -Math.PI / 2, paint: null },
        byd: { file: "byd.glb", turn: Math.PI, paint: null }
      };
      function localPlateTexture(text) {
        var cv = document.createElement("canvas");
        cv.width = 552; cv.height = 118;
        var ctx = cv.getContext("2d");
        ctx.fillStyle = "#f7f7f2";
        ctx.fillRect(0, 0, 552, 118);
        ctx.strokeStyle = "#171717";
        ctx.lineWidth = 7;
        ctx.strokeRect(4, 4, 544, 110);
        ctx.fillStyle = "#1c5aa6";
        ctx.fillRect(16, 64, 42, 30);
        ctx.fillStyle = "#ffffff";
        ctx.font = "700 20px Arial, sans-serif";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText("UZ", 37, 80);
        ctx.fillStyle = "#171717";
        ctx.font = "700 68px Arial, sans-serif";
        ctx.fillText(text, 290, 62);
        var tx = new THREE.CanvasTexture(cv);
        tx.colorSpace = THREE.SRGBColorSpace;
        tx.anisotropy = maxAniso;
        return tx;
      }
      function fitCarGlb(root, cfg, spec) {
        var holder = new THREE.Group();
        holder.add(root);
        root.rotation.y = cfg.turn || 0;
        holder.updateMatrixWorld(true);
        var box = new THREE.Box3().setFromObject(holder);
        var sz = box.getSize(new THREE.Vector3());
        var scale = spec.L / Math.max(0.001, sz.z);
        holder.scale.setScalar(scale);
        holder.updateMatrixWorld(true);
        box = new THREE.Box3().setFromObject(holder);
        var c = box.getCenter(new THREE.Vector3());
        holder.position.set(-c.x, -box.min.y, -c.z);
        var paintSpec = cfg.paint;
        holder.traverse(function (o) {
          if (!o.isMesh) return;
          o.castShadow = false;
          o.receiveShadow = false;
          var mats = Array.isArray(o.material) ? o.material : [o.material];
          for (var mi = 0; mi < mats.length; mi++) {
            var m = mats[mi];
            if (!m) continue;
            if (m.map) {
              m.map.anisotropy = maxAniso;
              m.map.needsUpdate = true;
            }
            if (paintSpec && m.name === paintSpec.mat) {
              m.color.setHex(paintSpec.color);
              if (m.metalness != null) m.metalness = 0.35;
              if (m.roughness != null) m.roughness = 0.24;
              if (m.clearcoat != null) { m.clearcoat = 1; m.clearcoatRoughness = 0.06; }
              m.envMapIntensity = 1.25;
            }
            if (cfg.plate && m.name === "LicensePlate") {
              if (m.map) m.map.dispose();
              m.map = localPlateTexture(cfg.plate);
              if (m.metalness != null) m.metalness = 0.05;
              if (m.roughness != null) m.roughness = 0.55;
            }
            m.needsUpdate = true;
          }
        });
        return holder;
      }
      // Mashina modellari faqat eshikka yaqinlashganda / ko'chaga qaralganda yuklanadi — do'kon
      // ichida yurganda 4,4 MB GLB yuklab, birinchi grafika yuklanishini sekinlashtirmaydi.
      // Har bir mashina tayyor bo'lishi bilan o'z protsedura zaxirasini almashtiradi.
      var carLoadStarted = false;
      loadExteriorCars = function () {
        if (carLoadStarted || liteGpu) return;
        carLoadStarted = true;
        var buffers = {};
        var pxc = (typeof player !== "undefined" && player ? player.x : 0);
        var order = carLayout.slice().sort(function (a, b) {
          return Math.abs(a.x - pxc) - Math.abs(b.x - pxc);
        });
        order.forEach(function (entry) {
          var cfg = carGlbConfig[entry.spec.key];
          if (!cfg) return;
          buffers[entry.spec.key] = dmFetchBuf("/static/landing/cars/" + cfg.file).catch(function () { return null; });
        });
        dmLoadGltf().then(function (mods) {
          var loader = new mods[0].GLTFLoader();
          loader.setMeshoptDecoder(mods[1].MeshoptDecoder);
          var next = 0;
          function loadNextCar() {
            if (next >= order.length) return;
            var entry = order[next++];
            var cfg = carGlbConfig[entry.spec.key];
            if (!cfg || !buffers[entry.spec.key]) { loadNextCar(); return; }
            buffers[entry.spec.key].then(function (buf) {
              if (!buf) { loadNextCar(); return; }
              loader.parse(buf, "", function (gltf) {
                while (entry.group.children.length) entry.group.remove(entry.group.children[0]);
                entry.group.add(fitCarGlb(gltf.scene, cfg, entry.spec));
                blobShadow(entry.group, entry.spec.W + 0.75, entry.spec.L + 0.5, 0, 0.015, 0.02, 0.74);
                loadNextCar();
              }, function () { loadNextCar(); });
            }, function () { loadNextCar(); });
          }
          loadNextCar();
        }).catch(function () {});
      };

      // --- Narigi betdagi shaharcha binolari ---
      var cityFacades = [];
      var cityDefs = [
        { x: -40.0, w: 15.0, h: 11.5, d: 5.4, base: [204, 189, 168], seed: 71, bays: 5, floors: 3 },
        { x: -28.2, w: 8.4, h: 8.2, d: 5.0, base: [186, 196, 204], seed: 72, bays: 3, floors: 2 },
        { x: -17.2, w: 12.4, h: 13.2, d: 5.6, base: [214, 202, 186], seed: 73, bays: 4, floors: 4 },
        { x: -4.6, w: 12.2, h: 9.2, d: 5.0, base: [196, 184, 176], seed: 74, bays: 4, floors: 3 },
        { x: 8.2, w: 12.2, h: 12.4, d: 5.4, base: [188, 194, 190], seed: 75, bays: 4, floors: 3 },
        { x: 20.4, w: 11.0, h: 8.6, d: 5.0, base: [206, 194, 174], seed: 76, bays: 4, floors: 2 },
        { x: 35.0, w: 17.0, h: 13.8, d: 5.6, base: [192, 188, 200], seed: 77, bays: 5, floors: 4 }
      ];
      function paintFacade(def, dark) {
        var cv = def.canvas, ctx = cv.getContext("2d"), W = cv.width, H = cv.height;
        var rnd = seeded(def.seed);
        var base = def.base;
        var wallDay = "rgb(" + base[0] + "," + base[1] + "," + base[2] + ")";
        var wallNight = "rgb(" + Math.round(base[0] * 0.34) + "," + Math.round(base[1] * 0.37) + "," + Math.round(base[2] * 0.44) + ")";
        ctx.fillStyle = dark ? wallNight : wallDay;
        ctx.fillRect(0, 0, W, H);
        // Gorizontal qavat belgilari
        var groundH = H * Math.max(0.22, Math.min(0.38, 2.8 / def.h));
        var upperH = (H - groundH) / def.floors;
        ctx.fillStyle = dark ? "rgba(8,12,18,0.55)" : "rgba(70,60,48,0.18)";
        ctx.fillRect(0, H - groundH - 4, W, 5);
        // Yuqori qavatlar derazalari
        for (var f = 0; f < def.floors; f++) {
          var wy = f * upperH + upperH * 0.2;
          var wh = upperH * 0.58;
          var ww = W / def.bays;
          for (var b = 0; b < def.bays; b++) {
            var wx = b * ww + ww * 0.18;
            var wwidth = ww * 0.64;
            ctx.fillStyle = dark ? "rgba(20,26,34,0.9)" : "rgba(38,52,68,0.9)";
            ctx.fillRect(wx - 3, wy - 3, wwidth + 6, wh + 6);
            var lit = dark && rnd() < 0.46;
            if (lit) {
              ctx.fillStyle = rnd() < 0.2 ? "rgba(190,225,255,0.92)" : "rgba(255,224,150,0.95)";
            } else {
              ctx.fillStyle = dark ? "rgba(12,18,28,0.95)" : "rgba(116,158,196,0.82)";
            }
            ctx.fillRect(wx, wy, wwidth, wh);
            if (!dark) {
              var gl = ctx.createLinearGradient(wx, wy, wx + wwidth, wy + wh);
              gl.addColorStop(0, "rgba(255,255,255,0.34)");
              gl.addColorStop(0.5, "rgba(255,255,255,0.04)");
              gl.addColorStop(1, "rgba(0,0,0,0.12)");
              ctx.fillStyle = gl;
              ctx.fillRect(wx, wy, wwidth, wh);
            }
            ctx.fillStyle = dark ? "rgba(200,210,225,0.1)" : "rgba(255,255,255,0.2)";
            ctx.fillRect(wx + wwidth * 0.48, wy, 2, wh);
          }
        }
        // Pastki qavat: do'konlar vitrinasi, soyabon va peshtaxtalar
        var gy = H - groundH;
        ctx.fillStyle = dark ? "#121820" : "#2c333a";
        ctx.fillRect(0, gy, W, groundH);
        var shopColors = ["#0d7490", "#b4532a", "#3f6b52", "#7a4a6b"];
        var shopW = W / def.bays;
        for (var s = 0; s < def.bays; s++) {
          var sx2 = s * shopW + 6;
          var sw = shopW - 12;
          // Do'kon vitrinasi
          ctx.fillStyle = dark ? (rnd() < 0.6 ? "#ffe3a6" : "#9bc7e8") : "#cfe4f2";
          ctx.fillRect(sx2, gy + groundH * 0.28, sw, groundH * 0.56);
          ctx.fillStyle = dark ? "rgba(0,0,0,0.35)" : "rgba(255,255,255,0.45)";
          ctx.fillRect(sx2 + sw * 0.48, gy + groundH * 0.28, 3, groundH * 0.56);
          if (!dark) {
            ctx.fillStyle = "rgba(255,255,255,0.28)";
            ctx.beginPath();
            ctx.moveTo(sx2 + 4, gy + groundH * 0.84);
            ctx.lineTo(sx2 + sw * 0.42, gy + groundH * 0.28);
            ctx.lineTo(sx2 + sw * 0.54, gy + groundH * 0.28);
            ctx.lineTo(sx2 + 16, gy + groundH * 0.84);
            ctx.fill();
          }
          // Soyabon
          ctx.fillStyle = dark ? "rgb(" + Math.round(base[0] * 0.35) + "," + Math.round(base[1] * 0.35) + "," + Math.round(base[2] * 0.35) + ")" : shopColors[s % shopColors.length];
          ctx.fillRect(sx2 - 4, gy + groundH * 0.16, sw + 8, groundH * 0.1);
          // Eshik
          ctx.fillStyle = dark ? "#080d14" : "#18212a";
          ctx.fillRect(sx2 + sw * 0.38, gy + groundH * 0.3, sw * 0.24, groundH * 0.7);
        }
        def.tex.needsUpdate = true;
      }
      var awningColors = [0x0d7490, 0xb4532a, 0x3f6b52, 0x7a4a6b, 0x9a6a2e];
      var roofUnitMat = new THREE.MeshStandardMaterial({ color: 0x7d858c, roughness: 0.7, metalness: 0.25 });
      cityDefs.forEach(function (def, di) {
        var boxMat = new THREE.MeshStandardMaterial({ color: new THREE.Color(def.base[0] / 255, def.base[1] / 255, def.base[2] / 255).multiplyScalar(0.72), roughness: 0.86 });
        var bz = BUILDING_Z + def.d / 2;
        box(scene, boxMat, def.w, def.h, def.d, def.x, def.h / 2, bz);
        // Tom qavati va chordoq
        box(scene, boxMat, def.w + 0.35, 0.28, def.d + 0.35, def.x, def.h + 0.1, bz);
        // Tomdagi konditsioner / ventilyatsiya bloklari
        box(scene, roofUnitMat, 1.7, 0.72, 1.15, def.x - def.w * 0.24, def.h + 0.66, bz + 0.5);
        box(scene, roofUnitMat, 2.1, 0.5, 1.35, def.x + def.w * 0.18, def.h + 0.55, bz - 0.2);
        box(scene, roofUnitMat, 0.75, 1.05, 0.75, def.x + def.w * 0.34, def.h + 0.82, bz + 0.8);
        // Pastki qavat do'konlari ustidagi 3D soyabonlar
        var gf = Math.max(0.22, Math.min(0.38, 2.8 / def.h));
        var awningMat = new THREE.MeshStandardMaterial({ color: awningColors[di % awningColors.length], roughness: 0.72 });
        var aw = new THREE.Mesh(getBoxGeo(def.w * 0.82, 0.1, 0.95), awningMat);
        aw.position.set(def.x, def.h * gf - 0.36, BUILDING_Z - 0.5);
        aw.rotation.x = 0.18;
        scene.add(aw);
        var cv = document.createElement("canvas");
        cv.width = 256; cv.height = 256;
        var tx = new THREE.CanvasTexture(cv);
        tx.colorSpace = THREE.SRGBColorSpace;
        tx.anisotropy = maxAniso;
        var mat = new THREE.MeshStandardMaterial({ map: tx, roughness: 0.84, metalness: 0.02, emissive: 0xffffff, emissiveMap: tx, emissiveIntensity: 0.05 });
        var facade = new THREE.Mesh(new THREE.PlaneGeometry(def.w - 0.15, def.h - 0.1), mat);
        facade.rotation.y = Math.PI;
        facade.position.set(def.x, def.h / 2 - 0.02, BUILDING_Z - 0.02);
        scene.add(facade);
        def.canvas = cv; def.tex = tx; def.mat = mat;
        cityFacades.push(def);
      });

      // Narigi yo'lakdagi avtobus bekati (yengil, soyabonli)
      (function makeBusStop() {
        var g = new THREE.Group();
        g.position.set(7.4, 0, ROAD_Z1 + 1.35);
        var frame = new THREE.MeshStandardMaterial({ color: 0x2c343c, roughness: 0.4, metalness: 0.65 });
        box(g, frame, 0.07, 2.55, 0.07, -2.1, 1.28, 0.4);
        box(g, frame, 0.07, 2.55, 0.07, 2.1, 1.28, 0.4);
        box(g, frame, 0.07, 2.55, 0.07, -2.1, 1.28, -0.35);
        box(g, frame, 0.07, 2.55, 0.07, 2.1, 1.28, -0.35);
        box(g, frame, 4.5, 0.09, 1.32, 0, 2.58, 0.05);
        box(g, glassMat, 4.35, 0.03, 1.15, 0, 2.64, 0.05);
        box(g, glassMat, 4.15, 1.85, 0.04, 0, 1.35, 0.42);
        box(g, oakMat, 3.5, 0.06, 0.36, 0, 0.52, 0.22);
        box(g, frame, 3.5, 0.055, 0.035, 0, 0.84, 0.39);
        [-1.45, 1.45].forEach(function (bx) { box(g, frame, 0.06, 0.5, 0.3, bx, 0.26, 0.22); });
        box(g, frame, 0.06, 2.15, 0.06, -2.55, 1.07, -0.08);
        box(g, new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.45 }), 0.05, 0.62, 0.86, -2.55, 1.95, -0.08);
        box(g, new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.5 }), 0.056, 0.16, 0.62, -2.55, 2.1, -0.08);
        scene.add(g);
      })();

      // Piyodalar o'tish yo'lagi yonidagi svetoforlar
      var trafficPoleMat = new THREE.MeshStandardMaterial({ color: 0x2a3138, roughness: 0.5, metalness: 0.55 });
      var trafficBoxMat = new THREE.MeshStandardMaterial({ color: 0x111417, roughness: 0.6, metalness: 0.2 });
      var trafficGreenMat = new THREE.MeshStandardMaterial({ color: 0x1f9d55, emissive: 0x25e07a, emissiveIntensity: 0.75, roughness: 0.3 });
      var trafficRedMat = new THREE.MeshStandardMaterial({ color: 0x5b1515, emissive: 0xff2222, emissiveIntensity: 0.12, roughness: 0.3 });
      function makeTrafficLight(x, z, faceYaw) {
        var g = new THREE.Group();
        g.position.set(x, 0, z);
        g.rotation.y = faceYaw || 0;
        cyl(g, trafficPoleMat, 0.065, 0.09, 3.4, 8, 0, 1.7, 0);
        box(g, trafficBoxMat, 0.34, 0.94, 0.24, 0, 3.35, 0);
        var lights = [[0.29, trafficRedMat], [0.0, amberLens], [-0.29, trafficGreenMat]];
        lights.forEach(function (li) {
          var lens = new THREE.Mesh(getCylGeo(0.095, 0.095, 0.035, 14), li[1]);
          lens.rotation.x = Math.PI / 2;
          lens.position.set(0, 3.35 + li[0], 0.135);
          g.add(lens);
        });
        box(g, trafficBoxMat, 0.41, 0.045, 0.34, 0, 3.86, 0.04);
        scene.add(g);
        OUT_BLOCKERS.push([x - 0.14, x + 0.14, z - 0.14, z + 0.14]);
      }
      makeTrafficLight(3.45, CURB_Z - 0.42, 0);
      makeTrafficLight(-0.85, ROAD_Z1 + 0.42, Math.PI);
      // Uzoqroqdagi fon binolari (tuman ortida)
      var skylineMats = [];
      [[-40, 25, 10], [-25, 33, 11], [-8, 27, 10], [9, 36, 12], [25, 29, 10], [42, 26, 10]].forEach(function (sk, si) {
        var mat = new THREE.MeshStandardMaterial({ color: 0x6f7885, roughness: 0.94 });
        skylineMats.push(mat);
        box(scene, mat, sk[2], sk[1], 7, sk[0], sk[1] / 2, BUILDING_Z + 9 + (si % 2) * 2.5);
      });

      // --- Tungi/kunduzgi mavzu: jabhalar, chiroqlar, sildlar ---
      refreshOutdoorTheme = function (dark) {
        cityFacades.forEach(function (def) { paintFacade(def, dark); def.mat.emissiveIntensity = dark ? 0.62 : 0.05; });
        bigSignMat.emissiveIntensity = dark ? 1.05 : 0.32;
        lightboxMats.forEach(function (m) { m.emissiveIntensity = dark ? 1.25 : 0.5; });
        lampHeadMat.emissiveIntensity = dark ? 2.8 : 0.0;
        canopyLampMat.emissiveIntensity = dark ? 2.2 : 0.45;
        headLens.emissiveIntensity = dark ? 0.8 : 0.05;
        tailLens.emissiveIntensity = dark ? 0.9 : 0.16;
        drlLens.emissiveIntensity = dark ? 1.6 : 0.55;
        amberLens.emissiveIntensity = dark ? 0.75 : 0.12;
        trafficGreenMat.emissiveIntensity = dark ? 1.9 : 0.75;
        skylineMats.forEach(function (m) { m.color.setHex(dark ? 0x1b2433 : 0x6f7885); });
      };
      refreshOutdoorTheme(getTheme() === "dark");
    })();

    function hexStr(n) {
      return "#" + ("000000" + (n & 0xffffff).toString(16)).slice(-6);
    }
    function shadeHex(n, factor) {
      var r = Math.min(255, Math.max(0, Math.round(((n >> 16) & 255) * factor)));
      var g = Math.min(255, Math.max(0, Math.round(((n >> 8) & 255) * factor)));
      var b = Math.min(255, Math.max(0, Math.round((n & 255) * factor)));
      return "rgb(" + r + "," + g + "," + b + ")";
    }

    // Procedural fabric micro-weave bump map & subtle skin pore bump map
    var fabricBumpCanvas = document.createElement("canvas");
    fabricBumpCanvas.width = 64;
    fabricBumpCanvas.height = 64;
    (function drawFabricBump() {
      var cx = fabricBumpCanvas.getContext("2d");
      cx.fillStyle = "#d8d8d8";
      cx.fillRect(0, 0, 64, 64);
      cx.strokeStyle = "#aeaeae";
      cx.lineWidth = 1;
      for (var p = 0; p < 64; p += 3) {
        cx.beginPath(); cx.moveTo(0, p); cx.lineTo(64, p); cx.stroke();
        cx.beginPath(); cx.moveTo(p, 0); cx.lineTo(p, 64); cx.stroke();
      }
    })();
    var fabricBumpTex = new THREE.CanvasTexture(fabricBumpCanvas);
    fabricBumpTex.wrapS = THREE.RepeatWrapping;
    fabricBumpTex.wrapT = THREE.RepeatWrapping;
    fabricBumpTex.repeat.set(5, 5);

    var skinBumpCanvas = document.createElement("canvas");
    skinBumpCanvas.width = 128;
    skinBumpCanvas.height = 128;
    (function drawSkinBump() {
      var sc = skinBumpCanvas.getContext("2d");
      sc.fillStyle = "#c8c8c8";
      sc.fillRect(0, 0, 128, 128);
      for (var i = 0; i < 1600; i++) {
        var sx = (i * 53) % 128;
        var sy = (i * 97 + ((i >> 3) * 17)) % 128;
        var v = 185 + ((i * 29) % 34);
        sc.fillStyle = "rgb(" + v + "," + v + "," + v + ")";
        sc.fillRect(sx, sy, 1, 1);
      }
    })();
    var skinBumpTex = new THREE.CanvasTexture(skinBumpCanvas);
    skinBumpTex.wrapS = THREE.RepeatWrapping;
    skinBumpTex.wrapT = THREE.RepeatWrapping;
    skinBumpTex.repeat.set(3, 3);

    var corneaMat = new THREE.MeshPhysicalMaterial({
      color: 0xffffff,
      roughness: 0.02,
      metalness: 0.0,
      clearcoat: 1.0,
      clearcoatRoughness: 0.02,
      transparent: true,
      opacity: 0.24,
      envMapIntensity: 1.8
    });
    var lensGlassMat = new THREE.MeshPhysicalMaterial({
      color: 0xe0f2fe,
      roughness: 0.04,
      metalness: 0.08,
      clearcoat: 1.0,
      transparent: true,
      opacity: 0.26,
      envMapIntensity: 1.8
    });

    // Teri: iliq «sheen» — yorug'lik teri ostidan o'tgandek; yuz, bo'yin va qo'lda bir xil
    function skinMaterial(o) {
      o.bumpMap = skinBumpTex;
      o.bumpScale = 0.0018;
      o.roughness = 0.56;
      o.metalness = 0;
      o.sheen = 0.4;
      o.sheenColor = new THREE.Color(0xff9d7c);
      o.sheenRoughness = 0.5;
      o.emissive = new THREE.Color(0x3a140b);
      o.emissiveIntensity = 0.1;
      return markSkin(new THREE.MeshPhysicalMaterial(o));
    }
    // alfa — yakuniy ishlovga belgi: teriga burchak soyasi kuchsiz tushadi (yaqindan yuzda katak-katak dog' bo'lardi).
    // Yakuniy ishlov o'chiq bo'lsa (telefon) belgi 1 — aks holda alfa to'g'ridan-to'g'ri ekranga chiqib, teri oqarib ketadi.
    function markSkin(m) {
      m.onBeforeCompile = function (sh) {
        sh.uniforms.uSkinMark = skinMark;
        sh.fragmentShader = "uniform float uSkinMark;\n" + sh.fragmentShader.replace("#include <dithering_fragment>", "#include <dithering_fragment>\n  gl_FragColor.a = uSkinMark;");
      };
      return m;
    }
    var skinMark = { value: 1 };
    var npcSkins = {};
    function npcSkin(hex) {
      return npcSkins[hex] || (npcSkins[hex] = skinMaterial({ color: hex }));
    }

    function pmat(color, rough) {
      var key = color + ":" + (rough || 0.66);
      if (!personMats[key]) {
        personMats[key] = new THREE.MeshStandardMaterial({
          color: color,
          roughness: rough || 0.66,
          metalness: 0.02
        });
      }
      return personMats[key];
    }

    // -------------------------------------------------------------------------
    // Cached Sculpted Anatomical Geometries (computed ONCE, shared by all 25!)
    // -------------------------------------------------------------------------
    // 1) High-res 40x30 Sculpted Anatomical Head (phiStart = -PI/2 -> UV u=0.5 is EXACT +Z front!)
    var sculptedHeadGeo = (function buildSculptedHeadGeo() {
      var geo = new THREE.SphereGeometry(1, 40, 30, -Math.PI / 2, Math.PI * 2);
      var pos = geo.attributes.position;
      for (var i = 0; i < pos.count; i++) {
        var ux = pos.getX(i);
        var uy = pos.getY(i);
        var uz = pos.getZ(i);

        var sx = 0.087;
        var sy = 0.114;
        var sz = 0.099;

        // Subtle cranial fullness at back-top of skull
        if (uz < -0.08 && uy > -0.15) {
          sz *= 1.05;
        }
        // Subtle temporal narrowing on sides of forehead
        if (Math.abs(ux) > 0.65 && uy > 0.06 && uy < 0.55 && uz > -0.1) {
          sx *= 0.96;
        }
        // Anatomical jawline taper & soft realistic chin (mentum)
        if (uy < 0.02) {
          var jawT = Math.min(1, (0.02 - uy) / 0.98);
          sx *= (1 - jawT * 0.30);
          if (uz > 0.25 && uy < -0.44 && Math.abs(ux) < 0.38) {
            var chinBell = Math.cos((ux / 0.38) * Math.PI * 0.5) * Math.sin(Math.min(1, (-0.44 - uy) / 0.50) * Math.PI);
            sz += chinBell * 0.012;
          }
          if (uz < 0.32 && uy < -0.60) {
            sy *= 0.95;
          }
        }
        // Gentle supraorbital brow ridge
        if (uz > 0.62 && uy > 0.15 && uy < 0.31 && Math.abs(ux) < 0.62) {
          var browW = Math.cos((ux / 0.62) * Math.PI * 0.5) * Math.sin(((uy - 0.15) / 0.16) * Math.PI);
          sz += browW * 0.0064;
        }
        // Gently recessed orbital eye sockets
        if (uz > 0.58 && uy > -0.05 && uy < 0.20) {
          var exDist = Math.hypot((Math.abs(ux) - 0.35) / 0.21, (uy - 0.06) / 0.13);
          if (exDist < 1) {
            sz -= (1 - exDist * exDist) * 0.0098;
          }
        }
        // Soft zygomatic cheekbones
        if (uz > 0.30 && uy > -0.22 && uy < 0.06 && Math.abs(ux) > 0.36 && Math.abs(ux) < 0.84) {
          var ck = Math.sin(((Math.abs(ux) - 0.36) / 0.48) * Math.PI) * Math.sin(((uy + 0.22) / 0.28) * Math.PI);
          sx += ck * 0.006;
          sz += ck * 0.0046;
        }
        // Natural anatomical 3D nose bridge + soft rounded tip + subtle nostril wings (no pointy beak!)
        if (uz > 0.72 && uy > -0.24 && uy < 0.15 && Math.abs(ux) < 0.19) {
          var ny = (uy + 0.24) / 0.39; // 0 at base, 1 at bridge top
          var noseProfile = Math.sin(ny * Math.PI) * (1.12 - ny * 0.48);
          var noseWidth = 0.092 + (1 - ny) * 0.072;
          if (Math.abs(ux) < noseWidth) {
            var nxBell = Math.cos((Math.abs(ux) / noseWidth) * Math.PI * 0.5);
            sz += noseProfile * nxBell * 0.0205;
          }
        }
        // Soft sculpted 3D lips (upper & lower lip cushion)
        if (uz > 0.68 && uy > -0.45 && uy < -0.23 && Math.abs(ux) < 0.27) {
          var lx = Math.cos((Math.abs(ux) / 0.27) * Math.PI * 0.5);
          var upLip = Math.exp(-Math.pow((uy + 0.308) / 0.044, 2));
          var loLip = Math.exp(-Math.pow((uy + 0.376) / 0.050, 2));
          sz += lx * (upLip * 0.0072 + loLip * 0.0086);
        }

        pos.setXYZ(i, ux * sx, uy * sy, uz * sz);
      }
      geo.computeVertexNormals();
      return geo;
    })();

    // 2) Sculpted LatheGeometry Torsos & Limbs with TRUE-HEIGHT UV Mapping
    // phiStart = -PI puts u=0.5 (canvas x center) dead-center on +Z front chest!
    function makeBodyLathe(profile, segs) {
      var pts = profile.map(function (p) { return new THREE.Vector2(p[0], p[1]); });
      var g = new THREE.LatheGeometry(pts, segs || 24, -Math.PI, Math.PI * 2);
      // Remap uv.y to true physical vertical height so collars/logos/pockets never distort!
      var pos = g.attributes.position;
      var uv = g.attributes.uv;
      var minY = Infinity, maxY = -Infinity;
      for (var i = 0; i < pos.count; i++) {
        var py = pos.getY(i);
        if (py < minY) minY = py;
        if (py > maxY) maxY = py;
      }
      var spanY = Math.max(0.001, maxY - minY);
      for (var j = 0; j < pos.count; j++) {
        uv.setY(j, (pos.getY(j) - minY) / spanY);
      }
      uv.needsUpdate = true;
      g.computeVertexNormals();
      return g;
    }
    // Bir nechta geometriyani bittaga yig'adi: [geometriya, Matrix4] juftliklari → indekssiz geometriya
    function mergeGeos(parts) {
      var pos = [], nor = [], uvs = [];
      parts.forEach(function (pt) {
        var gq = pt[0].index ? pt[0].toNonIndexed() : pt[0].clone();
        if (pt[1]) gq.applyMatrix4(pt[1]);
        var p = gq.attributes.position.array, nn = gq.attributes.normal.array, uu = gq.attributes.uv.array;
        for (var i = 0; i < p.length; i++) { pos.push(p[i]); nor.push(nn[i]); }
        for (var k = 0; k < uu.length; k++) uvs.push(uu[k]);
      });
      var out = new THREE.BufferGeometry();
      out.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      out.setAttribute("normal", new THREE.Float32BufferAttribute(nor, 3));
      out.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
      return out;
    }
    function capsuleBetween(ax, ay, az, bx, by, bz, r) {
      var a = new THREE.Vector3(ax, ay, az), b = new THREE.Vector3(bx, by, bz);
      var dir = b.clone().sub(a), len = dir.length();
      return [new THREE.CapsuleGeometry(r, len, 3, 8), new THREE.Matrix4().compose(
        a.add(b).multiplyScalar(0.5),
        new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.normalize()),
        new THREE.Vector3(1, 1, 1)
      )];
    }

    // Kesimlari (super)ellips bo'lgan qobiq — gavda aylanma jism emas: yelka keng, ko'krak yassi.
    // Halqa: [y, rx, rz old, rz orqa, kvadratlik (2 — ellips), old tomondagi ochilish yarim burchagi].
    // UV lathe bilan bir xil: u = 0.5 — old (+z), v — haqiqiy balandlik (kiyim teksturasi joyida yotadi).
    // Ochilish berilsa halqa old tomondan boshlanadi (kurtka): u = 0 va 1 — ikki old cheti.
    function loftGeo(rings, segs) {
      var pos = [], uv = [], idx = [];
      var y0 = rings[0][0], span = rings[rings.length - 1][0] - y0;
      var opened = rings.some(function (r) { return r[5]; });
      rings.forEach(function (r) {
        var n = 2 / (r[4] || 2), open = r[5] || 0;
        for (var s = 0; s <= segs; s++) {
          var t = s / segs;
          var a = opened ? open + t * (Math.PI * 2 - open * 2) : -Math.PI + t * Math.PI * 2;
          var sn = Math.sin(a), cs = Math.cos(a);
          pos.push(
            r[1] * (sn < 0 ? -1 : 1) * Math.pow(Math.abs(sn), n),
            r[0],
            (cs >= 0 ? r[2] : r[3]) * (cs < 0 ? -1 : 1) * Math.pow(Math.abs(cs), n)
          );
          uv.push(t, (r[0] - y0) / span);
        }
      });
      for (var j = 0; j < rings.length - 1; j++) {
        for (var k = 0; k < segs; k++) {
          var a0 = j * (segs + 1) + k, b0 = a0 + segs + 1;
          idx.push(a0, a0 + 1, b0, a0 + 1, b0 + 1, b0);
        }
      }
      var g = new THREE.BufferGeometry();
      g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
      g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
      g.setIndex(idx);
      g.computeVertexNormals();
      if (!opened) { // orqadagi chok: ikki chetdagi normal bir xil bo'lsin
        var nr = g.attributes.normal;
        for (var q = 0; q < rings.length; q++) {
          var i0 = q * (segs + 1), i1 = i0 + segs;
          var nx = nr.getX(i0) + nr.getX(i1), ny = nr.getY(i0) + nr.getY(i1), nz = nr.getZ(i0) + nr.getZ(i1);
          var nl = Math.hypot(nx, ny, nz) || 1;
          nr.setXYZ(i0, nx / nl, ny / nl, nz / nl);
          nr.setXYZ(i1, nx / nl, ny / nl, nz / nl);
        }
      }
      return g;
    }
    var TORSO_RINGS = {
      male: [
        [0.845, 0.012, 0.012, 0.012], [0.85, 0.166, 0.112, 0.118, 2.2], [0.9, 0.166, 0.113, 0.118, 2.2],
        [1.0, 0.158, 0.112, 0.106, 2.2], [1.1, 0.164, 0.118, 0.108, 2.3], [1.22, 0.18, 0.126, 0.116, 2.4],
        [1.315, 0.196, 0.128, 0.124, 2.5], [1.375, 0.204, 0.112, 0.122, 2.6], [1.415, 0.186, 0.092, 0.11, 2.5],
        [1.445, 0.128, 0.072, 0.09, 2.2], [1.468, 0.072, 0.06, 0.068], [1.478, 0.058, 0.054, 0.06]
      ],
      female: [
        [0.845, 0.012, 0.012, 0.012], [0.85, 0.17, 0.11, 0.12, 2.1], [0.92, 0.166, 0.108, 0.118, 2.1],
        [1.02, 0.136, 0.098, 0.094], [1.12, 0.134, 0.1, 0.092], [1.22, 0.15, 0.118, 0.1, 2.1],
        [1.29, 0.16, 0.132, 0.106, 2.2], [1.345, 0.17, 0.118, 0.11, 2.4], [1.385, 0.176, 0.098, 0.108, 2.5],
        [1.42, 0.158, 0.082, 0.098, 2.4], [1.447, 0.108, 0.066, 0.08, 2.1], [1.466, 0.062, 0.054, 0.06], [1.474, 0.05, 0.048, 0.054]
      ]
    };
    TORSO_RINGS.tunic = [
      [0.665, 0.012, 0.012, 0.012], [0.67, 0.205, 0.15, 0.158, 2.1], [0.78, 0.192, 0.138, 0.146, 2.1], [0.9, 0.176, 0.118, 0.126, 2.1]
    ].concat(TORSO_RINGS.female.slice(3));
    // Kurtka — gavdadan sal katta alohida qavat: tugma atrofida yopiq, yuqoriga V bo'lib ochiladi
    function jacketRings(base) {
      function open(y) {
        return y < 1.04 ? 0.03 + (1.04 - y) * 0.42 : 0.03 + Math.pow((y - 1.04) / 0.41, 1.5) * 0.62;
      }
      var rings = [[0.8, base[1][1] + 0.017, base[1][2] + 0.02, base[1][3] + 0.016, base[1][4], open(0.8)]];
      base.slice(2, base.length - 2).forEach(function (r) {
        rings.push([r[0], r[1] + 0.012, r[2] + 0.015, r[3] + 0.012, r[4], open(r[0])]);
      });
      return rings;
    }
    var torsoGeos = {
      male: loftGeo(TORSO_RINGS.male, 28),
      female: loftGeo(TORSO_RINGS.female, 28),
      tunic: loftGeo(TORSO_RINGS.tunic, 30),
      jacketMale: loftGeo(jacketRings(TORSO_RINGS.male), 28),
      jacketFemale: loftGeo(jacketRings(TORSO_RINGS.female), 28),
      collar: makeBodyLathe([
        [0.070, 0.0], [0.072, 0.022], [0.065, 0.044], [0.056, 0.042], [0.058, 0.010]
      ], 22)
    };
    // Subtle vertical cloth pleats on flowing tunic/coat skirt
    (function addTunicPleats() {
      var p = torsoGeos.tunic.attributes.position;
      for (var i = 0; i < p.count; i++) {
        var y = p.getY(i);
        if (y < 1.02) {
          var ang = Math.atan2(p.getX(i), p.getZ(i));
          var w = (1.02 - y) / 0.35;
          var rScale = 1 + Math.sin(ang * 7) * 0.024 * w;
          p.setX(i, p.getX(i) * rScale);
          p.setZ(i, p.getZ(i) * rScale);
        }
      }
      torsoGeos.tunic.computeVertexNormals();
    })();

    // 3) Seamless Rounded-Dome Anatomical Limb Profiles (smooth deltoid/elbow/knee joints, zero ball-joint seam!)
    var limbGeos = {
      thigh: makeBodyLathe([
        [0.0, -0.465], [0.038, -0.455], [0.057, -0.432], [0.063, -0.34],
        [0.076, -0.18], [0.084, -0.04], [0.076, 0.015], [0.046, 0.042], [0.0, 0.048]
      ], 18),
      shin: makeBodyLathe([
        [0.0, -0.44], [0.036, -0.43], [0.041, -0.36], [0.057, -0.22],
        [0.061, -0.09], [0.056, -0.01], [0.040, 0.024], [0.0, 0.034]
      ], 18),
      upperArm: makeBodyLathe([
        [0.0, -0.3], [0.034, -0.297], [0.0415, -0.278], [0.045, -0.19],
        [0.051, -0.09], [0.056, -0.015], [0.054, 0.020], [0.042, 0.046], [0.020, 0.058], [0.0, 0.062]
      ], 16),
      shortSleeve: makeBodyLathe([
        [0.0, -0.202], [0.036, -0.198], [0.049, -0.178], [0.053, -0.09],
        [0.057, -0.015], [0.055, 0.020], [0.042, 0.046], [0.020, 0.058], [0.0, 0.062]
      ], 16),
      forearm: makeBodyLathe([
        [0.0, -0.264], [0.018, -0.258], [0.027, -0.240], [0.033, -0.16],
        [0.0405, -0.055], [0.0405, -0.004], [0.031, 0.022], [0.0, 0.03]
      ], 16),
      // Shim pochasi: to'pig'igacha deyarli tekis tushadi va poyabzal ustini yopadi
      trouserShin: makeBodyLathe([
        [0.0, -0.447], [0.05, -0.442], [0.054, -0.4], [0.056, -0.3],
        [0.06, -0.18], [0.062, -0.06], [0.058, -0.005], [0.042, 0.024], [0.0, 0.034]
      ], 18)
    };
    // Kaft — bitta geometriya (o'ng qo'l: tashqi tomon +x, kaft songa qaragan, barmoqlar bo'shashgan);
    // chap qo'l x bo'yicha ko'zgu. Uzunligi ~18 sm — haqiqiy o'lcham.
    var npcHandGeo = (function () {
      var parts = [];
      function ell(rx, ry, rz, x, y, z) {
        parts.push([new THREE.SphereGeometry(1, 12, 9), new THREE.Matrix4().compose(
          new THREE.Vector3(x, y, z), new THREE.Quaternion(), new THREE.Vector3(rx, ry, rz))]);
      }
      ell(0.021, 0.024, 0.028, 0, -0.012, 0);
      ell(0.0135, 0.044, 0.037, -0.001, -0.05, 0.001);
      // [uzunlik, yo'g'onlik, birinchi bo'g'im bukilishi] — ko'rsatkichdan jimjiloqqa
      [[0.072, 0.0083, 0.16], [0.08, 0.0086, 0.22], [0.074, 0.0081, 0.3], [0.058, 0.0071, 0.38]].forEach(function (f, i) {
        var z = 0.0262 - i * 0.0172, x = -0.002, y = -0.084, a = f[2];
        [0.5, 0.31, 0.25].forEach(function (frac, si) {
          var len = f[0] * frac, nx = x - Math.sin(a) * len, ny = y - Math.cos(a) * len;
          parts.push(capsuleBetween(x, y, z, nx, ny, z, f[1] * (1 - si * 0.07)));
          x = nx; y = ny; a += si === 0 ? 0.5 : 0.35;
        });
      });
      parts.push(capsuleBetween(-0.004, -0.03, 0.03, -0.012, -0.062, 0.05, 0.0105));
      parts.push(capsuleBetween(-0.012, -0.062, 0.05, -0.02, -0.092, 0.054, 0.0088));
      return mergeGeos(parts);
    })();

    // 4) Sculpted Continuous Anatomical Hair Shells & Draped Silk Hijab (zero lumpy tubes or earmuffs!)
    var hairGeos = {
      // Men's tailored short hair: wraps full crown, temples, swept forehead wave & tapered occipital nape
      maleShort: (function () {
        var geo = new THREE.SphereGeometry(1, 30, 22, -Math.PI / 2, Math.PI * 2);
        var pos = geo.attributes.position;
        for (var i = 0; i < pos.count; i++) {
          var ux = pos.getX(i), uy = pos.getY(i), uz = pos.getZ(i);
          var sx = 0.094, sy = 0.118, sz = 0.106;
          // Push front face area smoothly inside skull so hair starts cleanly at the forehead hairline
          if (uz > 0.12 && uy < 0.7) {
            var faceMask = Math.min(1, (uz - 0.12) / 0.35) * Math.min(1, (0.7 - uy) / 0.28);
            var shrink = 1 - faceMask * 0.24;
            sx *= shrink; sy *= shrink; sz *= shrink;
          }
          // Taper cleanly above ears & down to natural occipital nape at the back
          if (uy < -0.08) {
            var backFactor = Math.max(0, -uz);
            var lowerLimit = -0.10 - backFactor * 0.44; // extends down to -0.54 at the back nape!
            if (uy < lowerLimit) {
              var tuck = Math.min(1, (lowerLimit - uy) / 0.25);
              sx *= (1 - tuck * 0.22);
              sz *= (1 - tuck * 0.22);
            }
          }
          // Subtle styled volume wave at front-top quiff/part
          if (uy > 0.45 && uz > -0.1) {
            var quiff = Math.sin(((uy - 0.45) / 0.55) * Math.PI) * Math.max(0, uz + 0.1);
            sy += quiff * 0.011;
            sz += quiff * 0.008;
            sx += Math.sin(ux * 3.5) * 0.002;
          }
          if (uy > -0.05) { // taralgan soch notekisligi — silliq dubulg'a bo'lib ko'rinmasin
            var lump = 1 + Math.sin(ux * 6.3 + uy * 4.1) * Math.sin(uz * 5.2 - uy * 3.3) * 0.022;
            sx *= lump; sy *= lump; sz *= lump;
          }
          pos.setXYZ(i, ux * sx, 0.069 + uy * sy, -0.004 + uz * sz);
        }
        geo.computeVertexNormals();
        return geo;
      })(),

      // Women's sleek flowing shoulder-length hair: continuous parted crown + soft cheek frame + waved back drape
      femaleLong: (function () {
        var geo = new THREE.SphereGeometry(1, 34, 26, -Math.PI / 2, Math.PI * 2);
        var pos = geo.attributes.position;
        for (var i = 0; i < pos.count; i++) {
          var ux = pos.getX(i), uy = pos.getY(i), uz = pos.getZ(i);
          var x = ux * 0.099;
          var y = 0.070 + uy * 0.122;
          var z = -0.007 + uz * 0.110;

          // Subtle natural center part valley along top of crown
          if (uy > 0.55 && Math.abs(ux) < 0.22) {
            y -= (1 - Math.abs(ux) / 0.22) * 0.0045;
          }
          // Open clean natural oval for the face (tuck front lower vertices smoothly behind face surface)
          var faceAngle = Math.atan2(ux, uz); // 0 is straight front +Z
          var isFrontFace = uz > 0.18 && uy < 0.50 && Math.abs(faceAngle) < 0.88;
          if (isFrontFace) {
            var fm = Math.cos((faceAngle / 0.88) * Math.PI * 0.5) * Math.min(1, (0.50 - uy) / 0.26);
            x *= (1 - fm * 0.30);
            z *= (1 - fm * 0.34);
          } else if (uy < 0.05) {
            // Flowing hair curtain draping smoothly down sides & back onto upper shoulders
            var drapeT = Math.min(1, (0.05 - uy) / 1.05);
            var backWeight = Math.max(0.25, (1 - uz) * 0.58);
            var drop = drapeT * drapeT * (0.145 * backWeight + 0.045);
            y -= drop;
            // Gentle outward drape over shoulders + soft organic hair waves
            var wave = Math.sin(faceAngle * 7 + drapeT * 5.0) * 0.0035 * drapeT;
            x *= (1 + drapeT * 0.22 * backWeight) + wave;
            z = z * (1 + drapeT * 0.08) - drapeT * 0.022 * backWeight + wave * 0.6;
          }
          pos.setXYZ(i, x, y, z);
        }
        geo.computeVertexNormals();
        return geo;
      })(),

      // Women's neat pulled-back hair shell (paired with low/mid chignon bun)
      femaleBunShell: (function () {
        var geo = new THREE.SphereGeometry(1, 28, 22, -Math.PI / 2, Math.PI * 2);
        var pos = geo.attributes.position;
        for (var i = 0; i < pos.count; i++) {
          var ux = pos.getX(i), uy = pos.getY(i), uz = pos.getZ(i);
          var sx = 0.094, sy = 0.118, sz = 0.105;
          var faceAngle = Math.atan2(ux, uz);
          if (uz > 0.16 && uy < 0.52 && Math.abs(faceAngle) < 0.92) {
            var fm = Math.cos((faceAngle / 0.92) * Math.PI * 0.5) * Math.min(1, (0.52 - uy) / 0.26);
            sx *= (1 - fm * 0.26);
            sz *= (1 - fm * 0.30);
          }
          if (uy < -0.25) {
            var tuck = Math.min(1, (-0.25 - uy) / 0.35);
            sx *= (1 - tuck * 0.20);
            sz *= (1 - tuck * 0.20);
          }
          pos.setXYZ(i, ux * sx, 0.069 + uy * sy, -0.006 + uz * sz);
        }
        geo.computeVertexNormals();
        return geo;
      })(),

      // Seamless Draped Uzbek Silk Hijab / Ro'mol (continuous head wrap + under-chin wimple + soft shoulder shawl!)
      hijab: (function () {
        var geo = new THREE.SphereGeometry(1, 36, 28, -Math.PI / 2, Math.PI * 2);
        var pos = geo.attributes.position;
        for (var i = 0; i < pos.count; i++) {
          var ux = pos.getX(i), uy = pos.getY(i), uz = pos.getZ(i);
          var x = ux * 0.101;
          var y = 0.072 + uy * 0.125;
          var z = -0.008 + uz * 0.112;

          // Subtle rear hair-bun volume tucked naturally inside the hijab
          if (uz < -0.35 && uy > -0.15 && uy < 0.52) {
            var bunW = Math.max(0, (-uz - 0.35) / 0.65) * Math.sin(((uy + 0.15) / 0.67) * Math.PI);
            z -= bunW * 0.026;
          }

          // Clean, graceful oval opening around face (forehead + cheeks + under-chin frame)
          var faceDist = Math.hypot(ux / 0.62, (uy - 0.04) / 0.60);
          if (uz > 0.22 && faceDist < 1.0) {
            var tuckF = (1 - faceDist * faceDist) * Math.min(1, (uz - 0.22) / 0.30);
            x *= (1 - tuckF * 0.34);
            z *= (1 - tuckF * 0.44);
          }

          // Continuous neck wrap & flared silk shoulder shawl drape below chin
          if (uy < -0.44) {
            var shT = Math.min(1, (-0.44 - uy) / 0.56); // 0 at chin, 1 at bottom shawl edge
            var ang = Math.atan2(ux, uz);
            // Smooth neck waist then graceful shoulder flare
            var flare = 0.76 + Math.pow(shT, 0.85) * 0.96;
            // Slightly deeper drape over front chest & back shoulders
            var chestDepth = (uz > 0 ? 0.055 : 0.042) * shT;
            var pleat = 1 + Math.sin(ang * 8 + shT * 2.5) * 0.025 * shT;
            x = ux * 0.104 * flare * pleat;
            y = 0.015 - shT * 0.195 - chestDepth * 0.45;
            z = uz * 0.088 * flare * pleat + (uz > 0 ? 0.012 * shT : -0.010 * shT);
          }
          pos.setXYZ(i, x, y, z);
        }
        geo.computeVertexNormals();
        return geo;
      })()
    };

    // 5) High-Resolution 512x512 Photorealistic Portrait Face Texture (u=0.5 -> +Z front!)
    var FACE_PX = liteGpu ? 512 : 1024; // yuz teksturaning kichik qismini egallaydi — kompyuterda aniqroq
    function getFaceMat(skinHex, irisHex, hairHex, female, beard, child, bald) {
      var key = [skinHex, irisHex, hairHex, female ? 1 : 0, beard ? 1 : 0, child ? 1 : 0, bald ? 1 : 0].join(":");
      if (faceTexCache[key]) return faceTexCache[key];

      var cv = document.createElement("canvas");
      cv.width = cv.height = FACE_PX;
      var c = cv.getContext("2d");
      c.scale(FACE_PX / 512, FACE_PX / 512);

      // Base warm skin fill + smooth anatomical tonal zones
      c.fillStyle = hexStr(skinHex);
      c.fillRect(0, 0, 512, 512);

      var glow = c.createRadialGradient(256, 240, 18, 256, 258, 152);
      glow.addColorStop(0, shadeHex(skinHex, 1.09));
      glow.addColorStop(0.55, hexStr(skinHex));
      glow.addColorStop(1, shadeHex(skinHex, 0.85));
      c.fillStyle = glow;
      c.fillRect(92, 84, 328, 344);

      // Seamless scalp, temple & full occipital nape hair fade (eliminates back-of-head pale gap!)
      if (!bald) {
        var scalpGrad = c.createLinearGradient(0, 0, 0, 172);
        scalpGrad.addColorStop(0, hexStr(hairHex));
        scalpGrad.addColorStop(0.76, hexStr(hairHex));
        scalpGrad.addColorStop(1, "rgba(0,0,0,0)");
        c.fillStyle = scalpGrad;
        c.fillRect(0, 0, 512, 172);

        // Full back-of-head & behind-ear fade down to natural nape hairline
        var backFade = c.createLinearGradient(0, 145, 0, 385);
        backFade.addColorStop(0, hexStr(hairHex));
        backFade.addColorStop(0.72, shadeHex(hairHex, 0.92));
        backFade.addColorStop(0.92, "rgba(22,16,12,0.35)");
        backFade.addColorStop(1, "rgba(0,0,0,0)");
        c.fillStyle = backFade;
        c.fillRect(0, 145, 162, 240);
        c.fillRect(350, 145, 162, 240);

        // Natural sideburns right in front of ears
        if (!female && !child) {
          c.fillStyle = "rgba(25,18,14,0.44)";
          c.fillRect(150, 210, 14, 66);
          c.fillRect(348, 210, 14, 66);
        }
      }

      // Soft warm subsurface blush on cheeks & nose bridge
      var blushA = female || child ? 0.17 : 0.10;
      [-48, 48].forEach(function (bx) {
        var bl = c.createRadialGradient(256 + bx, 276, 4, 256 + bx, 276, 36);
        bl.addColorStop(0, "rgba(218,104,96," + blushA + ")");
        bl.addColorStop(1, "rgba(218,104,96,0)");
        c.fillStyle = bl;
        c.beginPath();
        c.arc(256 + bx, 276, 36, 0, Math.PI * 2);
        c.fill();
      });
      var noseWarm = c.createRadialGradient(256, 276, 2, 256, 276, 18);
      noseWarm.addColorStop(0, "rgba(220,120,104,0.12)");
      noseWarm.addColorStop(1, "rgba(220,120,104,0)");
      c.fillStyle = noseWarm;
      c.beginPath();
      c.arc(256, 276, 18, 0, Math.PI * 2);
      c.fill();

      // Expressive anatomical eyes (slightly larger & crisper so eyes read vividly at 2-3m!)
      [-1, 1].forEach(function (s) {
        var ex = 256 + s * 33;
        var ey = 239;

        // Soft orbital ambient occlusion
        var sock = c.createRadialGradient(ex, ey, 6, ex, ey, 29);
        sock.addColorStop(0, "rgba(62,34,22,0.13)");
        sock.addColorStop(1, "rgba(62,34,22,0)");
        c.fillStyle = sock;
        c.beginPath();
        c.ellipse(ex, ey, 26, 17, 0, 0, Math.PI * 2);
        c.fill();

        // Almond sclera with inner caruncle & layered iris
        c.save();
        c.beginPath();
        c.moveTo(ex - s * 15, ey + 0.5);
        c.quadraticCurveTo(ex, ey - 10.5, ex + s * 16.5, ey - 1.5);
        c.quadraticCurveTo(ex, ey + 8.5, ex - s * 15, ey + 0.5);
        c.closePath();
        c.fillStyle = "#f4f1ea";
        c.fill();
        c.clip();

        // Subtle pink inner tear duct
        c.fillStyle = "rgba(205,112,108,0.58)";
        c.beginPath();
        c.arc(ex - s * 13.5, ey + 0.5, 3.3, 0, Math.PI * 2);
        c.fill();

        // Detailed layered iris (limbal ring + radial iris fibers + deep pupil + dual catchlights)
        c.fillStyle = shadeHex(irisHex, 0.38);
        c.beginPath();
        c.arc(ex, ey - 0.5, 8.6, 0, Math.PI * 2);
        c.fill();
        var irisGrad = c.createRadialGradient(ex, ey + 1.2, 1.8, ex, ey - 0.5, 7.6);
        irisGrad.addColorStop(0, shadeHex(irisHex, 1.38));
        irisGrad.addColorStop(0.62, hexStr(irisHex));
        irisGrad.addColorStop(1, shadeHex(irisHex, 0.44));
        c.fillStyle = irisGrad;
        c.beginPath();
        c.arc(ex, ey - 0.5, 7.5, 0, Math.PI * 2);
        c.fill();
        c.fillStyle = "#060508";
        c.beginPath();
        c.arc(ex, ey - 0.5, 3.6, 0, Math.PI * 2);
        c.fill();
        // Upper eyelid cast shadow
        c.fillStyle = "rgba(22,12,8,0.32)";
        c.fillRect(ex - 17, ey - 11, 34, 7.0);
        // Dual specular catchlights
        c.fillStyle = "#ffffff";
        c.beginPath(); c.arc(ex - 2.4, ey - 2.6, 2.0, 0, Math.PI * 2); c.fill();
        c.fillStyle = "rgba(255,255,255,0.70)";
        c.beginPath(); c.arc(ex + 2.6, ey + 2.0, 1.0, 0, Math.PI * 2); c.fill();
        c.restore();

        // Crisp upper lash line & tapered outer lash wing
        c.strokeStyle = "rgba(22,13,10,0.92)";
        c.lineWidth = female ? 3.8 : 2.6;
        c.lineCap = "round";
        c.beginPath();
        c.moveTo(ex - s * 14.5, ey + 0.5);
        c.quadraticCurveTo(ex, ey - 10.8, ex + s * 17.2, ey - 2.2);
        c.stroke();

        // Lower lash line & upper eyelid crease
        c.strokeStyle = "rgba(74,42,30,0.38)";
        c.lineWidth = 1.5;
        c.beginPath();
        c.moveTo(ex - s * 13, ey + 1.5);
        c.quadraticCurveTo(ex, ey + 8.0, ex + s * 14, ey + 0.5);
        c.stroke();
        c.strokeStyle = "rgba(86,48,34,0.48)";
        c.lineWidth = 2.0;
        c.beginPath();
        c.moveTo(ex - s * 15, ey - 6.0);
        c.quadraticCurveTo(ex, ey - 16.5, ex + s * 16.5, ey - 7.5);
        c.stroke();

        // Qosh: uchi ingichkalashadigan yaxlit shakl + ustidan ingichka tuklar
        var browTop = female ? 25.5 : 27, browLow = female ? 15.5 : 13.5;
        c.fillStyle = hexStr(hairHex);
        c.globalAlpha = 0.86;
        c.beginPath();
        c.moveTo(ex - s * 19, ey - 16);
        c.quadraticCurveTo(ex - s * 3, ey - browTop, ex + s * 20, ey - 19.5);
        c.quadraticCurveTo(ex - s * 3, ey - browTop + 5.5, ex - s * 19, ey - browLow);
        c.closePath();
        c.fill();
        c.globalAlpha = 0.5;
        c.strokeStyle = hexStr(hairHex);
        c.lineWidth = 0.9;
        for (var bh = 0; bh < 14; bh++) {
          var bt = bh / 13;
          var bx0 = (ex - s * 18) + s * bt * 36;
          var by0 = ey - 15.5 - Math.sin(bt * Math.PI * 0.8) * 7.5;
          c.beginPath();
          c.moveTo(bx0, by0 + 2.5);
          c.lineTo(bx0 + s * 3.4, by0 - 2.5);
          c.stroke();
        }
        c.globalAlpha = 1;
      });

      // Nose bridge subtle highlight, side shading & natural nostrils
      c.strokeStyle = "rgba(255,246,236,0.22)";
      c.lineWidth = 4.2;
      c.lineCap = "round";
      c.beginPath();
      c.moveTo(256, 240);
      c.lineTo(256, 275);
      c.stroke();
      c.fillStyle = "rgba(74,40,26,0.13)";
      c.beginPath();
      c.ellipse(256, 285, 13.5, 4.6, 0, 0, Math.PI * 2);
      c.fill();
      c.fillStyle = "rgba(44,20,14,0.42)";
      c.beginPath(); c.ellipse(248.5, 284.5, 4.2, 2.1, 0.22, 0, Math.PI * 2); c.fill();
      c.beginPath(); c.ellipse(263.5, 284.5, 4.2, 2.1, -0.22, 0, Math.PI * 2); c.fill();

      // Subtle philtrum & natural warm smiling lips
      c.strokeStyle = "rgba(80,44,30,0.16)";
      c.lineWidth = 3;
      c.beginPath(); c.moveTo(253, 290); c.lineTo(252, 306); c.stroke();
      c.beginPath(); c.moveTo(259, 290); c.lineTo(260, 306); c.stroke();

      // Upper lip
      c.fillStyle = female ? "rgba(178,72,78,0.86)" : "rgba(146,80,72,0.74)";
      c.beginPath();
      c.moveTo(230, 315);
      c.quadraticCurveTo(246, 305, 256, 310);
      c.quadraticCurveTo(266, 305, 282, 315);
      c.quadraticCurveTo(256, 320, 230, 315);
      c.fill();
      // Lower lip
      c.fillStyle = female ? "rgba(200,96,98,0.82)" : "rgba(168,96,86,0.68)";
      c.beginPath();
      c.moveTo(231, 315);
      c.quadraticCurveTo(256, 320, 281, 315);
      c.quadraticCurveTo(256, 333, 231, 315);
      c.fill();
      // Gentle friendly smile parting line
      c.strokeStyle = "rgba(74,32,28,0.62)";
      c.lineWidth = 1.9;
      c.beginPath();
      c.moveTo(229, 314.5);
      c.quadraticCurveTo(256, 321, 283, 314.5);
      c.stroke();
      // Lower lip soft specular shine + under-lip shadow
      c.fillStyle = "rgba(255,238,232,0.30)";
      c.beginPath(); c.ellipse(256, 322.5, 9.5, 2.4, 0, 0, Math.PI * 2); c.fill();
      c.fillStyle = "rgba(70,38,26,0.18)";
      c.beginPath(); c.ellipse(256, 333.5, 12, 3.2, 0, 0, Math.PI * 2); c.fill();

      // Groomed beard / stubble / mustache blended naturally along jawline
      if (beard && !female && !child) {
        // Soqol jag' bo'ylab — lab atrofi ochiq; ustidan kalta tuklar
        c.save();
        c.beginPath();
        c.ellipse(256, 340, 70, 48, 0, 0, Math.PI * 2);
        c.ellipse(256, 317, 30, 12, 0, 0, Math.PI * 2);
        c.clip("evenodd");
        var bGrad = c.createRadialGradient(256, 346, 22, 256, 340, 70);
        bGrad.addColorStop(0, "rgba(24,18,14,0.74)");
        bGrad.addColorStop(0.72, "rgba(24,18,14,0.52)");
        bGrad.addColorStop(1, "rgba(24,18,14,0)");
        c.fillStyle = bGrad;
        c.fillRect(180, 286, 152, 108);
        var bRnd = seeded(hairHex % 7919 + 3);
        c.strokeStyle = hexStr(hairHex);
        c.lineWidth = 0.9;
        c.globalAlpha = 0.55;
        for (var bs = 0; bs < 420; bs++) {
          var ba = bRnd() * Math.PI * 2, br = Math.sqrt(bRnd());
          var bx = 256 + Math.cos(ba) * br * 62, by = 340 + Math.sin(ba) * br * 42;
          c.beginPath();
          c.moveTo(bx, by);
          c.lineTo(bx + (bRnd() - 0.5) * 1.6, by + 2.6 + bRnd() * 1.6);
          c.stroke();
        }
        c.restore();
        c.strokeStyle = hexStr(hairHex);
        c.lineWidth = 6.2;
        c.lineCap = "round";
        c.beginPath();
        c.moveTo(232, 306);
        c.quadraticCurveTo(256, 299, 280, 306);
        c.stroke();
      }

      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = maxAniso;
      faceTexCache[key] = skinMaterial({ map: tex });
      return faceTexCache[key];
    }

    // 6) Tailored 512x512 High-Res Clothing Texture (true-height UV, u=0.5 -> x=256 is EXACT front chest!)
    function getOutfitMat(shirtHex, cashier, female) {
      var key = [shirtHex, cashier ? 1 : 0, female ? 1 : 0].join(":");
      if (outfitTexCache[key]) return outfitTexCache[key];

      var cv = document.createElement("canvas");
      cv.width = 512;
      cv.height = 512;
      var c = cv.getContext("2d");
      c.fillStyle = hexStr(shirtHex);
      c.fillRect(0, 0, 512, 512);

      // Natural garment top-down studio light falloff & waist crease AO
      var grad = c.createLinearGradient(0, 0, 0, 512);
      grad.addColorStop(0, "rgba(255,255,255,0.11)");
      grad.addColorStop(0.45, "rgba(0,0,0,0)");
      grad.addColorStop(1, "rgba(0,0,0,0.22)");
      c.fillStyle = grad;
      c.fillRect(0, 0, 512, 512);

      // Yumshoq, tartibsiz burmalar (bir xil yo'l-yo'l emas) — bel va yon tomonda quyuqroq
      var foldRnd = seeded(shirtHex % 9973 + 7);
      for (var fx = 0; fx < 16; fx++) {
        var fcx = foldRnd() * 512, fw = 14 + foldRnd() * 30, fy = 150 + foldRnd() * 250, fh = 90 + foldRnd() * 200;
        c.save();
        c.translate(fcx, fy + fh / 2);
        c.scale(1, fh / fw / 2);
        [[0, "rgba(0,0,0,0.085)"], [fw * 0.55, "rgba(255,255,255,0.05)"]].forEach(function (fo) {
          var fold = c.createRadialGradient(fo[0], 0, 0, fo[0], 0, fw);
          fold.addColorStop(0, fo[1]);
          fold.addColorStop(1, "rgba(0,0,0,0)");
          c.fillStyle = fold;
          c.fillRect(fo[0] - fw, -fw, fw * 2, fw * 2);
        });
        c.restore();
      }

      var frontX = 256; // u = 0.5 dead-center on chest!
      if (cashier) {
        // Authentic TezSavdo Supermarket Cashier Uniform:
        // Deep navy-teal branded vest over crisp white polo shirt + vivid cyan piping + TEZSAVDO chest emblem!
        c.fillStyle = "#0b4f64";
        c.fillRect(0, 68, 512, 444);
        // Subtle vertical vest panel stitching
        c.strokeStyle = "rgba(63,192,212,0.22)";
        c.lineWidth = 2;
        c.beginPath();
        c.moveTo(frontX - 78, 72); c.lineTo(frontX - 74, 512);
        c.moveTo(frontX + 78, 72); c.lineTo(frontX + 74, 512);
        c.stroke();

        // Crisp white polo shirt collar & V-neck opening at top chest
        c.fillStyle = "#f8fafc";
        c.fillRect(0, 0, 512, 82);
        c.beginPath();
        c.moveTo(frontX - 42, 74);
        c.lineTo(frontX, 178);
        c.lineTo(frontX + 42, 74);
        c.closePath();
        c.fill();
        // Polo placket & buttons inside V-neck
        c.strokeStyle = "#cbd5e1";
        c.lineWidth = 2.5;
        c.beginPath(); c.moveTo(frontX, 82); c.lineTo(frontX, 168); c.stroke();
        c.fillStyle = "#94a3b8";
        c.beginPath(); c.arc(frontX, 108, 3.2, 0, Math.PI * 2); c.fill();
        c.beginPath(); c.arc(frontX, 138, 3.2, 0, Math.PI * 2); c.fill();

        // Vivid TezSavdo cyan V-neck trim & zipper line
        c.strokeStyle = "#3fc0d4";
        c.lineWidth = 5;
        c.beginPath();
        c.moveTo(frontX - 44, 74);
        c.lineTo(frontX, 182);
        c.lineTo(frontX + 44, 74);
        c.stroke();
        c.strokeStyle = "#083344";
        c.lineWidth = 4;
        c.beginPath(); c.moveTo(frontX, 182); c.lineTo(frontX, 512); c.stroke();
        // Branded cyan accent band near waist
        c.fillStyle = "#3fc0d4";
        c.fillRect(0, 444, 512, 16);

        // Crisp embroidered "TEZSAVDO" badge on left chest (clearly readable above counter!)
        c.fillStyle = "#ffffff";
        c.fillRect(frontX + 36, 152, 78, 38);
        c.fillStyle = "#0d7490";
        c.fillRect(frontX + 36, 152, 78, 12);
        c.fillStyle = "#0f172a";
        c.font = "800 15px system-ui, sans-serif";
        c.fillText("TEZSAVDO", frontX + 43, 181, 64);
      } else {
        // Tailored shirt / knitwear / tunic: crisp neckline trim, placket, buttons & subtle chest pocket
        c.fillStyle = shadeHex(shirtHex, 0.78);
        c.fillRect(0, 0, 512, 54);
        c.fillStyle = shadeHex(shirtHex, 0.72);
        c.fillRect(frontX - 8, 52, 16, female ? 120 : 210);
        c.fillStyle = "#e2e8f0";
        for (var by = 82; by <= (female ? 156 : 242); by += 42) {
          c.beginPath();
          c.arc(frontX, by, 4.0, 0, Math.PI * 2);
          c.fill();
        }
        if (!female) {
          c.strokeStyle = shadeHex(shirtHex, 0.65);
          c.lineWidth = 3;
          c.strokeRect(frontX + 38, 168, 52, 54);
        }
      }

      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = maxAniso;
      outfitTexCache[key] = new THREE.MeshStandardMaterial({
        map: tex,
        bumpMap: fabricBumpTex,
        bumpScale: 0.005,
        roughness: 0.78,
        metalness: 0.02
      });
      return outfitTexCache[key];
    }

    // Kurtka qavati: u = 0 va 1 — ikki old cheti (lapel shu yerda), v — balandlik
    var jacketMats = {};
    function getJacketMat(hex) {
      if (jacketMats[hex]) return jacketMats[hex];
      var cv = document.createElement("canvas");
      cv.width = 256;
      cv.height = 256;
      var c = cv.getContext("2d");
      c.fillStyle = hexStr(hex);
      c.fillRect(0, 0, 256, 256);
      var gr = c.createLinearGradient(0, 0, 0, 256);
      gr.addColorStop(0, "rgba(255,255,255,0.08)");
      gr.addColorStop(1, "rgba(0,0,0,0.2)");
      c.fillStyle = gr;
      c.fillRect(0, 0, 256, 256);
      var buttonY = 256 - 0.37 * 256; // tugma balandligi (v ~ 0.37)
      [0, 1].forEach(function (side) {
        var x0 = side * 256, dir = side ? -1 : 1;
        c.fillStyle = shadeHex(hex, 0.8);
        c.beginPath();
        c.moveTo(x0, buttonY);
        c.lineTo(x0 + dir * 22, 44);
        c.lineTo(x0 + dir * 13, 0);
        c.lineTo(x0, 0);
        c.closePath();
        c.fill();
        c.strokeStyle = shadeHex(hex, 0.56);
        c.lineWidth = 1.5;
        c.beginPath();
        c.moveTo(x0, buttonY);
        c.lineTo(x0 + dir * 22, 44);
        c.lineTo(x0 + dir * 13, 0);
        c.stroke();
        c.fillStyle = shadeHex(hex, 0.7);
        c.fillRect(side ? 196 : 30, 256 - 0.2 * 256, 30, 4); // cho'ntak qopqog'i
      });
      c.fillStyle = shadeHex(hex, 0.42);
      c.beginPath(); c.arc(6, buttonY, 3, 0, Math.PI * 2); c.fill();
      c.beginPath(); c.arc(6, buttonY + 28, 3, 0, Math.PI * 2); c.fill();
      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      jacketMats[hex] = new THREE.MeshStandardMaterial({
        map: tex, bumpMap: fabricBumpTex, bumpScale: 0.005, roughness: 0.82, metalness: 0.02, side: THREE.DoubleSide
      });
      return jacketMats[hex];
    }

    // 7) Anisotropic-style Hair Strand Material
    function getHairMat(hairHex) {
      if (hairTexCache[hairHex]) return hairTexCache[hairHex];
      var cv = document.createElement("canvas");
      cv.width = 256;
      cv.height = 128;
      var c = cv.getContext("2d");
      c.fillStyle = hexStr(hairHex);
      c.fillRect(0, 0, 256, 128);
      for (var i = 0; i < 360; i++) {
        var hx = (i * 17) % 256;
        c.fillStyle = i % 3 === 0 ? shadeHex(hairHex, 1.28) : (i % 3 === 1 ? shadeHex(hairHex, 0.74) : shadeHex(hairHex, 1.08));
        c.fillRect(hx, 0, 1.3, 128);
      }
      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      hairTexCache[hairHex] = new THREE.MeshStandardMaterial({
        map: tex,
        bumpMap: tex,
        bumpScale: 0.004,
        roughness: 0.62,
        metalness: 0.02
      });
      return hairTexCache[hairHex];
    }

    // Xaridor savati (qo'lda): to'rt qirrali qiya qobiq + yarim halqa tutqich
    var npcBasketGeo = new THREE.CylinderGeometry(0.2, 0.15, 0.2, 4, 1, true);
    npcBasketGeo.rotateY(Math.PI / 4);
    npcBasketGeo.scale(0.78, 1, 1.42);
    var npcBasketMat = new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.42, side: THREE.DoubleSide });
    var npcHandleGeo = new THREE.TorusGeometry(0.17, 0.0065, 6, 16, Math.PI);

    // Smartphone glowing screen material (TezSavdo Mijoz app in shopper's hand!)
    var phoneScreenMat = (function () {
      var pc = document.createElement("canvas");
      pc.width = 64;
      pc.height = 128;
      var cx = pc.getContext("2d");
      cx.fillStyle = "#0f172a";
      cx.fillRect(0, 0, 64, 128);
      cx.fillStyle = "#0d7490";
      cx.fillRect(0, 0, 64, 24);
      cx.fillStyle = "#ffffff";
      cx.font = "700 11px system-ui, sans-serif";
      cx.fillText("TezSavdo", 10, 16);
      cx.fillStyle = "#334155";
      cx.fillRect(6, 34, 52, 22);
      cx.fillRect(6, 62, 52, 22);
      cx.fillStyle = "#3fc0d4";
      cx.fillRect(6, 94, 52, 22);
      var pt = new THREE.CanvasTexture(pc);
      pt.colorSpace = THREE.SRGBColorSpace;
      return new THREE.MeshStandardMaterial({ map: pt, emissive: 0xffffff, emissiveMap: pt, emissiveIntensity: 0.65, roughness: 0.18 });
    })();

    // -----------------------------------------------------------------------
    // Ultra-Realistic Sculpted Human Factory
    // -----------------------------------------------------------------------
    function makePerson(opt) {
      opt = opt || {};
      var female = !!opt.female;
      var child = !!opt.child;
      var skinHex = opt.skin || 0xd2a07b;
      var hairHex = opt.hair || 0x1a1410;
      var skin = npcSkin(skinHex);
      var shirt = getOutfitMat(opt.jacket ? 0xf1f3f6 : (opt.shirt || 0x334155), !!opt.cashier, female);
      // Cashiers wear crisp white polo sleeves under their branded TezSavdo vest!
      var sleeveHex = opt.cashier ? 0xf1f5f9 : (opt.shirt || 0x334155);
      var sleeveMatP = pmat(sleeveHex, 0.78);
      if (!sleeveMatP.userData.fb) { sleeveMatP.bumpMap = fabricBumpTex; sleeveMatP.bumpScale = 0.004; sleeveMatP.userData.fb = true; }
      var pants = pmat(opt.pants || 0x232a33, 0.84);
      if (!pants.userData.fb) { pants.bumpMap = fabricBumpTex; pants.bumpScale = 0.005; pants.userData.fb = true; }
      var hairMat = getHairMat(hairHex);
      var shoeMat = pmat(opt.shoes || 0x1c2129, 0.44);
      var midsoleMat = pmat(0xf1efe9, 0.72);
      var scale = (opt.scale || 1) * (female ? 0.965 : 1);
      var build = opt.build || 1;

      var g = new THREE.Group();

      function mesh(parent, geo, mat, x, y, z, sx, sy, sz) {
        var m = new THREE.Mesh(geo, mat);
        m.position.set(x || 0, y || 0, z || 0);
        if (sx != null) m.scale.set(sx, sy == null ? sx : sy, sz == null ? sx : sz);
        parent.add(m);
        return m;
      }
      function ball(parent, mat, rx, ry, rz, x, y, z, seg) {
        var s = seg || 14;
        return mesh(parent, getSphGeo(1, s, Math.max(6, s - 4)), mat, x, y, z, rx, ry, rz);
      }
      function tube(parent, mat, rt, rb, h, x, y, z, seg) {
        return mesh(parent, getCylGeo(rt, rb, h, seg || 12), mat, x, y, z);
      }
      function cube(parent, mat, w, h, d, x, y, z) {
        return mesh(parent, getBoxGeo(w, h, d), mat, x, y, z);
      }

      // Upper-body pivot at waist for natural breathing & walking torso counter-twist!
      var upperBody = new THREE.Group();
      upperBody.position.set(0, 0.94, 0);
      g.add(upperBody);

      // --- Sculpted continuous torso or flowing pleated tunic ---
      var torsoGeo = (female && opt.tunic) ? torsoGeos.tunic : (female ? torsoGeos.female : torsoGeos.male);
      var torso = new THREE.Mesh(torsoGeo, shirt);
      torso.position.y = -0.94;
      torso.scale.set(build, 1, build);
      torso.castShadow = true;
      upperBody.add(torso);
      if (opt.jacket) { // kurtka — ko'ylak ustidagi alohida ochiq qavat
        var coat = new THREE.Mesh(female ? torsoGeos.jacketFemale : torsoGeos.jacketMale, getJacketMat(opt.shirt || 0x334155));
        coat.position.y = -0.94;
        coat.scale.set(build, 1, build);
        coat.castShadow = true;
        upperBody.add(coat);
      }

      // 3D Folded Shirt Collar hugging the neck seamlessly
      var collarMat = opt.cashier ? pmat(0xf8fafc, 0.72) : (opt.jacket ? pmat(0xf4f6f9, 0.76) : sleeveMatP);
      var collar = new THREE.Mesh(torsoGeos.collar, collarMat);
      collar.position.set(0, 0.506, 0.004);
      collar.scale.set(opt.jacket ? 1 : 1.06, opt.jacket ? 0.7 : 1, opt.jacket ? 0.98 : 1.02);
      upperBody.add(collar);

      // Natural anatomical neck & trapezius transition (no narrow stalk gap!)
      tube(upperBody, skin, 0.050, 0.062, 0.125, 0, 0.556, 0.006, 16);

      // Tos — ko'ylak etagi ostida (kamar ko'rinmaydi: ko'ylak shim ustidan tushgan)
      var pelvis = ball(g, pants, 0.158 * build, 0.106, 0.11 * build, 0, 0.935, 0, 14);
      pelvis.castShadow = true;
      var slimLegs = female && !!opt.tunic; // tunika ostida — tor shim

      // --- Sculpted Anatomical Legs + Trouser Cuff + Detailed Sneakers ---
      function buildLeg(side) {
        var hip = new THREE.Group();
        hip.position.set(side * 0.086 * build, 0.915, 0);
        g.add(hip);
        var thigh = new THREE.Mesh(limbGeos.thigh, pants);
        thigh.scale.set((slimLegs ? 1 : 1.07) * build, 1, (slimLegs ? 1 : 1.07) * build);
        thigh.castShadow = true;
        hip.add(thigh);

        var knee = new THREE.Group();
        knee.position.set(0, -0.435, 0);
        knee.rotation.y = -side * 0.05;
        hip.add(knee);
        var shin = new THREE.Mesh(slimLegs ? limbGeos.shin : limbGeos.trouserShin, pants);
        shin.scale.set(build, 1, build);
        shin.castShadow = true;
        knee.add(shin);
        if (slimLegs) tube(knee, pants, 0.045, 0.047, 0.030, 0, -0.406, 0, 14);

        // Detailed Sculpted Modern Sneaker / Loafer
        ball(knee, pmat(0x16191f, 0.85), 0.052, 0.010, 0.134, 0, -0.474, 0.048, 12);
        ball(knee, midsoleMat, 0.051, 0.015, 0.130, 0, -0.462, 0.046, 12);
        var upper = ball(knee, shoeMat, 0.047, 0.035, 0.118, 0, -0.440, 0.044, 14);
        upper.castShadow = true;
        ball(knee, shoeMat, 0.043, 0.038, 0.048, 0, -0.430, -0.028, 10);
        for (var li = 0; li < 3; li++) {
          cube(knee, midsoleMat, 0.034, 0.005, 0.008, 0, -0.415 - li * 0.007, 0.045 + li * 0.022);
        }
        return { hip: hip, knee: knee };
      }
      var L = buildLeg(-1), R = buildLeg(1);

      // --- Seamless Sculpted Arms (tucked into torso shoulder, zero robot ball-joint!) + 5-Finger Hands ---
      function buildArm(side) {
        var sh = new THREE.Group();
        // Tucked smoothly inside the natural shoulder contour
        var shX = side * (female ? 0.16 : 0.182) * build;
        var armK = build * (opt.jacket ? 1.12 : 1);
        sh.position.set(shX, 0.4, 0);
        sh.rotation.z = side * 0.085;
        upperBody.add(sh);
        // Yelka do'ngligi — yeng gavdadan choksiz chiqadi
        ball(upperBody, sleeveMatP, 0.058 * armK, 0.05, 0.064 * armK, shX * 0.99, 0.408, -0.004, 14);

        if (opt.longSleeves) {
          var upperLong = new THREE.Mesh(limbGeos.upperArm, sleeveMatP);
          upperLong.scale.set(armK, 1, armK);
          upperLong.castShadow = true;
          sh.add(upperLong);
        } else {
          // Short sleeve top + smooth skin lower upper-arm seamlessly meeting rounded elbow
          var upperShort = new THREE.Mesh(limbGeos.shortSleeve, sleeveMatP);
          upperShort.scale.set(build * 1.03, 1, build * 1.03);
          upperShort.castShadow = true;
          sh.add(upperShort);
          var bareUpper = new THREE.Mesh(limbGeos.upperArm, skin);
          bareUpper.scale.set(0.92 * build, 1, 0.92 * build);
          bareUpper.castShadow = true;
          sh.add(bareUpper);
        }

        var elbow = new THREE.Group();
        elbow.position.set(0, -0.278, 0);
        elbow.rotation.z = -side * 0.06; // bilak sal ichkariga — qo'l tayoqdek osilmaydi
        sh.add(elbow);
        var fMat = opt.longSleeves ? sleeveMatP : skin;
        var forearm = new THREE.Mesh(limbGeos.forearm, fMat);
        forearm.scale.set(opt.longSleeves ? armK : build, 1, opt.longSleeves ? armK : build);
        forearm.castShadow = true;
        elbow.add(forearm);
        if (opt.longSleeves) {
          // Crisp sleeve cuff
          tube(elbow, opt.cashier ? pmat(0xffffff, 0.68) : sleeveMatP, 0.033, 0.031, 0.026, 0, -0.236, 0, 14);
        }
        if (side === -1 && opt.watch) {
          tube(elbow, pmat(0x1f242c, 0.32), 0.031, 0.031, 0.016, 0, -0.238, 0, 12);
          cube(elbow, pmat(0xcbd5e1, 0.2), 0.020, 0.020, 0.008, 0, -0.238, 0.029);
        }

        var handGrp = new THREE.Group();
        handGrp.position.set(0, -0.258, 0.004);
        handGrp.rotation.y = side * 0.3;
        elbow.add(handGrp);
        var handK = female ? 0.9 : 1;
        var hand = new THREE.Mesh(npcHandGeo, skin);
        hand.scale.set(side * handK, handK, handK);
        handGrp.add(hand);

        // Optional Smartphone in right hand (shopper browsing TezSavdo app!)
        if (side === 1 && opt.phone) {
          var phBody = cube(handGrp, pmat(0x111827, 0.25), 0.010, 0.135, 0.068, -0.024, -0.058, 0.03);
          phBody.rotation.y = 0.28;
          phBody.rotation.z = 0.12;
          var phScr = new THREE.Mesh(getBoxGeo(0.003, 0.122, 0.058), phoneScreenMat);
          phScr.position.set(-0.005, 0, 0);
          phBody.add(phScr);
        }
        return { sh: sh, elbow: elbow };
      }
      var AL = buildArm(-1), AR = buildArm(1);

      // --- Sculpted Portrait-Textured 40x30 Head + Glossy Corneas + Blinking Eyelids ---
      var head = new THREE.Group();
      head.position.set(0, 0.598, 0.008);
      upperBody.add(head);

      var faceMat = getFaceMat(skinHex, opt.eyes || 0x4a2e1c, hairHex, female, !!opt.beard, child, !!opt.bald);
      var headMesh = new THREE.Mesh(sculptedHeadGeo, faceMat);
      headMesh.position.set(0, 0.068, 0);
      headMesh.castShadow = true;
      head.add(headMesh);

      // Glossy wet eye corneas + flush dynamic blinking eyelids
      var eyelids = [];
      [-1, 1].forEach(function (s) {
        var cornea = new THREE.Mesh(getSphGeo(0.0096, 10, 8), corneaMat);
        cornea.position.set(s * 0.0275, 0.074, 0.082);
        cornea.scale.set(1.04, 0.72, 0.48);
        head.add(cornea);

        var lid = new THREE.Mesh(getSphGeo(0.0110, 10, 8), skin);
        lid.position.set(s * 0.0275, 0.076, 0.0827);
        lid.scale.set(1.12, 0.004, 0.48);
        head.add(lid);
        eyelids.push(lid);
      });

      // Sculpted anatomical side ears (outer helix + subtle recessed inner ear, hidden under hijab)
      if (!opt.hijab) {
        [-1, 1].forEach(function (s) {
          var ear = new THREE.Group();
          ear.position.set(s * 0.085, 0.064, -0.006);
          ear.rotation.y = -s * 0.34;
          ear.rotation.z = s * 0.08;
          ball(ear, skin, 0.0085, 0.025, 0.015, 0, 0, 0, 10);
          ball(ear, pmat(0x9a6b52, 0.72), 0.0045, 0.014, 0.008, s * 0.003, -0.002, 0.002, 8);
          head.add(ear);
        });
      }

      // --- Sculpted Seamless Hair Shell / Draped Uzbek Silk Hijab (Ro'mol) / Cap ---
      if (opt.hijab) {
        var hCol = opt.hijabColor || 0x8a5a3e;
        var cloth = new THREE.MeshPhysicalMaterial({
          color: hCol,
          bumpMap: fabricBumpTex,
          bumpScale: 0.004,
          roughness: 0.70,
          metalness: 0.02,
          sheen: 0.65,
          sheenRoughness: 0.52
        });
        var hijabMesh = new THREE.Mesh(hairGeos.hijab, cloth);
        hijabMesh.castShadow = true;
        head.add(hijabMesh);
      } else if (!opt.bald) {
        if (female) {
          if (opt.bun) {
            var bunShell = new THREE.Mesh(hairGeos.femaleBunShell, hairMat);
            bunShell.castShadow = true;
            head.add(bunShell);
            ball(head, hairMat, 0.044, 0.042, 0.046, 0, 0.118, -0.104, 14);
            var tie = new THREE.Mesh(getTorGeo(0.032, 0.0055, 6, 14), pmat(0x0d7490, 0.5));
            tie.position.set(0, 0.116, -0.086);
            head.add(tie);
          } else {
            var longHair = new THREE.Mesh(hairGeos.femaleLong, hairMat);
            longHair.castShadow = true;
            head.add(longHair);
          }
        } else {
          var maleHair = new THREE.Mesh(hairGeos.maleShort, hairMat);
          if (opt.receding) maleHair.position.set(0, -0.003, -0.012);
          maleHair.castShadow = true;
          head.add(maleHair);
        }
      } else {
        ball(head, hairMat, 0.089, 0.044, 0.082, 0, 0.056, -0.038, 14);
      }

      if (opt.cap) {
        var capMat = pmat(opt.capColor || 0x1e293b, 0.72);
        ball(head, capMat, 0.095, 0.068, 0.104, 0, 0.128, -0.008, 16);
        var brim = ball(head, capMat, 0.074, 0.008, 0.052, 0, 0.127, 0.082, 12);
        brim.rotation.x = -0.05;
      }

      // Thin-Rim Modern Glasses with reflective lenses
      if (opt.glasses) {
        var frameMat = pmat(0x1f2329, 0.28);
        [-1, 1].forEach(function (s) {
          var ring = new THREE.Mesh(getTorGeo(0.0195, 0.0019, 6, 18), frameMat);
          ring.position.set(s * 0.031, 0.074, 0.094);
          head.add(ring);
          var lens = new THREE.Mesh(getCylGeo(0.0185, 0.0185, 0.002, 14), lensGlassMat);
          lens.rotation.x = Math.PI / 2;
          lens.position.set(s * 0.031, 0.074, 0.094);
          head.add(lens);
          cube(head, frameMat, 0.0026, 0.0028, 0.072, s * 0.056, 0.076, 0.056);
        });
        cube(head, frameMat, 0.016, 0.0024, 0.0026, 0, 0.075, 0.096);
      }
      if (child) head.scale.setScalar(1.12);

      // Cashier / Guard ID lanyard badge (sits cleanly on chest above checkout counter!)
      if (opt.badge) {
        cube(upperBody, pmat(0xf8fafc, 0.48), 0.066, 0.044, 0.006, 0.070, 0.315, 0.122 * build);
        cube(upperBody, pmat(0x3fc0d4, 0.42), 0.066, 0.011, 0.007, 0.070, 0.331, 0.123 * build);
        cube(upperBody, pmat(0x0b4f64, 0.48), 0.009, 0.145, 0.006, 0.070, 0.405, 0.114 * build);
      }

      // Detailed Leather Crossbody Bag positioned cleanly behind hip (zero arm/hip clipping!)
      if (opt.bag) {
        var bagMat = pmat(opt.bagColor || 0x3a2a22, 0.46);
        var bagGrp = new THREE.Group();
        bagGrp.position.set(0.195 * build, -0.025, -0.068);
        bagGrp.rotation.y = -0.35;
        bagGrp.rotation.z = -0.06;
        upperBody.add(bagGrp);
        cube(bagGrp, bagMat, 0.128, 0.165, 0.048, 0, 0, 0);
        cube(bagGrp, pmat(0x241a14, 0.50), 0.132, 0.038, 0.052, 0, 0.072, 0.002);
        cube(bagGrp, pmat(0xd4af37, 0.24), 0.022, 0.015, 0.008, 0, 0.052, 0.028);
        var strap = mesh(upperBody, getCylGeo(0.0065, 0.0065, 0.50, 8), pmat(0x241a14, 0.55), 0.120 * build, 0.23, -0.048);
        strap.rotation.z = 0.42;
      }

      // --- Xaridor savati: qiya devorli, ikki tutqichli, ichida polkadagi qadoqlar; qo'l yonda osilgan ---
      if (opt.basket) {
        var basket = new THREE.Group();
        basket.position.set(-0.325 * build, 0.41, 0.13);
        var shell = new THREE.Mesh(npcBasketGeo, npcBasketMat);
        shell.castShadow = true;
        basket.add(shell);
        cube(basket, npcBasketMat, 0.2, 0.008, 0.29, 0, -0.096, 0);
        [-0.011, 0.011].forEach(function (hx) {
          var arc = new THREE.Mesh(npcHandleGeo, pmat(0x1f2937, 0.48));
          arc.position.set(hx, 0.1, 0);
          arc.rotation.y = Math.PI / 2;
          basket.add(arc);
        });
        [["dairy", 0, -0.04, -0.09], ["snacks", 5, 0.03, 0.02], ["cans", 2, -0.03, 0.1]].forEach(function (it, ci) {
          var sku = SKUS[it[0]][it[1]];
          var pkg = new THREE.Mesh(STOCK_GEO[sku.type], skuMat(sku));
          pkg.scale.set(sku.w, sku.h, sku.d);
          pkg.position.set(it[2], -0.09, it[3]);
          pkg.rotation.y = 0.5 + ci * 1.1;
          basket.add(pkg);
        });
        AL.sh.rotation.z = -0.21;
        AL.sh.rotation.x = -0.18;
        AL.elbow.rotation.x = -0.1;
        g.add(basket);
      }

      // --- Realistic Chrome Shopping Trolley (NPC shopper — shared factory!) ---
      var npcWheels = null;
      if (opt.cart) {
        var npcCart = buildShoppingTrolley(false, personShadowMat);
        npcCart.rig.position.set(0, 0, 0.88);
        npcCart.rig.rotation.y = Math.PI;
        [
          [0xef4444, -0.11, 0.07, -0.10, 0.11, 0.15, 0.09],
          [0x0ea5e9,  0.07, 0.08, -0.06, 0.10, 0.17, 0.10],
          [0xf59e0b, -0.02, 0.06,  0.10, 0.12, 0.12, 0.08],
          [0x22c55e,  0.12, 0.07,  0.08, 0.09, 0.14, 0.09]
        ].forEach(function (item) {
          var box = new THREE.Mesh(getBoxGeo(item[4], item[5], item[6]), pmat(item[0], 0.48));
          box.position.set(item[1], item[2], item[3]);
          box.rotation.y = item[1] * 2.2;
          npcCart.itemsGroup.add(box);
        });
        AL.sh.rotation.x = -0.52;
        AR.sh.rotation.x = -0.52;
        AL.elbow.rotation.x = -0.22;
        AR.elbow.rotation.x = -0.22;
        g.add(npcCart.rig);
        npcWheels = npcCart.wheelGroups;
      }

      var shadow = new THREE.Mesh(new THREE.PlaneGeometry(0.66, 0.46), personShadowMat);
      shadow.rotation.x = -Math.PI / 2;
      shadow.position.set(0, 0.007, 0.02);
      g.add(shadow);

      g.scale.setScalar(scale);
      return {
        group: g,
        upperBody: upperBody,
        legL: L.hip, legR: R.hip, kneeL: L.knee, kneeR: R.knee,
        armL: AL.sh, armR: AR.sh, elbowL: AL.elbow, elbowR: AR.elbow,
        head: head,
        eyelids: eyelids,
        blinkTimer: 1.8 + Math.random() * 3.8,
        blinkProg: 0,
        wheels: npcWheels,
        shadow: shadow, basket: opt.basket ? basket : null, cartRig: opt.cart ? npcCart.rig : null, avatar: opt.av || null, av: null, legacyQueue: !!opt.queue, simPath: opt.simPath || null, simPos: opt.simPos || null,
        phase: opt.phase || Math.random() * 6.28, speed: opt.speed || 0.55,
        path: opt.path || null, idx: opt.idx || 1, moving: false, cashier: !!opt.cashier,
        holdsBasket: !!opt.basket, holdsCart: !!opt.cart, holdsPhone: !!opt.phone,
        stance: Math.sin((opt.phase || 0) * 5.3) > 0 ? 1 : -1 // qaysi oyoqqa tayanib turadi
      };
    }

    function addPerson(opt) {
      var p = makePerson(opt);
      p.group.position.set(opt.x || 0, opt.y || 0, opt.z || 0);
      if (opt.rotY != null) p.group.rotation.y = opt.rotY;
      scene.add(p.group);
      people.push(p);
      return p;
    }

    // Xaridorlar — yo'laklarda sekin yuradi, zamonaviy qatlamli kiyim/jaket/ro'mol/telefon/aravacha bilan
    addPerson({ av: "m07", simPath: [[-14, 13.62], [-1.6, 13.62]], x: -14, z: 13.62, path: [[-14, 13.62], [14, 13.62]], speed: 0.52,
      shirt: 0x3b5b7a, pants: 0x232a33, skin: 0xc99872, hair: 0x171310, jacket: true, longSleeves: true, watch: true, basket: true });
    addPerson({ av: "f09", simPath: [[-1.6, 10.42], [-14, 10.42]], x: 14, z: 10.42, path: [[14, 10.42], [-14, 10.42]], speed: 0.58,
      shirt: 0x7a2b2b, pants: 0x2b3440, skin: 0xd8ab86, hair: 0x2a1d14, female: true, bun: true, tunic: true, build: 0.94, bag: true, bagColor: 0x3b2a22, basket: true });
    addPerson({ av: "m06", simPath: [[-14, 7.42], [-1.6, 7.42]], x: -14, z: 7.42, path: [[-14, 7.42], [14, 7.42]], speed: 0.48,
      shirt: 0x2f5d4a, pants: 0x232a33, skin: 0xb87f58, hair: 0x171310, jacket: true, longSleeves: true, beard: true, cart: true });
    addPerson({ av: "m14", x: -17.55, z: 2.2, path: [[-17.55, 2.2], [-17.55, 12.2]], speed: 0.42,
      shirt: 0xb07a3c, pants: 0x2b3440, skin: 0xd8ab86, hair: 0x3a2a1e, glasses: true, watch: true, basket: true });
    addPerson({ av: "f07", x: 10, z: 3.62, path: [[10, 3.62], [-12, 3.62]], speed: 0.5,
      shirt: 0x4b3b6b, pants: 0x1f2a44, skin: 0xa96f4a, hair: 0x171310, female: true, jacket: true, longSleeves: true, build: 1.03, bag: true, bagColor: 0x5a2f38 });
    addPerson({ av: "f14", x: 2.85, z: 4.35, path: [[2.85, 4.1], [2.85, 4.85]], speed: 0.3,
      shirt: 0x284b63, pants: 0x3b3b3b, skin: 0xd8ab86, hair: 0x3a2a1e, female: true, tunic: true, build: 0.96, bag: true, bagColor: 0x2f3a2c, scale: 0.93, basket: true });
    addPerson({ av: "m20", simPath: [[-1.6, 6.95], [-8.6, 6.95]], x: 8.6, z: 6.95, path: [[8.6, 6.95], [-8.6, 6.95]], speed: 0.4,
      shirt: 0x525a66, pants: 0x232a33, skin: 0xc99872, hair: 0x2a1d14, jacket: true, longSleeves: true, glasses: true, cart: true });
    addPerson({ av: "f06", simPath: [[-11.4, 9.85], [-1.6, 9.85]], x: -11.4, z: 9.85, path: [[-11.4, 9.85], [11.4, 9.85]], speed: 0.36,
      shirt: 0x8a4b5c, pants: 0x2b3440, skin: 0xd8ab86, hair: 0x171310, female: true, tunic: true, longSleeves: true, hijab: true, hijabColor: 0x6b4a3a });

    // Polka oldida to'xtab tanlayotgan xaridorlar (savatcha / telefon / aravacha bilan)
    addPerson({ av: "f01", x: -6.0, z: 13.1, rotY: Math.PI, shirt: 0x8a4b5c, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x171310, female: true, tunic: true, longSleeves: true, hijab: true, hijabColor: 0x7a4a5c, basket: true, phone: true, phase: 1.2 });
    addPerson({ av: "m02", simPos: [-10.5, 13.15], x: 10.5, z: 13.15, rotY: Math.PI, shirt: 0x284b63, pants: 0x2b3440,
      skin: 0xc99872, hair: 0x171310, jacket: true, longSleeves: true, cart: true, phase: 2.4 });
    addPerson({ av: "m15", x: 1.9, z: 10.55, rotY: Math.PI, shirt: 0x4a4f57, pants: 0x3b3b3b,
      skin: 0xd8ab86, hair: 0x9aa0a3, glasses: true, receding: true, jacket: true, longSleeves: true, build: 1.12, basket: true, phase: 0.7 });
    addPerson({ av: "f05", x: 2.7, z: 10.7, rotY: Math.PI, shirt: 0x7a3b5c, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, phone: true, bag: true, phase: 3.1 });
    addPerson({ av: "kid", x: -7.2, z: 13.45, rotY: Math.PI, shirt: 0xb07a3c, pants: 0x232a33,
      skin: 0xd8ab86, hair: 0x171310, scale: 0.58, child: true, phase: 1.9 });
    addPerson({ av: "m11", x: -18.6, z: 6.45, rotY: -Math.PI / 2, shirt: 0x334155, pants: 0x1f2a44,
      skin: 0xb87f58, hair: 0x2a1d14, beard: true, watch: true, basket: true, phase: 2.2 });
    addPerson({ av: "m08", x: 18.7, z: 10.4, rotY: Math.PI / 2, shirt: 0x1f4e79, pants: 0x232a33,
      skin: 0xa96f4a, hair: 0x171310, beard: true, phone: true, phase: 0.4 });
    addPerson({ av: "f15", x: 17.55, z: 5.0, path: [[17.55, 5.0], [17.55, 13.0]], speed: 0.44,
      shirt: 0x8a6a3b, pants: 0x2b3440, skin: 0xc99872, hair: 0x171310, watch: true, basket: true });

    // Kirish eshigidagi qo'riqchi
    addPerson({ av: "sec", x: -4.6, z: FRONT_Z - 1.15, rotY: Math.PI, shirt: 0x1e293b, pants: 0x0f172a,
      skin: 0xb87f58, hair: 0x171310, badge: true, longSleeves: true, watch: true, phase: 0.5 });

    // Kassa navbati: to'layotgan xaridor kassirga, kutayotganlar chiqishga qaragan
    addPerson({ queue: true, x: LANE_XS[1] - 0.98, z: LANE_Z + 0.95, rotY: Math.PI / 2, shirt: 0x8a4b5c, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, tunic: true, bag: true, phase: 1.2 });
    addPerson({ queue: true, x: LANE_XS[1] - 1.3, z: LANE_Z - 0.25, rotY: 0.3, shirt: 0x374151, pants: 0x334155,
      skin: 0xc99872, hair: 0x171310, beard: true, jacket: true, longSleeves: true, basket: true, phase: 2.5 });
    addPerson({ queue: true, x: LANE_XS[1] - 1.42, z: LANE_Z - 1.15, rotY: 0.05, shirt: 0x2f5d4a, pants: 0x3b3b3b,
      skin: 0xd8ab86, hair: 0x171310, female: true, tunic: true, longSleeves: true, hijab: true, hijabColor: 0x5a6b4a, phone: true, phase: 4.1 });
    addPerson({ queue: true, x: LANE_XS[0] - 0.98, z: LANE_Z + 0.9, rotY: Math.PI / 2, shirt: 0x3b5b7a, pants: 0x232a33,
      skin: 0xc99872, hair: 0x171310, watch: true, phase: 3.4 });
    addPerson({ queue: true, x: LANE_XS[2] - 1.22, z: LANE_Z - 0.55, rotY: 1.1, shirt: 0x2f5d4a, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, bag: true, basket: true, phase: 0.9 });

    // Kassirlar — TezSavdo uniforma, beyjik; o'rindiqda, xaridor yo'lagiga qarab o'tiradi
    addPerson({ av: "c08", x: LANE_XS[1] + 0.93, z: LANE_Z + 0.45, rotY: -Math.PI / 2, cashier: true, shirt: 0x0d7490, pants: 0x1f2937,
      skin: 0xc99872, hair: 0x171310, badge: true, longSleeves: true, phase: 0.3 });
    addPerson({ av: "c15", x: LANE_XS[0] + 0.93, z: LANE_Z + 0.45, rotY: -Math.PI / 2, cashier: true, shirt: 0x0d7490, pants: 0x1f2937,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, bun: true, badge: true, longSleeves: true, phase: 1.6 });
    addPerson({ av: "c14", x: LANE_XS[2] + 0.93, z: LANE_Z + 0.45, rotY: -Math.PI / 2, cashier: true, shirt: 0x0d7490, pants: 0x1f2937,
      skin: 0xb87f58, hair: 0x171310, badge: true, glasses: true, beard: true, longSleeves: true, phase: 3.2 });

    // -------------------------------------------------------------------------
    // TAYYOR 3D ODAMLAR — foto-skan qilingan modellar (Microsoft Rocketbox, MIT litsenziyasi;
    // fayllar static/landing/people/, manba va litsenziya o'sha yerdagi LICENSE.txt da).
    // Skelet + harakat kliplari faqat `three` yadrosi bilan o'qiladi (alohida yuklagich yo'q).
    // Protsedura odam zaxira bo'lib qoladi: telefonda (liteGpu) va fayllar yuklanguncha / yuklanmasa.
    // -------------------------------------------------------------------------
    var PEOPLE_URL = "/static/landing/people/";
    var AVATAR_BASE = { c15: "f15", c08: "m08", c14: "m14" }; // kassir: o'sha model, ko'ylagi brend rangida
    var SHOPPERS = ["m02", "m06", "m07", "m11", "m15", "m20", "f01", "f05", "f06", "f07", "f09", "f14"];
    var PLAYER_AVATAR = "f15"; // o'yinchi qahramoni — foto-skan model (uchinchi shaxs kamera uchun)
    var baseCache = {};
    var texCache = {};
    var avatarData = {};
    var animClips = null;
    var Y_AXIS = new THREE.Vector3(0, 1, 0);

    // Fayl: [JSON uzunligi u32][JSON][ikkilik qism]; JSON.o[kalit] = [siljish, elementlar soni]
    // Bitta fayl uzilib qolsa hamma odam protsedura bo'lib qolmasin — bir marta qayta uriniladi
    function twice(load) { return load().catch(load); }
    function readPack(url) {
      return twice(function () {
        return dmFetchBuf(url);
      }).then(function (buf) {
        var n = new DataView(buf).getUint32(0, true);
        var meta = JSON.parse(new TextDecoder().decode(new Uint8Array(buf, 4, n)));
        meta.part = function (key, Type) {
          var o = meta.o[key], start = 4 + n + o[0];
          return new Type(buf.slice(start, start + o[1] * Type.BYTES_PER_ELEMENT));
        };
        return meta;
      });
    }

    function avatarTex(file) {
      return texCache[file] || (texCache[file] = twice(function () {
        return dmLoadImg(PEOPLE_URL + file);
      }).then(function (img) {
        var t = new THREE.Texture(img);
        t.flipY = false;
        t.colorSpace = THREE.SRGBColorSpace;
        t.anisotropy = maxAniso;
        t.needsUpdate = true;
        return t;
      }));
    }

    function loadBase(base) {
      return baseCache[base] || (baseCache[base] = readPack(PEOPLE_URL + base + ".bin").then(function (m) {
        var geo = new THREE.BufferGeometry(), kinds = {};
        geo.setAttribute("position", new THREE.BufferAttribute(m.part("pos", Float32Array), 3));
        geo.setAttribute("normal", new THREE.BufferAttribute(m.part("nrm", Int8Array), 3, true));
        geo.setAttribute("uv", new THREE.BufferAttribute(m.part("uv", Uint16Array), 2, true));
        geo.setAttribute("skinIndex", new THREE.BufferAttribute(m.part("ji", Uint8Array), 4));
        geo.setAttribute("skinWeight", new THREE.BufferAttribute(m.part("jw", Uint8Array), 4, true));
        geo.setIndex(new THREE.BufferAttribute(m.part("idx", Uint16Array), 1));
        m.groups.forEach(function (gr) { geo.addGroup(gr[0], gr[1], gr[2]); kinds[gr[2]] = true; });
        return { meta: m, geo: geo, kinds: kinds };
      }));
    }

    function loadAvatar(id) {
      var base = AVATAR_BASE[id] || id;
      return loadBase(base).then(function (b) {
        // 0 — kiyim va qo'l, 1 — bosh, 2 — soch / qosh / kiprik kartalari (hamma modelda emas), 3 — qo'riqchi jihozlari
        var files = [id + "_b.webp", base + "_h.webp", b.kinds[2] ? base + "_o.webp" : "", b.kinds[3] ? base + "_e.webp" : ""];
        return Promise.all(files.map(function (f) { return f && avatarTex(f); })).then(function (tex) {
          // Hammasi teri belgisi bilan: mayda burmalarda burchak soyasi yaqindan dog' bo'lib ko'rinadi
          function part(i, rough, extra) {
            var o = { map: tex[i], roughness: rough, metalness: 0 };
            for (var k in extra || {}) o[k] = extra[k];
            return markSkin(new THREE.MeshStandardMaterial(o));
          }
          var mats = [part(0, 0.8), part(1, 0.6)];
          mats[2] = tex[2] ? part(2, 0.66, { alphaTest: 0.42, side: THREE.DoubleSide }) : mats[0];
          if (tex[3]) mats[3] = part(3, 0.6);
          avatarData[id] = { id: id, sex: base.charAt(0) === "f" ? "f" : "m", meta: b.meta, geo: b.geo, mats: mats, clips: {} };
        });
      });
    }

    function loadAnims() {
      return readPack(PEOPLE_URL + "anims.bin").then(function (m) {
        var out = {}, nb = m.bones.length;
        Object.keys(m.clips).forEach(function (name) {
          var c = m.clips[name], q = m.part(name + ".q", Int16Array), times = new Float32Array(c.n + 1), tracks = [];
          for (var f = 0; f <= c.n; f++) times[f] = f / c.fps;
          for (var b = 0; b < nb; b++) {
            // oxirgi kalit = birinchi kadr: klip uzluksiz aylanadi
            var vals = new Float32Array((c.n + 1) * 4), same = true;
            for (var f2 = 0; f2 <= c.n; f2++) {
              for (var k = 0; k < 4; k++) {
                var v = q[((f2 % c.n) * nb + b) * 4 + k];
                vals[f2 * 4 + k] = v / 32767;
                if (v !== q[b * 4 + k]) same = false;
              }
            }
            tracks.push(same
              ? new THREE.QuaternionKeyframeTrack(m.bones[b] + ".quaternion", [0], [vals[0], vals[1], vals[2], vals[3]])
              : new THREE.QuaternionKeyframeTrack(m.bones[b] + ".quaternion", times, vals));
          }
          out[name] = { tracks: tracks, times: times, pos: m.part(name + ".p", Float32Array), n: c.n, dur: c.n / c.fps, leg: c.leg, speed: c.speed };
        });
        animClips = out;
      });
    }

    // Klip hamma modelga umumiy (suyak nomlari bir xil); faqat tos balandligi oyoq uzunligiga moslanadi
    function clipFor(av, name) {
      if (av.clips[name]) return av.clips[name];
      var c = animClips[name], s = av.meta.leg / c.leg, pos = new Float32Array((c.n + 1) * 3);
      for (var f = 0; f <= c.n; f++) for (var k = 0; k < 3; k++) pos[f * 3 + k] = c.pos[(f % c.n) * 3 + k] * s;
      var clip = new THREE.AnimationClip(name, c.dur, c.tracks.concat([new THREE.VectorKeyframeTrack("Root.position", c.times, pos)]));
      clip.userData = { speed: c.speed * s };
      return (av.clips[name] = clip);
    }

    function buildRig(av) {
      var m = av.meta, bones = [], byName = {}, i;
      for (i = 0; i < m.bones.length; i++) {
        var b = m.bones[i], bone = new THREE.Bone();
        bone.name = b[0];
        bone.position.set(b[2], b[3], b[4]);
        bone.quaternion.set(b[5], b[6], b[7], b[8]);
        bones.push(bone);
        byName[b[0]] = bone;
      }
      var rig = new THREE.Group();
      for (i = 0; i < m.bones.length; i++) (m.bones[i][1] < 0 ? rig : bones[m.bones[i][1]]).add(bones[i]);
      rig.updateMatrixWorld(true); // tinch holat = bog'lash holati: teskari matritsalar shundan olinadi
      var mesh = new THREE.SkinnedMesh(av.geo, av.mats);
      mesh.castShadow = true;
      mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, m.top * 0.5, 0), m.top * 0.8);
      rig.add(mesh);
      mesh.bind(new THREE.Skeleton(bones.slice(0, m.nj)), new THREE.Matrix4());
      // Mikser o'zgarmagan qiymatni qayta yozmaydi — qo'shimcha burilish (egilish, IK) har kadr shu nusxadan tiklanadi
      var fix = ["Spine1", "Head", "L_UpperArm", "L_Forearm", "R_UpperArm", "R_Forearm"].map(function (n) {
        return { bone: byName[n], q: new THREE.Quaternion(), on: false };
      });
      return { src: av, rig: rig, mesh: mesh, bones: byName, mixer: new THREE.AnimationMixer(rig), actions: {}, cur: null, curName: "", fix: fix };
    }

    function playClip(p, name, fade) {
      var a = p.av, full = a.src.sex + "_" + name;
      if (a.curName === full) return a.cur;
      var act = a.actions[full] || (a.actions[full] = a.mixer.clipAction(clipFor(a.src, full)));
      act.reset().play();
      if (a.cur) a.cur.crossFadeTo(act, fade == null ? 0.4 : fade, false);
      else act.time = (p.phase || 0) * 1.7 % act.getClip().duration; // bir xil klipdagi odamlar bir maromda qimirlamasin
      a.cur = act;
      a.curName = full;
      return act;
    }

    function mkIk() { return { t: new THREE.Vector3(), loc: new THREE.Vector3(), w: 0, goal: 0, fresh: true }; }
    function avatarState(p) {
      p.ikL = mkIk();
      p.ikR = mkIk();
      p.lean = p.nod = p.leanCur = p.nodCur = 0;
      p.pole = p.cashier ? [1, 0.1, -0.4] : [0.55, -1, -0.45];
      return p;
    }

    // Protsedura odamni tayyor modelga almashtiradi (savat, aravacha va oyoq ostidagi soya qoladi)
    function adoptAvatar(p, id) {
      var keep = [p.shadow, p.basket, p.cartRig];
      p.group.children.slice().forEach(function (c) { if (keep.indexOf(c) < 0) p.group.remove(c); });
      p.group.scale.setScalar(1);
      p.group.position.y = 0;
      avatarState(p);
      p.av = buildRig(avatarData[id]);
      p.group.add(p.av.rig);
      p.speed *= 1.55; // protsedura odam juda sekin yurardi — tayyor qadam klipi tabiiy tezlikda
      if (p.cartRig) p.cartRig.position.z = 0.74;
      if (p.holdsPhone) {
        var phone = new THREE.Mesh(getBoxGeo(0.142, 0.008, 0.068), pmat(0x0b1220, 0.24));
        var screen = new THREE.Mesh(new THREE.PlaneGeometry(0.128, 0.058), phoneScreenMat);
        screen.rotation.x = -Math.PI / 2;
        screen.position.y = 0.0046;
        phone.add(screen);
        phone.position.set(0.1, 0.035, 0);
        p.av.bones.R_Hand.add(phone);
      }
    }

    // ---- Qo'shimcha burilishlar: suyak dunyo fazosida buriladi ----
    var GRIP = new THREE.Vector3(0.085, 0.04, 0); // kaft o'rtasi, bilak suyagi fazosida
    var ikS = new THREE.Vector3(), ikE = new THREE.Vector3(), ikH = new THREE.Vector3(), ikT = new THREE.Vector3();
    var ikD = new THREE.Vector3(), ikP = new THREE.Vector3(), ikV = new THREE.Vector3();
    var ikQ = new THREE.Quaternion(), ikQp = new THREE.Quaternion(), ikQb = new THREE.Quaternion();

    function turnBone(bone, qWorld) {
      bone.parent.getWorldQuaternion(ikQp);
      bone.getWorldQuaternion(ikQb);
      bone.quaternion.copy(ikQp.invert().multiply(ikQb.premultiply(qWorld)));
    }
    // Odamning o'ng-chap o'qi atrofida: musbat — oldinga egiladi
    function tilt(p, f, angle) {
      f.q.copy(f.bone.quaternion);
      f.on = true;
      ikV.set(1, 0, 0).applyAxisAngle(Y_AXIS, p.group.rotation.y);
      turnBone(f.bone, ikQ.setFromAxisAngle(ikV, angle));
    }
    // Ikki suyakli qo'l: yelka → tirsak → kaft; tirsak `p.pole` tomonga bukiladi. Kaft o'rtasi nishonga boradi.
    function armIK(p, side, target, w) {
      var a = p.av, fi = side === "L" ? 2 : 4, fu = a.fix[fi], ff = a.fix[fi + 1];
      var up = fu.bone, fo = ff.bone, ha = a.bones[side + "_Hand"];
      fu.q.copy(up.quaternion); fu.on = true;
      ff.q.copy(fo.quaternion); ff.on = true;
      up.updateWorldMatrix(true, true);
      ikS.setFromMatrixPosition(up.matrixWorld);
      ikE.setFromMatrixPosition(fo.matrixWorld);
      ikH.copy(GRIP).applyMatrix4(ha.matrixWorld);
      var la = ikS.distanceTo(ikE), lb = ikE.distanceTo(ikH);
      ikD.subVectors(target, ikS);
      var d = Math.max(Math.abs(la - lb) + 0.02, Math.min(ikD.length(), (la + lb) * 0.985));
      ikD.normalize();
      ikP.set((side === "L" ? 1 : -1) * p.pole[0], p.pole[1], p.pole[2]).applyAxisAngle(Y_AXIS, p.group.rotation.y);
      ikP.addScaledVector(ikD, -ikP.dot(ikD)).normalize();
      var x = (la * la - lb * lb + d * d) / (2 * d), h = Math.sqrt(Math.max(0, la * la - x * x));
      ikV.copy(ikS).addScaledVector(ikD, x).addScaledVector(ikP, h); // yangi tirsak
      ikT.copy(ikS).addScaledVector(ikD, d);                          // qo'l yetadigan nuqta
      turnBone(up, ikQ.setFromUnitVectors(ikE.sub(ikS).normalize(), ikP.copy(ikV).sub(ikS).normalize()));
      up.updateWorldMatrix(false, true);
      ikE.setFromMatrixPosition(fo.matrixWorld);
      ikH.copy(GRIP).applyMatrix4(ha.matrixWorld);
      turnBone(fo, ikQ.setFromUnitVectors(ikH.sub(ikE).normalize(), ikT.sub(ikE).normalize()));
      if (w < 0.999) {
        ikQ.copy(up.quaternion); up.quaternion.copy(fu.q).slerp(ikQ, w);
        ikQ.copy(fo.quaternion); fo.quaternion.copy(ff.q).slerp(ikQ, w);
      }
      up.updateWorldMatrix(false, true);
    }
    // Nishon odamning o'z fazosida silliqlanadi: yurganda qo'l ortda qolmaydi, nishon almashsa sakramaydi
    function solveArm(p, side, ik, k) {
      ik.w += (ik.goal - ik.w) * k;
      if (ik.w < 0.01) { ik.fresh = true; return; }
      p.group.worldToLocal(ikT.copy(ik.t));
      if (ik.fresh) ik.loc.copy(ikT); else ik.loc.lerp(ikT, Math.min(1, k * 1.5));
      ik.fresh = false;
      armIK(p, side, p.group.localToWorld(ik.t.copy(ik.loc)), ik.w);
    }

    function localPt(p, x, y, z, out) {
      return out.set(x, y, z).applyAxisAngle(Y_AXIS, p.group.rotation.y).add(p.group.position);
    }
    function gripPt(p, side, out) {
      return out.copy(GRIP).applyMatrix4(p.av.bones[side + "_Hand"].matrixWorld);
    }
    function reach(p, side, target) {
      var ik = side === "L" ? p.ikL : p.ikR;
      ik.t.copy(target);
      ik.goal = 1;
    }

    var BASKET_SIDE = [0.36, 0.8, 0.06], BASKET_UP = [0.3, 1.2, 0.2];
    var avTmp = new THREE.Vector3();
    function updateAvatar(p, dt) {
      var a = p.av, k = 1 - Math.exp(-10 * dt), i;
      if (p.yawGoal != null) {
        var dy = Math.atan2(Math.sin(p.yawGoal - p.group.rotation.y), Math.cos(p.yawGoal - p.group.rotation.y));
        p.group.rotation.y += Math.max(-4.6 * dt, Math.min(4.6 * dt, dy));
      }
      var act = playClip(p, p.cashier ? "sit" : p.moving ? (p.speed >= 1.05 ? "walk" : "slow") : (p.idleClip || (p.holdsPhone ? "phone" : "idle")));
      act.timeScale = p.moving ? Math.max(0.55, Math.min(p.isPlayer ? 2.2 : 1.5, p.speed / act.getClip().userData.speed)) : 1;
      for (i = 0; i < a.fix.length; i++) if (a.fix[i].on) { a.fix[i].bone.quaternion.copy(a.fix[i].q); a.fix[i].on = false; }
      a.mixer.update(dt);
      p.group.updateWorldMatrix(true, false);

      p.leanCur += (p.lean - p.leanCur) * k;
      p.nodCur += (p.nod - p.nodCur) * k;
      if (Math.abs(p.leanCur) > 0.004) tilt(p, a.fix[0], p.leanCur);
      if (Math.abs(p.nodCur) > 0.004) tilt(p, a.fix[1], p.nodCur);

      var basket = p.basket || p.agentBasket;
      if (p.isPlayer && p.onReach) { // o'yinchi: savat / aravacha / qo'ldagi tovar nishonlari
        p.onReach(p, basket);
      } else if (p.holdsCart) { // ikkala qo'l aravacha tutqichida
        reach(p, "L", localPt(p, 0.17, 0.975, 0.29, avTmp));
        reach(p, "R", localPt(p, -0.17, 0.975, 0.29, avTmp));
      } else if (basket && basket.visible && p.carry !== false) { // savat chap qo'lda
        var at = p.basketAt || BASKET_SIDE;
        reach(p, "L", localPt(p, at[0], at[1], at[2], avTmp));
      }
      solveArm(p, "L", p.ikL, k);
      solveArm(p, "R", p.ikR, k);
      if (basket && basket.visible) { // savat tutqichi kaftda
        a.bones.L_Hand.updateWorldMatrix(true, false);
        p.group.worldToLocal(gripPt(p, "L", avTmp));
        basket.position.set(avTmp.x, avTmp.y - 0.27, avTmp.z);
        basket.rotation.set(0, 0, 0);
      }
    }

    // -------------------------------------------------------------------------
    // JONLI KASSA SAVDOSI (faqat tayyor modellar bilan): xaridor kiradi → savat oladi → polkadan tanlaydi →
    // navbat → tovarlarni lentaga qo'yadi → kassir skanerdan o'tkazib, to'shama tomonga surib yuboradi →
    // xaridor paketga soladi, karta bilan to'laydi → paketni olib, savatni joyiga qaytaradi va eshikdan chiqadi.
    // Hech narsa backendga yozilmaydi. Kassa o'lchamlari yo'lak koordinatasida: lx — lenta bo'ylab (chiqishga
    // qarab), lz — xaridor tomonga. Qo'l yetadigan masofa ~0,62 m — nuqtalarni o'zgartirsang shuni tekshir.
    // -------------------------------------------------------------------------
    var agents = [];
    var simLanes = [];
    var simOn = false;
    var simDoorOpen = 0;
    var simDt = 0.016;
    var CUST_LZ = 0.86, PAY_LZ = 0.8, BELT_LX = -0.74, PAY_LX = 0.72, STOP_LX = -0.06, BAG_LX = 0.6, BAG_LZ = 0.36;
    var DOOR_OUT = FRONT_Z + 0.36;
    var SHELF_SPOTS = [[4.4, 9.92], [6.3, 9.92], [10.6, 9.92], [12.9, 9.92], [3.3, 6.92], [5.5, 6.92], [7.2, 6.92], [11.4, 6.92]];
    var MAT_SLOTS = [[0.74, 0.1], [0.86, 0.1], [0.98, 0.1], [0.8, -0.03], [0.92, -0.03], [1.04, -0.03]];
    var BASKET_SLOTS = [[-0.04, -0.09, -0.1], [0.03, -0.09, 0.02], [-0.03, -0.09, 0.11], [0.045, -0.09, -0.07], [0, -0.02, 0.05]];
    var tA = new THREE.Vector3(), tB = new THREE.Vector3();

    function lanePt(L, lx, y, lz, out) { return out.set(L.x - lz, y, LANE_Z + lx); }
    function smooth(t) { t = Math.max(0, Math.min(1, t)); return t * t * (3 - 2 * t); }
    function bump(t) { return t <= 0 || t >= 1 ? 0 : Math.sin(Math.PI * t); }
    function saleItem(sku) {
      var m = new THREE.Mesh(STOCK_GEO[sku.type], skuMat(sku));
      m.scale.set(sku.w, sku.h, sku.d);
      m.castShadow = true;
      return m;
    }
    function skuPrice(sku) { // narx tovar nomidan — har safar bir xil
      var h = 7;
      for (var i = 0; i < sku.id.length; i++) h = (h * 31 + sku.id.charCodeAt(i)) % 997;
      return 6000 + (h % 38) * 1000;
    }

    // Paket: oq, brend tasmali, ikki tutqichli
    var bagMat = new THREE.MeshStandardMaterial({ color: 0xf3f2ee, roughness: 0.5 });
    var bagBodyGeo = new THREE.BoxGeometry(0.24, 0.25, 0.12);
    bagBodyGeo.translate(0, 0.125, 0);
    var bagLoopGeo = new THREE.TorusGeometry(0.05, 0.006, 6, 12, Math.PI);
    function makeBag() {
      var g = new THREE.Group();
      var body = new THREE.Mesh(bagBodyGeo, bagMat);
      body.castShadow = true;
      g.add(body);
      var stripe = new THREE.Mesh(getBoxGeo(0.244, 0.05, 0.124), tealMat);
      stripe.position.y = 0.13;
      g.add(stripe);
      [-0.03, 0.03].forEach(function (z) {
        var loop = new THREE.Mesh(bagLoopGeo, bagMat);
        loop.position.set(0, 0.25, z);
        g.add(loop);
      });
      g.visible = false;
      scene.add(g);
      return g;
    }
    function makeAgentBasket() {
      var b = new THREE.Group();
      var shell = new THREE.Mesh(npcBasketGeo, npcBasketMat);
      shell.castShadow = true;
      b.add(shell);
      var bottom = new THREE.Mesh(getBoxGeo(0.2, 0.008, 0.29), npcBasketMat);
      bottom.position.y = -0.096;
      b.add(bottom);
      [-0.011, 0.011].forEach(function (hx) {
        var arc = new THREE.Mesh(npcHandleGeo, pmat(0x1f2937, 0.48));
        arc.position.set(hx, 0.1, 0);
        arc.rotation.y = Math.PI / 2;
        b.add(arc);
      });
      b.visible = false;
      return b;
    }

    function makeAgent(i) {
      var g = new THREE.Group();
      var shadow = new THREE.Mesh(new THREE.PlaneGeometry(0.66, 0.46), personShadowMat);
      shadow.rotation.x = -Math.PI / 2;
      shadow.position.set(0, 0.007, 0.02);
      g.add(shadow);
      var basket = makeAgentBasket();
      g.add(basket);
      g.visible = false;
      scene.add(g);
      var card = new THREE.Mesh(getBoxGeo(0.086, 0.002, 0.054), tealMat);
      card.visible = false;
      scene.add(card);
      var p = avatarState({ group: g, av: null, moving: false, speed: 1.1 + (i % 4) * 0.06, phase: i * 1.37, yawGoal: null, cashier: false, agentBasket: basket });
      return { i: i, p: p, st: "out", t: 0, wait: 0, route: null, ri: 0, then: "", L: null, avId: "", buy: [], inBasket: [], have: 0, put: 0,
        packed: 0, took: -1, held: null, pack: null, u0: null, spot: null, bag: makeBag(), bagAt: null, card: card, blockT: 0, pushT: 0 };
    }

    // Yangi xaridor: boshqa model, yangi xaridlar ro'yxati
    function newShopper(ag) {
      var used = agents.map(function (a) { return a.avId; });
      // Faqat yuklangan modellar orasidan tanlaymiz (bolalar bosqichida yuklanmaganlar hali yo'q);
      // hammasi kelgach — avvalgidek 12 xaridor to'plami.
      var pool = SHOPPERS.filter(function (id) { return avatarData[id] && used.indexOf(id) < 0; });
      if (!pool.length) pool = SHOPPERS.filter(function (id) { return avatarData[id]; });
      var p = ag.p, cats = Object.keys(SKUS);
      ag.avId = pool[Math.floor(Math.random() * pool.length)];
      if (p.av) {
        p.group.remove(p.av.rig);
        p.av.mesh.skeleton.dispose();
      }
      p.av = buildRig(avatarData[ag.avId]);
      p.group.add(p.av.rig);
      p.ikL.w = p.ikR.w = p.leanCur = p.nodCur = 0;
      ag.inBasket.forEach(function (m) { p.agentBasket.remove(m); });
      ag.buy = [];
      ag.inBasket = [];
      for (var k = 0, n = 3 + Math.floor(Math.random() * 3); k < n; k++) {
        var list = SKUS[cats[Math.floor(Math.random() * cats.length)]], sku = list[Math.floor(Math.random() * list.length)];
        var m = saleItem(sku);
        m.position.set(BASKET_SLOTS[k][0], BASKET_SLOTS[k][1], BASKET_SLOTS[k][2]);
        m.rotation.y = k * 1.1;
        m.castShadow = false;
        p.agentBasket.add(m);
        ag.buy.push(sku);
        ag.inBasket.push(m);
      }
      ag.have = ag.put = ag.packed = 0;
      ag.took = -1;
      ag.held = ag.pack = ag.u0 = ag.L = ag.bagAt = null;
      ag.bag.visible = ag.card.visible = false;
      ag.bag.scale.set(1, 0.72, 1);
      showBasket(ag);
    }
    function showBasket(ag) {
      for (var k = 0; k < ag.inBasket.length; k++) ag.inBasket[k].visible = k >= ag.put && k < ag.have;
    }

    function agentGo(ag, pts, then) {
      ag.route = pts;
      ag.ri = 0;
      ag.then = then;
      ag.st = "go";
    }
    // Oldida o'yinchi yoki boshqa xaridor tursa kutadi; 2 soniyadan keyin yonidan o'tib ketadi (tiqilib qolmasin)
    function blocked(ag, ux, uz) {
      if (ag.pushT > 0) { ag.pushT -= simDt; return false; }
      var g = ag.p.group.position;
      function near(x, z) {
        var ex = x - g.x, ez = z - g.z, d2 = ex * ex + ez * ez;
        return d2 < 0.4 && d2 > 1e-4 && ex * ux + ez * uz > 0.8 * Math.sqrt(d2);
      }
      var hit = near(player.x, player.z);
      for (var i = 0; i < agents.length && !hit; i++) {
        var o = agents[i].p.group;
        hit = agents[i] !== ag && o.visible && near(o.position.x, o.position.z);
      }
      if (!hit) { ag.blockT = 0; return false; }
      if ((ag.blockT += simDt) < 2) return true;
      ag.blockT = 0;
      ag.pushT = 1.5;
      return false;
    }
    function stepTo(ag, x, z, dt) { // true — yetib keldi
      var p = ag.p, pos = p.group.position, dx = x - pos.x, dz = z - pos.z, d = Math.hypot(dx, dz);
      if (d < 0.05) { p.moving = false; return true; }
      if (blocked(ag, dx / d, dz / d)) { p.moving = false; return false; }
      var step = Math.min(d, p.speed * dt);
      pos.x += dx / d * step;
      pos.z += dz / d * step;
      p.yawGoal = Math.atan2(dx, dz);
      p.moving = true;
      return false;
    }

    function laneLoad(L) { return L.queue.length + (L.belt ? 1 : 0) + (L.pay ? 1 : 0); }
    function pickLane() {
      var best = null;
      simLanes.forEach(function (L) {
        if (!best || laneLoad(L) < laneLoad(best) || laneLoad(L) === laneLoad(best) && Math.random() < 0.4) best = L;
      });
      return laneLoad(best) < 3 ? best : null;
    }
    function joinLane(ag, L, from) {
      ag.L = L;
      L.queue.push(ag);
      agentGo(ag, from.concat([[L.x - CUST_LZ, 12.85]]), "queue");
    }
    function enterStore(ag) { // ko'chadan, chap tomondagi oyna ortidan kelib, eshikdan kiradi
      newShopper(ag);
      var p = ag.p;
      p.group.position.set(-4.2, 0, DOOR_OUT);
      p.group.rotation.y = Math.PI / 2;
      p.group.visible = true;
      agentGo(ag, [[0.9, DOOR_OUT], [0.9, 16.4], [BASKET_STACK[0] - 0.82, BASKET_STACK[1]]], "basket");
    }
    function toShelf(ag) {
      var taken = agents.map(function (a) { return a.spot; });
      var free = SHELF_SPOTS.filter(function (s) { return taken.indexOf(s) < 0; });
      ag.spot = free[Math.floor(Math.random() * free.length)];
      ag.wait = 4 + Math.random() * 8;
      agentGo(ag, [[0.3, 12.85], [0.3, ag.spot[1]], ag.spot], "browse");
    }

    function updateAgent(ag, dt) {
      var p = ag.p, L = ag.L, g = p.group, t = (ag.t += dt), u, it, i;
      p.lean = p.nod = 0;
      p.ikL.goal = p.ikR.goal = 0;
      p.carry = true;
      p.basketAt = null;
      p.idleClip = "idle";
      switch (ag.st) {
        case "out":
          if (t > ag.wait) enterStore(ag);
          break;
        case "go":
          if (stepTo(ag, ag.route[ag.ri][0], ag.route[ag.ri][1], dt) && ++ag.ri >= ag.route.length) { ag.st = ag.then; ag.t = 0; }
          break;
        case "basket": // savatlar ustunidan savat oladi
          p.yawGoal = Math.PI / 2;
          p.lean = 0.55 * bump(t / 1.3);
          if (t < 0.8) { p.carry = false; reach(p, "L", tA.set(BASKET_STACK[0] - 0.38, 0.76, BASKET_STACK[1] - 0.05)); }
          if (t > 0.62) p.agentBasket.visible = true;
          if (t > 1.4) toShelf(ag);
          break;
        case "browse": { // polka oldida: har ~2 soniyada bitta tovarni savatga soladi
          p.yawGoal = Math.PI;
          p.idleClip = "look";
          var cyc = t % 2.2, n = Math.floor(t / 2.2);
          if (ag.have < ag.buy.length && cyc > 0.9 && cyc < 1.9) {
            reach(p, "R", tA.set(g.position.x - 0.16 + (n % 3) * 0.1, 1.0 + (n % 3) * 0.22, g.position.z - 0.5));
            p.lean = 0.14 * bump(cyc - 0.9);
            if (cyc > 1.45 && ag.took !== n) {
              ag.took = n;
              ag.have = Math.min(ag.buy.length, ag.have + (ag.have ? 1 : 2));
              showBasket(ag);
            }
          }
          if (t > ag.wait && ag.have >= ag.buy.length) {
            var L2 = pickLane();
            if (L2) {
              joinLane(ag, L2, [[8.9, ag.spot[1]], [8.9, 12.85]]);
              ag.spot = null;
            }
          }
          break;
        }
        case "queue": { // navbat: lenta oldi bo'shasa oldinga o'tadi
          var idx = L.queue.indexOf(ag);
          p.idleClip = "wait";
          if (idx === 0 && !L.belt) {
            L.belt = ag;
            L.queue.shift();
            agentGo(ag, [[L.x - CUST_LZ, LANE_Z + BELT_LX]], "unload");
          } else if (stepTo(ag, L.x - CUST_LZ, LANE_Z - 1.72 - idx * 0.64, dt)) p.yawGoal = 0;
          break;
        }
        case "unload": // savatni lenta chetiga tirab, tovarlarni bittalab lentaga qo'yadi
          p.yawGoal = Math.PI / 2;
          p.nod = 0.22;
          p.basketAt = BASKET_UP;
          if (ag.put >= ag.buy.length && !ag.held) {
            if (!L.pay) {
              L.pay = ag;
              L.belt = null;
              agentGo(ag, [[L.x - PAY_LZ, LANE_Z + PAY_LX]], "await");
            }
            break;
          }
          if (ag.u0 == null) {
            if (t < 0.5 || !beltRoom(L)) break;
            ag.u0 = t;
          }
          u = t - ag.u0;
          p.lean = 0.34 * smooth((u - 0.3) / 0.4) * (1 - smooth((u - 1.0) / 0.3));
          localPt(p, 0.2, 1.12, 0.26, tA);
          if (u < 0.42) reach(p, "R", tA);
          else if (u < 1.02) {
            if (!ag.held) ag.held = takeFromBasket(ag);
            reach(p, "R", tA.lerp(lanePt(L, BELT_LX + 0.04, 0.95 + ag.held.sku.h, 0.2, tB), smooth((u - 0.42) / 0.5)));
          } else if (ag.held) {
            ag.held.st = "belt";
            ag.held.holder = null;
            ag.held.lx = BELT_LX + 0.04;
            ag.held = null;
          }
          if (u > 1.3) ag.u0 = null;
          break;
        case "await": // kassir o'tkazgan tovarlarni paketga soladi; hammasi bo'lgach — to'lov
          p.yawGoal = Math.PI / 2;
          p.idleClip = "wait";
          p.nod = 0.12;
          if (L.sale !== ag) break;
          if (!ag.pack) {
            for (i = 0; i < L.items.length && !ag.pack; i++) if (L.items[i].st === "mat") ag.pack = L.items[i];
            if (!ag.pack) {
              if (L.done && ag.packed >= ag.buy.length) { ag.st = "pay"; ag.t = 0; }
              break;
            }
            ag.u0 = t;
            ag.pack.pick = ag.pack.mesh.position.clone().setY(ag.pack.mesh.position.y + ag.pack.sku.h + 0.02);
          }
          it = ag.pack;
          u = t - ag.u0;
          p.nod = 0.3;
          p.lean = 0.5 * smooth(u / 0.35) * (1 - 0.55 * smooth((u - 0.5) / 0.4));
          if (u < 0.45) reach(p, "R", it.pick);
          else if (u < 1.0) {
            if (it.st === "mat") { it.st = "hand"; it.holder = p; it.side = "R"; }
            tB.copy(ag.bag.position).setY(ag.bag.position.y + 0.2 + it.sku.h);
            reach(p, "R", tA.copy(it.pick).lerp(tB, smooth((u - 0.45) / 0.42)));
          } else {
            scene.remove(it.mesh);
            L.items.splice(L.items.indexOf(it), 1);
            ag.pack = null;
            ag.packed++;
            ag.bag.scale.y = 0.72 + 0.28 * ag.packed / ag.buy.length;
          }
          break;
        case "pay": // kartani terminalga tutadi
          p.yawGoal = Math.PI / 2;
          p.nod = 0.3;
          p.lean = 0.12;
          ag.card.visible = t < 2.0;
          if (t < 2.0) reach(p, "R", lanePt(L, 1.02, 1.21, 0.47, tA));
          if (t > 1.2 && !L.paid) { L.paid = true; drawLaneScreens(L); }
          if (t > 2.4) { ag.st = "take"; ag.t = 0; }
          break;
        case "take": // paketni tutqichidan oladi
          p.yawGoal = Math.PI / 2;
          p.lean = 0.3 * bump(t / 0.9);
          reach(p, "R", tA.copy(ag.bag.position).setY(ag.bag.position.y + 0.3 * ag.bag.scale.y));
          if (t > 0.5) ag.bagAt = p;
          if (t > 0.8) {
            L.pay = L.sale = null;
            L.done = L.paid = false;
            L.clearT = 1.4;
            ag.L = null;
            agentGo(ag, [[L.x - CUST_LZ, 17.75], [L.x - 1.2, 18.6], [4.0, 18.6], [BASKET_STACK[0], BASKET_STACK[1] + 0.67]], "return");
          }
          break;
        case "return": // bo'sh savatni ustunga qaytaradi
          p.yawGoal = Math.PI;
          p.lean = 0.55 * bump(t / 1.2);
          if (t < 0.75) { p.carry = false; reach(p, "L", tA.set(BASKET_STACK[0] - 0.22, 0.76, BASKET_STACK[1] + 0.14)); }
          if (t > 0.55) p.agentBasket.visible = false;
          if (t > 1.25) agentGo(ag, [[3.3, 17.6], [1.9, FRONT_Z - 1.2], [1.9, DOOR_OUT], [4.2, DOOR_OUT]], "gone");
          break;
        case "gone":
          g.visible = ag.bag.visible = false;
          ag.avId = "";
          ag.st = "out";
          ag.t = 0;
          ag.wait = 1 + Math.random() * 14; // har xil vaqtda qaytadi — xaridorlar to'da bo'lib yurmasin
          break;
      }
    }

    function beltRoom(L) {
      for (var i = 0; i < L.items.length; i++) if (L.items[i].st === "belt" && L.items[i].lx < BELT_LX + 0.27) return false;
      return true;
    }
    function takeFromBasket(ag) {
      var sku = ag.buy[ag.put++], it = { mesh: saleItem(sku), sku: sku, owner: ag, st: "hand", holder: ag.p, side: "R", lx: 0, rot: Math.random() * 3 };
      gripPt(ag.p, "R", it.mesh.position).y -= sku.h;
      scene.add(it.mesh);
      ag.L.items.push(it);
      showBasket(ag);
      return it;
    }

    // Har kassaning o'z ekrani: savdo ketayotganda — shu xaridorning cheki; bo'sh paytda yoki o'yinchi shu kassa
    // oldida turganda — umumiy ekran (o'yinchi savati, `updatePosDisplay`)
    function drawLaneScreens(L) {
      var c = L.posC.getContext("2d"), cu = L.cuC.getContext("2d"), txt = UI_TEXT[getLang()];
      if (!L.sale || L.mine) {
        c.drawImage(posScreenCanvas, 0, 0);
        cu.drawImage(custCanvas, 0, 0);
      } else {
        c.fillStyle = "#0b141a";
        c.fillRect(0, 0, 512, 320);
        c.fillStyle = "#0d7490";
        c.fillRect(0, 0, 512, 54);
        c.fillStyle = "#ffffff";
        c.font = "700 22px system-ui, sans-serif";
        c.fillText(txt.posScreenTitle + " · #0" + (L.i + 1), 20, 35);
        c.fillStyle = "#4ade80";
        c.font = "700 16px monospace";
        c.fillText(L.paid ? "E-POS · OK" : "SYNC · E-POS", 390, 34, 112);
        c.font = "600 19px system-ui, sans-serif";
        L.lines.slice(-4).forEach(function (r, k) {
          c.fillStyle = "#cbd5e1";
          c.fillText(r.name, 24, 90 + k * 30, 330);
          c.fillStyle = "#ffffff";
          c.textAlign = "right";
          c.fillText(fmtMoney(r.price), 488, 90 + k * 30);
          c.textAlign = "left";
        });
        c.fillStyle = "#172630";
        c.fillRect(20, 212, 472, 90);
        c.fillStyle = L.paid ? "#4ade80" : "#3fc0d4";
        c.font = "700 18px system-ui, sans-serif";
        c.fillText(txt.posTotal + " · " + L.lines.length, 32, 240);
        c.fillStyle = "#ffffff";
        c.font = "700 40px monospace";
        c.fillText(fmtMoney(L.total) + " " + txt.uzs, 32, 286);

        cu.fillStyle = "#0b141a";
        cu.fillRect(0, 0, 256, 128);
        cu.fillStyle = L.paid ? "#15803d" : "#0d7490";
        cu.fillRect(0, 0, 256, 26);
        cu.fillStyle = "#ffffff";
        cu.font = "700 14px system-ui, sans-serif";
        cu.fillText("TEZSAVDO · KASSA " + (L.i + 1), 12, 18);
        cu.fillStyle = "#94a3b8";
        cu.font = "600 13px system-ui, sans-serif";
        cu.fillText(txt.posTotal, 12, 50);
        cu.fillStyle = L.paid ? "#4ade80" : "#3fc0d4";
        cu.font = "700 30px monospace";
        cu.fillText(fmtMoney(L.total), 12, 86);
      }
      L.posT.needsUpdate = true;
      L.cuT.needsUpdate = true;
    }

    function updateLane(L, dt) {
      var c = L.cashier, i, it, front = null, limit = STOP_LX;
      // Lenta: tovarlar chiqish tomonga suriladi, uchidagi plitada to'xtaydi; yo'lda kassir tomoniga yaqinlashadi
      for (i = 0; i < L.items.length; i++) {
        it = L.items[i];
        if (it.st === "slide") { // kassir surib yuborgan tovar to'shamadagi joyiga sirpanadi
          it.u += dt / 0.5;
          it.mesh.position.lerpVectors(it.from, lanePt(L, MAT_SLOTS[it.slot][0], 0.922, MAT_SLOTS[it.slot][1], tA), smooth(it.u));
          if (it.u >= 1) it.st = "mat";
        }
        if (it.st !== "belt") continue;
        if (!front) front = it;
        it.lx = Math.max(it.lx, Math.min(it.lx + 0.34 * dt, limit));
        limit = it.lx - 0.21;
        lanePt(L, it.lx, 0.931, 0.2 - 0.46 * smooth((it.lx - BELT_LX) / (STOP_LX - BELT_LX)), it.mesh.position);
        it.mesh.rotation.set(0, it.rot, 0);
      }
      var ready = front && front.lx >= STOP_LX - 0.012;
      if (!L.sale && ready) { // yangi xaridorning savdosi: bo'sh paket, yangi chek
        L.sale = front.owner;
        L.lines = [];
        L.total = L.scanned = 0;
        L.sale.bagAt = L;
        L.sale.bag.visible = true;
        drawLaneScreens(L);
      }
      if (L.sale && !L.done && L.scanned >= L.sale.buy.length) { L.done = true; drawLaneScreens(L); }
      if (!L.sale && L.clearT > 0 && (L.clearT -= dt) <= 0) drawLaneScreens(L);
      var mine = Math.abs(player.x - (L.x - CUST_LZ)) < 0.9 && Math.abs(player.z - (LANE_Z + 0.2)) < 1.9;
      if (mine !== L.mine) { L.mine = mine; drawLaneScreens(L); }
      // Chek qog'ozi: to'lovdan keyin chiqadi, xaridor ketgach yig'iladi
      if (L.receipt && (L.paid || L.rcpt)) {
        L.rcpt = L.paid || L.receipt.scale.y > 0.03;
        L.receipt.scale.y += ((L.paid ? 1 : 0.01) - L.receipt.scale.y) * (1 - Math.exp(-6 * dt));
        L.receipt.position.y = 0.98 + L.receipt.scale.y * 0.11;
      }

      c.lean = 0;
      c.nod = L.sale ? 0.14 : 0.04;
      c.ikL.goal = c.ikR.goal = 0;
      L.ct += dt;
      it = L.cur;
      var hy = it ? it.sku.h + 0.02 : 0, over = Math.max(1.16, 0.98 + hy);
      switch (L.cs) {
        case "idle":
          if (L.sale && ready && front.owner === L.sale) { L.cur = front; L.cs = "grab"; L.ct = 0; }
          break;
        case "grab": // o'ng qo'l lenta uchidagi tovarga cho'ziladi
          c.lean = 0.32 * smooth(L.ct / 0.32);
          reach(c, "R", tA.copy(it.mesh.position).setY(0.931 + hy));
          if (L.ct > 0.45) { it.st = "hand"; it.holder = c; it.side = "R"; L.cs = "scan"; L.ct = 0; }
          break;
        case "scan": // skaner oynasi ustidan o'tkazadi
          c.lean = 0.32 - 0.08 * smooth(L.ct / 0.5);
          reach(c, "R", lanePt(L, STOP_LX, 0.931 + hy, -0.26, tA).lerp(lanePt(L, 0.3, over, -0.1, tB), smooth(L.ct / 0.5)));
          if (L.ct > 0.66) {
            L.lines.push({ name: it.sku.spec.word + (it.sku.spec.sub ? " " + it.sku.spec.sub : ""), price: skuPrice(it.sku) });
            L.total += skuPrice(it.sku);
            drawLaneScreens(L);
            L.cs = "put";
            L.ct = 0;
          }
          break;
        case "put": // skanerdan nariga qo'yib, to'shama tomonga surib yuboradi (qolgan yo'lni tovar o'zi sirpanadi)
          c.lean = 0.24;
          reach(c, "R", lanePt(L, 0.3, over, -0.1, tA).lerp(lanePt(L, 0.5, 0.925 + hy, -0.14, tB), smooth(L.ct / 0.36)));
          if (L.ct > 0.44) {
            it.st = "slide";
            it.holder = null;
            it.u = 0;
            it.slot = L.scanned++;
            it.from = it.mesh.position.clone().setY(0.922);
            L.cur = null;
            L.cs = "idle";
          }
          break;
      }
    }

    var simTmp = new THREE.Vector3();
    function followHand(obj, p, side, drop, dt) {
      gripPt(p, side, simTmp);
      simTmp.y -= drop;
      obj.position.lerp(simTmp, 1 - Math.exp(-26 * dt));
    }
    function updateSim(dt) {
      var i, k, ag, L, it, open = 0;
      simDt = dt;
      for (i = 0; i < simLanes.length; i++) updateLane(simLanes[i], dt);
      for (i = 0; i < agents.length; i++) {
        ag = agents[i];
        updateAgent(ag, dt);
        if (!ag.p.group.visible) continue;
        updateAvatar(ag.p, dt);
        if (Math.abs(ag.p.group.position.x - 1.3) < 1.9 && Math.abs(ag.p.group.position.z - FRONT_Z) < 1.5) open = 1;
      }
      // Qo'ldagi narsalar (tovar, paket, karta) — skeletlar yangilangandan keyin
      for (i = 0; i < simLanes.length; i++) {
        L = simLanes[i];
        for (k = 0; k < L.items.length; k++) {
          it = L.items[k];
          if (it.holder) followHand(it.mesh, it.holder, it.side, it.sku.h, dt);
        }
      }
      for (i = 0; i < agents.length; i++) {
        ag = agents[i];
        if (ag.card.visible) {
          gripPt(ag.p, "R", ag.card.position);
          ag.card.rotation.y = ag.p.group.rotation.y;
        }
        if (ag.bagAt === ag.p) {
          followHand(ag.bag, ag.p, "R", 0.3 * ag.bag.scale.y, dt);
          ag.bag.rotation.y = ag.p.group.rotation.y + Math.PI / 2;
        } else if (ag.bagAt) { // kassada, xaridor tomonda turadi
          lanePt(ag.bagAt, BAG_LX, 0.9195, BAG_LZ, ag.bag.position);
          ag.bag.rotation.y = Math.PI / 2;
        }
      }
      // Suriladigan eshik holati `tick` da yig'iladi (o'yinchi ham, xaridorlar ham ochadi)
      simDoorOpen = open;
    }

    function startSim() {
      var i;
      simOn = true;
      beltStatic.forEach(function (m) { m.visible = false; });
      people.forEach(function (p) { // xaridorlar yuradigan yo'laklar bo'shatiladi
        if (p.simPath) {
          p.path = p.simPath;
          p.idx = 1;
          p.group.position.set(p.simPath[0][0], 0, p.simPath[0][1]);
        }
        if (p.simPos) p.group.position.set(p.simPos[0], 0, p.simPos[1]);
      });
      LANE_XS.forEach(function (lx, li) {
        var L = { i: li, x: lx, cashier: null, queue: [], belt: null, pay: null, sale: null, items: [], lines: [], total: 0, scanned: 0,
          done: false, paid: false, mine: false, cs: "idle", ct: 0, cur: null, clearT: 0, rcpt: false,
          receipt: laneGroups[li].getObjectByName("pos-receipt"), posC: document.createElement("canvas"), cuC: document.createElement("canvas") };
        L.posC.width = 512; L.posC.height = 320;
        L.cuC.width = 256; L.cuC.height = 128;
        L.posT = new THREE.CanvasTexture(L.posC);
        L.cuT = new THREE.CanvasTexture(L.cuC);
        [L.posT, L.cuT].forEach(function (t) { t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = maxAniso; });
        var posM = posScreenMat.clone(), cuM = null;
        posM.map = posM.emissiveMap = L.posT;
        laneGroups[li].traverse(function (o) {
          if (o.material === posScreenMat) o.material = posM;
          else if (o.material && o.material.map === custTex) {
            if (!cuM) { cuM = o.material.clone(); cuM.map = cuM.emissiveMap = L.cuT; }
            o.material = cuM;
          }
        });
        // «Keyingi xaridor» ajratgichi lenta ustidan yon to'siqqa olinadi — tovarlar yo'lini to'smasin
        var div = laneGroups[li].getObjectByName("lane-divider");
        if (div) { div.position.set(-0.98, 0.972, -0.32); div.rotation.y = Math.PI / 2; }
        people.forEach(function (p) { if (p.cashier && Math.abs(p.group.position.x - lx - 0.93) < 0.5) L.cashier = p; });
        simLanes.push(L);
        drawLaneScreens(L);
      });
      for (i = 0; i < 9; i++) agents.push(makeAgent(i));
      // Do'kon ochilganda savdo allaqachon ketayotgan bo'lsin
      var seed = [["belt", 0], ["belt", 1], ["mouth", 1], ["lane", 2], ["browse", 0], ["browse", 5], ["browse", 2], ["out", 0], ["out", 0]];
      seed.forEach(function (s, k) {
        var ag = agents[k], p = ag.p, L = simLanes[s[1]];
        ag.wait = 0.5 + (k - 7) * 6;
        if (s[0] === "out") return;
        newShopper(ag);
        p.group.visible = true;
        p.agentBasket.visible = true;
        if (s[0] === "browse") {
          ag.spot = SHELF_SPOTS[s[1]];
          ag.wait = (k - 4) * 6;
          p.group.position.set(ag.spot[0], 0, ag.spot[1]);
          p.group.rotation.y = Math.PI;
          ag.st = "browse";
          return;
        }
        ag.have = ag.buy.length;
        showBasket(ag);
        ag.L = L;
        if (s[0] === "belt") {
          L.belt = ag;
          p.group.position.set(L.x - CUST_LZ, 0, LANE_Z + BELT_LX);
          p.group.rotation.y = Math.PI / 2;
          ag.st = "unload";
        } else if (s[0] === "mouth") {
          L.queue.push(ag);
          p.group.position.set(L.x - CUST_LZ, 0, LANE_Z - 1.72);
          ag.st = "queue";
        } else {
          p.group.position.set(8.9, 0, 11.6);
          joinLane(ag, L, [[8.9, 12.85]]);
        }
      });
    }

    // Bosqichma-bosqich: animatsiya kelgach, har bir model tayyor bo'lishi bilan o'z odami
    // protsedura tanasidan haqiqiy foto-skan avatariga almashadi (yakuniy sifat bir xil —
    // hamma 20 model va 12 xaridor yuklanadi, faqat eng ko'rinadiganlari birinchi keladi).
    var PEOPLE_MIN_SIM_SHOPPERS = 8; // jonli kassa savdosi uchun kamida 8 xaridor modeli
    var peopleAnimsReady = false;
    var peoplePendingApply = [];
    var peopleSimStarted = false;
    var shopperAvatarsReady = 0;
    function applyPersonAvatar(id) {
      for (var pi = 0; pi < people.length; pi++) {
        var pp = people[pi];
        if (pp.avatar === id && !pp.av) adoptAvatar(pp, id);
      }
      if (id === PLAYER_AVATAR && typeof playerRig !== "undefined" && playerRig && !playerRig.av) {
        adoptAvatar(playerRig, PLAYER_AVATAR);
        playerRig.proc = null;
        playerRig.basket = null;
      }
    }
    function peopleTryStartSim() {
      if (peopleSimStarted || !peopleAnimsReady || shopperAvatarsReady < PEOPLE_MIN_SIM_SHOPPERS) return;
      peopleSimStarted = true;
      for (var i = people.length - 1; i >= 0; i--) { // qotib turgan navbat o'rniga jonli xaridorlar keladi
        if (!people[i].legacyQueue) continue;
        scene.remove(people[i].group);
        people.splice(i, 1);
      }
      startSim();
    }
    function peopleAvatarLoaded(id) {
      if (SHOPPERS.indexOf(id) >= 0) shopperAvatarsReady++;
      if (peopleAnimsReady) applyPersonAvatar(id);
      else peoplePendingApply.push(id);
      peopleTryStartSim();
    }
    function startPeopleLoading() {
      var need = SHOPPERS.slice();
      people.forEach(function (p) { if (p.avatar && need.indexOf(p.avatar) < 0) need.push(p.avatar); });
      if (need.indexOf(PLAYER_AVATAR) < 0) need.push(PLAYER_AVATAR);
      var order = [];
      DM_AVATAR_PRIORITY.forEach(function (id) {
        if (need.indexOf(id) >= 0 && order.indexOf(id) < 0) order.push(id);
      });
      need.forEach(function (id) { if (order.indexOf(id) < 0) order.push(id); });
      loadAnims().then(function () {
        peopleAnimsReady = true;
        var pending = peoplePendingApply.slice();
        peoplePendingApply.length = 0;
        pending.forEach(function (id) { applyPersonAvatar(id); });
        peopleTryStartSim();
      }).catch(function () {});
      var qi = 0, active = 0;
      function pump() {
        while (active < 3 && qi < order.length) {
          (function (id) {
            active++;
            loadAvatar(id).then(function () {
              peopleAvatarLoaded(id);
              active--;
              pump();
            }, function () {
              active--;
              pump(); // bitta model kelmasa qolganlari davom etadi, protsedura qoladi
            });
          })(order[qi++]);
        }
      }
      pump();
    }
    if (!liteGpu) {
      startPeopleLoading();
    }

    function updateStorePeople(dt) {
      for (var i = 0; i < people.length; i++) {
        var p = people[i];
        // Natural periodic eye blinking (140ms crisp blink every 2.8-5.6s)
        if (p.eyelids && p.eyelids.length) {
          if (p.blinkProg > 0) {
            p.blinkProg += dt * 7.2;
            var lidScaleY = p.blinkProg >= 1 ? 0.02 : (0.02 + Math.sin(p.blinkProg * Math.PI) * 0.78);
            if (p.blinkProg >= 1) {
              p.blinkProg = 0;
              p.blinkTimer = 2.8 + Math.random() * 3.2;
            }
            p.eyelids[0].scale.y = lidScaleY;
            p.eyelids[1].scale.y = lidScaleY;
          } else {
            p.blinkTimer -= dt;
            if (p.blinkTimer <= 0) p.blinkProg = 0.001;
          }
        }

        if (p.path && p.path.length > 1) {
          var target = p.path[p.idx];
          var dx = target[0] - p.group.position.x;
          var dz = target[1] - p.group.position.z;
          var d = Math.hypot(dx, dz);
          if (d < 0.18) {
            p.idx = (p.idx + 1) % p.path.length;
            p.moving = false;
            p.pauseT = 1.0 + Math.random() * 2.2;
          } else if (p.pauseT > 0) {
            p.pauseT -= dt;
            p.phase += dt * 1.05;
            p.moving = false;
            p.head.rotation.y = Math.sin(p.phase * 0.45) * 0.24;
          } else {
            var step = Math.min(d, p.speed * dt);
            p.group.position.x += dx / d * step;
            p.group.position.z += dz / d * step;
            p.yawGoal = Math.atan2(dx, dz);
            if (!p.av) p.group.rotation.y = p.yawGoal;
            p.phase += dt * (4.6 + p.speed * 3.2);
            p.moving = true;
            if (p.wheels) {
              var npcRoll = step / 0.06;
              for (var nwi = 0; nwi < p.wheels.length; nwi++) {
                p.wheels[nwi].rotation.x += npcRoll;
              }
            }
          }
        } else {
          p.phase += dt * 1.1;
          p.moving = false;
        }
        if (p.av) { updateAvatar(p, dt); continue; }
        var sw = Math.sin(p.phase);
        if (p.cashier) {
          p.armL.rotation.x = -0.18 + sw * 0.03;
          p.elbowL.rotation.x = -0.38;
          p.armR.rotation.x = -0.62 + Math.sin(p.phase * 1.1) * 0.16;
          p.elbowR.rotation.x = -1.02 + Math.sin(p.phase * 1.1 + 0.8) * 0.18;
          p.head.rotation.y = Math.sin(p.phase * 0.5) * 0.18;
          p.head.rotation.x = 0.06 + Math.sin(p.phase * 0.8) * 0.03;
          p.upperBody.rotation.y = Math.sin(p.phase * 0.55) * 0.06;
          p.upperBody.rotation.z = 0;
          // O'rindiqda: son oldinga, boldir pastga
          p.legL.rotation.x = p.legR.rotation.x = -1.46;
          p.kneeL.rotation.x = p.kneeR.rotation.x = 1.42;
          p.group.position.y = -0.34;
        } else if (p.moving) {
          p.legL.rotation.x = sw * 0.48;
          p.legR.rotation.x = -sw * 0.48;
          p.kneeL.rotation.x = Math.max(0, -sw) * 0.82;
          p.kneeR.rotation.x = Math.max(0, sw) * 0.82;
          // Natural upper-body counter-twist & gentle stride hip sway
          p.upperBody.rotation.y = p.holdsCart ? 0 : -sw * 0.065;
          p.upperBody.rotation.z = sw * 0.022;
          if (p.holdsCart) {
            p.armL.rotation.x = -0.52 + sw * 0.02;
            p.armR.rotation.x = -0.52 - sw * 0.02;
            p.elbowL.rotation.x = -0.22;
            p.elbowR.rotation.x = -0.22;
          } else if (p.holdsBasket) {
            p.armL.rotation.x = -0.18 + sw * 0.03;
            p.elbowL.rotation.x = -0.1;
            p.armR.rotation.x = sw * 0.32;
            p.elbowR.rotation.x = -0.18 - Math.max(0, sw) * 0.2;
          } else {
            p.armL.rotation.x = -sw * 0.38;
            p.armR.rotation.x = sw * 0.38;
            p.elbowL.rotation.x = -0.18 - Math.max(0, sw) * 0.16;
            p.elbowR.rotation.x = -0.18 - Math.max(0, -sw) * 0.16;
          }
          p.head.rotation.y = Math.sin(p.phase * 0.25) * 0.08;
          p.head.rotation.x = 0.02;
          p.group.position.y = Math.abs(sw) * 0.018;
        } else {
          // Bo'shashgan turish: og'irlik bir oyoqda, ikkinchisi sal oldinda va tizzasi bukilgan
          var free = p.stance > 0 ? p.legL : p.legR, freeKnee = p.stance > 0 ? p.kneeL : p.kneeR;
          var firm = p.stance > 0 ? p.legR : p.legL, firmKnee = p.stance > 0 ? p.kneeR : p.kneeL;
          free.rotation.x += (-0.12 - free.rotation.x) * 0.1;
          freeKnee.rotation.x += (0.22 - freeKnee.rotation.x) * 0.1;
          firm.rotation.x *= 0.9;
          firmKnee.rotation.x *= 0.9;
          p.upperBody.rotation.y = Math.sin(p.phase * 0.35) * 0.03;
          p.upperBody.rotation.z = p.stance * 0.02 + Math.sin(p.phase * 0.45) * 0.014;
          p.upperBody.scale.y = 1 + Math.sin(p.phase * 1.4) * 0.005;
          if (p.holdsCart) {
            p.armL.rotation.x = -0.52;
            p.armR.rotation.x = -0.52;
            p.elbowL.rotation.x = -0.22;
            p.elbowR.rotation.x = -0.22;
          } else if (p.holdsPhone) {
            // Shopper reading shopping list / TezSavdo Mijoz app on smartphone!
            p.armR.rotation.x = -0.54 + Math.sin(p.phase * 0.6) * 0.03;
            p.elbowR.rotation.x = -0.92;
            p.head.rotation.x = 0.22;
            if (p.holdsBasket) {
              p.armL.rotation.x = -0.18 + Math.sin(p.phase) * 0.015;
              p.elbowL.rotation.x = -0.1;
            } else {
              p.armL.rotation.x = 0.04;
              p.elbowL.rotation.x = -0.16;
            }
          } else if (p.holdsBasket) {
            p.armL.rotation.x = -0.18 + Math.sin(p.phase) * 0.015;
            p.elbowL.rotation.x = -0.1;
            p.armR.rotation.x = -0.22 + Math.sin(p.phase * 0.55) * 0.14; // gently reaching/browsing shelf
            p.elbowR.rotation.x = -0.35;
          } else {
            p.armL.rotation.x = 0.03 + Math.sin(p.phase * 0.5) * 0.02;
            p.armR.rotation.x = 0.03 - Math.sin(p.phase * 0.5) * 0.02;
            p.elbowL.rotation.x = -0.15;
            p.elbowR.rotation.x = -0.15;
          }
          p.group.position.y = Math.sin(p.phase) * 0.0025;
          p.head.rotation.y = Math.sin(p.phase * 0.42) * 0.18;
          if (!p.holdsPhone) p.head.rotation.x = 0.02 + Math.sin(p.phase * 0.3) * 0.04;
        }
        if (p.group.position.y > 0.04) p.group.position.y = 0.04;
      }
    }

    // -------------------------------------------------------------------------
    // FIRST-PERSON CARRIED SHOPPING BASKET + HELD-PRODUCT INSPECTION RIG
    // (Attached to `camera` so you physically carry the basket everywhere!)
    // -------------------------------------------------------------------------
    var carriedRig = new THREE.Group();
    var basketRestPos = new THREE.Vector3(-0.32, -0.5, -0.7);
    carriedRig.position.copy(basketRestPos);
    carriedRig.rotation.set(0.3, 0.26, -0.04);
    camera.add(carriedRig);

    var basketShell = new THREE.Group();
    carriedRig.add(basketShell);

    var basketPlasticMat = new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.42, metalness: 0.05 });
    var basketRimMat = new THREE.MeshStandardMaterial({ color: 0x0a5f77, roughness: 0.36, metalness: 0.08 });
    // Devorlari teshik-teshik plastik: shaffoflik xaritasi (oq — plastik, qora — tirqish)
    var slotCanvas = document.createElement("canvas");
    slotCanvas.width = 32;
    slotCanvas.height = 64;
    (function drawSlots() {
      var sc2 = slotCanvas.getContext("2d");
      sc2.fillStyle = "#ffffff";
      sc2.fillRect(0, 0, 32, 64);
      sc2.fillStyle = "#000000";
      [[9, 26], [35, 20]].forEach(function (seg) {
        sc2.beginPath();
        sc2.roundRect(10, seg[0], 12, seg[1], 5);
        sc2.fill();
      });
    })();
    var slotTex = new THREE.CanvasTexture(slotCanvas);
    slotTex.wrapS = THREE.RepeatWrapping;
    slotTex.repeat.set(40, 1);
    slotTex.anisotropy = maxAniso;
    var basketWallMat = new THREE.MeshStandardMaterial({
      color: 0x0d7490, roughness: 0.42, metalness: 0.05,
      alphaMap: slotTex, alphaTest: 0.5, side: THREE.DoubleSide
    });

    // Haqiqiy do'kon savati: pastga torayadigan to'r devor, yaxlit tag, gardish va ikki sim tutqich
    var BASKET_H = 0.17;
    var basketWalls = new THREE.Mesh(
      new THREE.CylinderGeometry(Math.SQRT1_2, Math.SQRT1_2 * 0.85, BASKET_H, 4, 1, true).rotateY(Math.PI / 4),
      basketWallMat
    );
    basketWalls.scale.set(0.4, 1, 0.29);
    basketWalls.position.y = BASKET_H / 2;
    basketShell.add(basketWalls);
    var cbFloor = new THREE.Mesh(new THREE.BoxGeometry(0.338, 0.008, 0.245), basketPlasticMat);
    cbFloor.position.y = 0.004;
    basketShell.add(cbFloor);
    [
      [0, -0.146, 0.424, 0.018], [0, 0.146, 0.424, 0.018],
      [-0.203, 0, 0.018, 0.31], [0.203, 0, 0.018, 0.31]
    ].forEach(function (r) {
      var rim = new THREE.Mesh(new THREE.BoxGeometry(r[2], 0.022, r[3]), basketRimMat);
      rim.position.set(r[0], BASKET_H, r[1]);
      basketShell.add(rim);
    });
    var BASKET_GRIP_Y = BASKET_H + 0.14;
    var handleGeo = new THREE.TorusGeometry(0.2, 0.0062, 6, 22, Math.PI);
    [-1, 1].forEach(function (hs) {
      var handle = new THREE.Mesh(handleGeo, darkMetalMat);
      handle.scale.y = 0.7;
      handle.position.set(0, BASKET_H, hs * 0.012);
      handle.rotation.x = hs * 0.07;
      basketShell.add(handle);
    });
    var basketGrip = new THREE.Mesh(new THREE.CylinderGeometry(0.0125, 0.0125, 0.11, 10), rubberMat);
    basketGrip.rotation.z = Math.PI / 2;
    basketGrip.position.set(0, BASKET_GRIP_Y, 0);
    basketShell.add(basketGrip);

    // Container for actual 3D products sitting inside your carried basket!
    var carriedItemsGroup = new THREE.Group();
    carriedItemsGroup.position.set(0, 0.018, 0);
    basketShell.add(carriedItemsGroup);

    var BASKET_SLOTS = [
      [-0.10, 0.0, -0.055,  0.12],
      [ 0.00, 0.0, -0.055, -0.18],
      [ 0.10, 0.0, -0.055,  0.25],
      [-0.10, 0.0,  0.055, -0.22],
      [ 0.00, 0.0,  0.055,  0.15],
      [ 0.10, 0.0,  0.055, -0.12],
      [-0.06, 0.10, -0.02,  0.35],
      [ 0.06, 0.10, -0.02, -0.28],
      [ 0.00, 0.11,  0.04,  0.08],
      [-0.08, 0.16,  0.02, -0.16],
      [ 0.08, 0.16,  0.02,  0.22],
      [ 0.00, 0.18, -0.01, -0.08]
    ];

    var basketBump = 0;
    var carryMode = "basket";
    var lastBasketUnits = [];

    // -------------------------------------------------------------------------
    // Player Shopping Trolley (Aravacha) — floor-grounded chrome supermarket cart
    // -------------------------------------------------------------------------
    var TROLLEY_DIST = 1.44;
    var playerTrolley = buildShoppingTrolley(true, personShadowMat);
    var trolleyRig = playerTrolley.rig;
    var trolleyItemsGroup = playerTrolley.itemsGroup;
    var trolleyWheelGroups = playerTrolley.wheelGroups;
    trolleyRig.position.set(0, 0, 0);
    trolleyRig.visible = false;
    scene.add(trolleyRig);

    // 14 product slots sitting SOLIDLY on the trolley's lower chrome wire floor (width 0.46 x length 0.72)
    var TROLLEY_SLOTS = [
      [-0.14, 0.0, -0.24,  0.18], [ 0.00, 0.0, -0.24, -0.15], [ 0.14, 0.0, -0.24,  0.26],
      [-0.14, 0.0, -0.06, -0.22], [ 0.00, 0.0, -0.06,  0.12], [ 0.14, 0.0, -0.06, -0.10],
      [-0.14, 0.0,  0.12,  0.24], [ 0.00, 0.0,  0.12, -0.20], [ 0.14, 0.0,  0.12,  0.16],
      [-0.09, 0.15, -0.16,  0.30], [ 0.09, 0.15, -0.16, -0.25],
      [-0.09, 0.15,  0.02, -0.14], [ 0.09, 0.15,  0.02,  0.22],
      [ 0.00, 0.17, -0.07, -0.08]
    ];

    // -------------------------------------------------------------------------
    // Hands: basket handle, trolley handlebar grip, and right-hand inspection
    // -------------------------------------------------------------------------
    // Teri: mayin "sheen" cheti va soyada iliq tus — yalang'och plastmassa ko'rinmasin
    var skinMat = new THREE.MeshPhysicalMaterial({
      color: 0xb98562, roughness: 0.58, metalness: 0,
      sheen: 0.55, sheenColor: new THREE.Color(0xff9d7c), sheenRoughness: 0.5,
      emissive: 0x4a160c, emissiveIntensity: 0.1
    });
    var sleeveMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.88, bumpMap: fabricBumpTex, bumpScale: 0.004 });

    var limbUp = new THREE.Vector3(0, 1, 0);
    var limbAxisZ = new THREE.Vector3(0, 0, 1);
    function limb(parent, mat, ax, ay, az, bx, by, bz, r) {
      var a = new THREE.Vector3(ax, ay, az), b = new THREE.Vector3(bx, by, bz);
      var mesh = new THREE.Mesh(new THREE.CapsuleGeometry(r, a.distanceTo(b), 3, 8), mat);
      mesh.position.copy(a).add(b).multiplyScalar(0.5);
      mesh.quaternion.setFromUnitVectors(limbUp, b.sub(a).normalize());
      parent.add(mesh);
      return mesh;
    }
    // Qo'l: mahalliy +z — tirsak tomon. "grip" — barmoqlar x bo'ylab yotgan tutqichni o'raydi
    // (savat, aravacha); "palm" — ochiq kaft, ustida tovar turadi. thumbSide: bosh barmoq qaysi tomonda.
    // Barmoqlar ko'rsatkichdan jimjiloqqa: yo'g'onligi, uzunligi, bo'g'im chizig'idagi o'rni (yoy)
    var FINGERS = [[0.0091, 0.97, 0.002], [0.0094, 1.06, -0.003], [0.0089, 0.99, 0], [0.0077, 0.82, 0.007]];
    function makeHand(pose, thumbSide, elbowDir) {
      var g = new THREE.Group();
      var grip = pose === "grip";
      var tx = thumbSide * 0.05;
      var wristY = grip ? 0.034 : -0.008;
      for (var k = 0; k < 4; k++) {
        var r = FINGERS[k][0], len = FINGERS[k][1];
        var fx = thumbSide * (0.036 - k * 0.024);
        var my = grip ? 0.027 : 0.002, mz = (grip ? 0.014 : -0.046) + FINGERS[k][2];
        if (grip) {
          limb(g, skinMat, fx, my, mz, fx, 0.014, -0.028, r);
          limb(g, skinMat, fx, 0.014, -0.028, fx, -0.02, -0.024, r * 0.94);
          limb(g, skinMat, fx, -0.02, -0.024, fx, -0.026, -0.024 + 0.028 * len, r * 0.88);
          // kaft suyagi — qo'l ustidagi pay chizig'i
          limb(g, skinMat, fx, my, mz, fx * 0.42, wristY - 0.002, 0.082, 0.0112);
        } else {
          var pz = mz - 0.052 * len;
          limb(g, skinMat, fx, my, mz, fx * 1.1, 0.006, pz, r);
          limb(g, skinMat, fx * 1.1, 0.006, pz, fx * 1.14, 0.022, pz - 0.03 * len, r * 0.9);
        }
        var knuckle = new THREE.Mesh(getSphGeo(r * 1.22, 10, 8), skinMat);
        knuckle.position.set(fx, my + 0.0015, mz);
        g.add(knuckle);
      }
      var palm = new THREE.Mesh(getSphGeo(0.052, 14, 10), skinMat);
      var thenar = new THREE.Mesh(getSphGeo(0.021, 10, 8), skinMat); // bosh barmoq tagidagi yostiqcha
      if (grip) {
        palm.scale.set(0.9, 0.31, 0.94);
        palm.position.set(0, 0.0262, 0.05);
        thenar.scale.set(1, 0.8, 1.25);
        thenar.position.set(tx * 0.72, 0.016, 0.058);
        limb(g, skinMat, tx, 0.02, 0.04, tx * 0.92, -0.012, 0.004, 0.0125);
        limb(g, skinMat, tx * 0.92, -0.012, 0.004, tx * 0.5, -0.026, -0.012, 0.0112);
      } else {
        palm.scale.set(0.95, 0.3, 1.05);
        thenar.scale.set(1, 0.7, 1.3);
        thenar.position.set(tx * 0.7, 0.004, 0.02);
        limb(g, skinMat, tx, 0.0, 0.004, tx * 1.6, 0.01, -0.036, 0.0125);
        limb(g, skinMat, tx * 1.6, 0.01, -0.036, tx * 1.82, 0.02, -0.066, 0.0112);
      }
      g.add(palm, thenar);
      // bilak: eni qalinligidan katta
      limb(g, skinMat, 0, wristY - 0.002, grip ? 0.078 : 0.05, 0, wristY, 0.1, 0.027).scale.set(1.16, 1, 0.8);
      var cuff = new THREE.Mesh(getCylGeo(0.05, 0.05, 0.03, 12), sleeveMat);
      cuff.rotation.x = Math.PI / 2;
      cuff.position.set(0, wristY, 0.118); // yeng bilakkacha — yalang'och teri kam ko'rinadi
      g.add(cuff);
      limb(g, sleeveMat, 0, wristY, 0.135, 0, wristY, 0.66, 0.047);
      g.quaternion.setFromUnitVectors(limbAxisZ, elbowDir.normalize());
      return g;
    }

    // Savatni chap qo'l ko'taradi: bilak ko'z ostidan (chap yelkadan) keladi
    var basketHand = makeHand("grip", 1,
      new THREE.Vector3(-0.2, -0.6, 0.62).applyQuaternion(carriedRig.quaternion.clone().invert()));
    basketHand.position.set(0, BASKET_GRIP_Y, 0);
    basketHand.scale.setScalar(0.84);
    basketHand.visible = false;
    carriedRig.add(basketHand);

    var trolleyHandL = makeHand("grip", 1, new THREE.Vector3(-0.03, 0.42, 0.9));
    trolleyHandL.position.set(-0.165, 0.944, 0.45);
    trolleyHandL.visible = false;
    trolleyRig.add(trolleyHandL);
    var trolleyHandR = makeHand("grip", -1, new THREE.Vector3(0.03, 0.42, 0.9));
    trolleyHandR.position.set(0.165, 0.944, 0.45);
    trolleyHandR.visible = false;
    trolleyRig.add(trolleyHandR);

    function syncCarriedBasket(productList) {
      lastBasketUnits = productList.slice();
      var target = carryMode === "trolley" ? trolleyItemsGroup : carriedItemsGroup;
      while (carriedItemsGroup.children.length > 0) {
        carriedItemsGroup.remove(carriedItemsGroup.children[0]);
      }
      while (trolleyItemsGroup.children.length > 0) {
        trolleyItemsGroup.remove(trolleyItemsGroup.children[0]);
      }
      var slots = carryMode === "trolley" ? TROLLEY_SLOTS : BASKET_SLOTS;
      var scalar = carryMode === "trolley" ? 0.72 : 0.46;
      for (var i = 0; i < productList.length && i < slots.length; i++) {
        var p = productList[i];
        var node = productNodes[p.id];
        if (!node) continue;
        var mini = buildSingleProductMesh(p, node.pkgTex, true);
        mini.scale.setScalar(scalar);
        var slot = slots[i];
        mini.position.set(slot[0], slot[1], slot[2]);
        mini.rotation.y = slot[3];
        mini.rotation.z = (i % 2 === 0 ? 1 : -1) * 0.06;
        target.add(mini);
      }
    }

    function syncCarryVisibility() {
      var walking = viewMode === "walk";
      var fpHands = walking && !thirdPerson; // birinchi shaxs: kamera qo'llari; uchinchi shaxs: avatar qo'llari
      carriedRig.visible = walking && carryMode === "basket";
      trolleyRig.visible = walking && carryMode === "trolley";
      basketHand.visible = fpHands && carryMode === "basket";
      trolleyHandL.visible = fpHands && carryMode === "trolley";
      trolleyHandR.visible = fpHands && carryMode === "trolley";
      if (typeof inspectHand !== "undefined") {
        var heldInWorld = !!(heldState && heldState.active && heldState.inWorld);
        inspectHand.visible = heldState ? (heldState.active && !heldInWorld) : false;
      }
    }

    // Savat qaysi rigga bog'langan: birinchi shaxsda kameraga (ko'z oldida), uchinchi shaxsda qahramon guruhiga
    // (updateAvatar uni chap kaft tutqichiga o'z guruh fazosida qo'yadi)
    function syncCarriedParent(inWorld) {
      if (inWorld) {
        if (carriedRig.parent !== playerRig.group) {
          playerRig.group.add(carriedRig);
          carriedRig.rotation.set(0, 0, 0);
        }
      } else if (carriedRig.parent !== camera) {
        camera.add(carriedRig);
        carriedRig.position.copy(basketRestPos);
        carriedRig.rotation.set(0.3, 0.26, -0.04);
      }
    }

    function placeTrolleyNow() {
      var fx = -Math.sin(player.yaw);
      var fz = -Math.cos(player.yaw);
      var lead = thirdPerson ? 1.06 : TROLLEY_DIST; // uchinchi shaxsda qahramon qo'llari tutqichga yetadi
      var tx = player.x + fx * lead;
      var tz = player.z + fz * lead;
      if (typeof isTrolleyBlocked === "function" && isTrolleyBlocked(tx, tz)) {
        var fallback = thirdPerson ? 0.92 : 1.24;
        tx = player.x + fx * fallback;
        tz = player.z + fz * fallback;
      }
      trolleyRig.position.set(tx, 0, tz);
      trolleyRig.rotation.set(0, player.yaw, 0);
      trolleyRig.updateMatrixWorld();
    }

    function setCarryMode(mode) {
      var next = mode === "trolley" ? "trolley" : "basket";
      if (next === "trolley" && carryMode !== "trolley") {
        if (typeof player !== "undefined" && viewMode === "walk") {
          placeTrolleyNow();
          // Slight natural downward gaze so all 4 wheels on the floor + chrome cart frame are clearly visible!
          if (player.goalPitch > -0.22) player.goalPitch = -0.27;
        }
      }
      carryMode = next;
      syncCarriedBasket(lastBasketUnits);
      syncCarryVisibility();
    }

    // Right-hand Held Product Inspection Rig (attached to `camera`)
    var inspectRig = new THREE.Group();
    var inspectRestPos = new THREE.Vector3(0.16, -0.07, -0.56);
    inspectRig.position.copy(inspectRestPos);
    camera.add(inspectRig);

    // Tovar ochiq o'ng kaft ustida turadi (aylanayotgan tovarni "ushlab" bo'lmaydi — kaft ostida)
    var inspectHand = makeHand("palm", 1, new THREE.Vector3(0.05, -0.06, 0.56));
    inspectHand.position.set(0.0, -0.135, 0.012);
    inspectHand.visible = false;
    inspectRig.add(inspectHand);

    var heldState = {
      active: false,
      product: null,
      mesh: null,
      inWorld: false,
      lerpT: 0,
      startLocal: new THREE.Vector3(),
      startWorld: new THREE.Vector3(),
      rotX: 0.14,
      rotY: -0.35,
      autoSpin: true
    };

    function clearHeldMesh() {
      if (heldState.mesh && heldState.mesh.parent) {
        heldState.mesh.parent.remove(heldState.mesh);
      }
      heldState.active = false;
      heldState.product = null;
      heldState.mesh = null;
      heldState.inWorld = false;
      if (typeof inspectHand !== "undefined") inspectHand.visible = false;
    }

    function holdProductInHand(p) {
      clearHeldMesh();
      var node = productNodes[p.id];
      if (!node) return;

      var mesh = buildSingleProductMesh(p, node.pkgTex, true);
      mesh.scale.setScalar(0.88);
      // Center vertically for natural 360° hand rotation
      var pivot = new THREE.Group();
      mesh.position.y = -0.12;
      pivot.add(mesh);

      var worldStart = new THREE.Vector3();
      node.group.getWorldPosition(worldStart);
      worldStart.y += 0.15;

      var useWorld = thirdPerson && viewMode === "walk";
      if (useWorld) {
        // Uchinchi shaxs: tovar qahramonning o'ng kafti oldiga uchib boradi
        pivot.position.copy(worldStart);
        scene.add(pivot);
        heldState.startWorld.copy(worldStart);
      } else {
        // Birinchi shaxs: kamera oldidagi kaftga uchib boradi
        camera.updateMatrixWorld();
        var localStart = camera.worldToLocal(worldStart.clone());
        inspectRig.position.copy(localStart);
        inspectRig.add(pivot);
        heldState.startLocal.copy(localStart);
      }
      inspectHand.visible = !useWorld;

      heldState.active = true;
      heldState.product = p;
      heldState.mesh = pivot;
      heldState.inWorld = useWorld;
      heldState.rotX = 0.14;
      heldState.rotY = -0.35;
      heldState.autoSpin = true;
      heldState.lerpT = 0;

      if (p.plu) {
        paintScaleScreen(p.qtyStep.toFixed(3) + " kg", p.plu + " · " + fmtMoney(p.price * p.qtyStep));
      }
      syncCarryVisibility();
    }

    // Ko'rinish almashsa (1-shaxs ↔ 3-shaxs) qo'ldagi tovar o'z joyiga ko'chadi
    function syncHeldAttachment() {
      if (!heldState.active || !heldState.mesh) return;
      var wantWorld = thirdPerson && viewMode === "walk";
      if (heldState.inWorld === wantWorld) return;
      var mesh = heldState.mesh;
      mesh.updateWorldMatrix(true, false);
      var wp = new THREE.Vector3();
      mesh.getWorldPosition(wp);
      if (mesh.parent) mesh.parent.remove(mesh);
      if (wantWorld) {
        mesh.position.copy(wp);
        mesh.rotation.set(0, 0, 0);
        scene.add(mesh);
        heldState.startWorld.copy(wp);
        heldState.inWorld = true;
      } else {
        camera.updateMatrixWorld();
        var local = camera.worldToLocal(wp.clone());
        inspectRig.position.copy(local);
        mesh.position.set(0, 0, 0);
        inspectRig.add(mesh);
        heldState.startLocal.copy(local);
        heldState.inWorld = false;
      }
      heldState.lerpT = 0;
      syncCarryVisibility();
    }

    // Dunyo fazosidagi uchuvchilar: tokcha / qo'l → savat yoki aravacha
    var worldFlyers = [];
    var laserPulse = 0;
    var receiptPop = 0;

    function spawnWorldFlyer(mesh, start, end, arc, speed, onDone) {
      mesh.position.copy(start);
      scene.add(mesh);
      worldFlyers.push({ mesh: mesh, start: start.clone(), end: end.clone(), arc: arc, t: 0, speed: speed, onDone: onDone });
    }

    function releaseHeldToShelf() {
      if (!heldState.active || !heldState.product) {
        clearHeldMesh();
        return;
      }
      var p = heldState.product;
      var node = productNodes[p.id];
      if (node && heldState.mesh) {
        heldState.mesh.updateWorldMatrix(true, false);
        var startW = new THREE.Vector3();
        heldState.mesh.getWorldPosition(startW);
        var worldEnd = new THREE.Vector3();
        node.group.getWorldPosition(worldEnd);
        worldEnd.y += 0.14;
        var returningMesh = heldState.mesh;
        if (returningMesh.parent) returningMesh.parent.remove(returningMesh);
        returningMesh.position.set(0, 0, 0);
        spawnWorldFlyer(returningMesh, startW, worldEnd, 0.10, 3.4, null);
      }
      clearHeldMesh();
    }

    function syncStockVisuals() {
      PRODUCTS.forEach(function (p) {
        var node = productNodes[p.id];
        if (!node) return;
        var st = hooks.getProductState(p.id);
        var ratio = p.stock > 0 ? st.stockLeft / p.stock : 0;
        if (node.units.length > 1) {
          var visibleCount = st.stockLeft <= 0 ? 0 : Math.max(1, Math.ceil(ratio * node.units.length));
          for (var i = 0; i < node.units.length; i++) {
            node.units[i].visible = i < visibleCount;
            if (node.backUnits && node.backUnits[i]) {
              node.backUnits[i].visible = i < visibleCount;
            }
          }
        } else if (node.units[0]) {
          node.units[0].visible = st.stockLeft >= p.qtyStep - 0.001;
        }
      });
    }

    function onProductAdded(p, fromHand, basketUnits) {
      syncStockVisuals();
      var node = productNodes[p.id];
      if (!node) {
        syncCarriedBasket(basketUnits);
        return;
      }

      var flyMesh;
      var startWorld = new THREE.Vector3();
      if (fromHand && heldState.active && heldState.mesh) {
        flyMesh = heldState.mesh;
        flyMesh.updateWorldMatrix(true, false);
        flyMesh.getWorldPosition(startWorld);
        if (flyMesh.parent) flyMesh.parent.remove(flyMesh);
        clearHeldMesh();
        flyMesh.position.set(0, 0, 0);
        flyMesh.rotation.set(0, 0, 0);
      } else {
        flyMesh = buildSingleProductMesh(p, node.pkgTex, true);
        flyMesh.scale.setScalar(0.68);
        node.group.getWorldPosition(startWorld);
        startWorld.y += 0.15;
      }

      // Maqsad — savat / aravachaning HAQIQIY dunyo joyi (ikkala kamerada ham to'g'ri)
      var targetWorld = new THREE.Vector3();
      if (viewMode === "walk") {
        if (carryMode === "trolley") {
          trolleyRig.updateMatrixWorld();
          targetWorld.set(0, 0.54, -0.06);
          trolleyRig.localToWorld(targetWorld);
        } else {
          camera.updateMatrixWorld();
          carriedRig.updateWorldMatrix(true, false);
          targetWorld.set(0, 0.10, 0);
          carriedRig.localToWorld(targetWorld);
        }
      } else {
        targetWorld.set(LANE_XS[1], 1.0, LANE_Z + 0.4);
      }

      spawnWorldFlyer(flyMesh, startWorld, targetWorld, fromHand ? 0.16 : 0.26, fromHand ? 3.2 : 2.3, function () {
        basketBump = 1.0;
        syncCarriedBasket(basketUnits);
      });

      laserPulse = 0.85;
      if (p.plu) {
        paintScaleScreen(p.qtyStep.toFixed(3) + " kg", p.plu + " · " + fmtMoney(p.price * p.qtyStep));
      }
    }

    function onCheckoutPrinted(recNo) {
      clearHeldMesh();
      receiptPop = 1.0;
      laserPulse = 1.0;
      paintScaleScreen("0.000 kg", recNo + " OK");
    }

    // -------------------------------------------------------------------------
    // FIRST-PERSON WALK PHYSICS + COLLISIONS + ORBIT OVERVIEW
    // -------------------------------------------------------------------------
    var EYE_HEIGHT = 1.64;
    var viewMode = "walk"; // "walk" | "overview"
    var thirdPerson = true; // standart: qahramon ko'rinadi; V / tugma — birinchi shaxsga qaytaradi
    var PLAYER_CAM_DIST = 3.05;

    var player = {
      x: WALK_WAYPOINTS.walk.x,
      z: WALK_WAYPOINTS.walk.z,
      goalX: WALK_WAYPOINTS.walk.x,
      goalZ: WALK_WAYPOINTS.walk.z,
      autoGliding: false,
      yaw: WALK_WAYPOINTS.walk.yaw,
      pitch: WALK_WAYPOINTS.walk.pitch,
      goalYaw: WALK_WAYPOINTS.walk.yaw,
      goalPitch: WALK_WAYPOINTS.walk.pitch,
      bobPhase: 0,
      speedMag: 0,
      fwdVel: 0,
      yawVel: 0
    };

    // -------------------------------------------------------------------------
    // O'YINCHI QAHRAMONI — foto-skan avatar (f15) yoki liteGpu/fallback uchun protsedura tana.
    // Kamera o'yinchining orqasidan bo'lsa to'liq tana ko'rinadi; birinchi shaxsda tana yashiriladi
    // (pol aksida baribir ko'rinadi). Qo'llar savat / aravacha / tovarni IK bilan ushlaydi.
    // -------------------------------------------------------------------------
    var playerRig = {
      group: new THREE.Group(),
      isPlayer: true,
      yawGoal: null,
      moving: false,
      speed: 0,
      phase: 0,
      carry: true,
      lean: 0,
      nod: 0,
      leanCur: 0,
      nodCur: 0,
      basket: null,
      av: null,
      proc: null
    };
    playerRig.group.position.set(player.x, 0, player.z);
    playerRig.group.rotation.y = player.yaw + Math.PI;
    playerRig.group.visible = thirdPerson;
    scene.add(playerRig.group);

    // Protsedura tana (telefonda va modellar yuklanguncha): keyin foto-skan avatar almashtiradi
    var playerProc = makePerson({
      shirt: 0x2c7a8c, pants: 0x232a33, skin: 0xc99872, hair: 0x171310,
      jacket: true, longSleeves: true
    });
    playerRig.proc = playerProc;
    var playerShadow = playerProc.shadow;
    playerProc.group.remove(playerShadow);
    playerRig.shadow = playerShadow;
    playerRig.group.add(playerShadow);
    playerRig.group.add(playerProc.group);

    var pRigTmp = new THREE.Vector3();
    var pRigTmp2 = new THREE.Vector3();

    // O'yinchi qahramoni qo'llari: savat / aravacha tutqichi / ko'rilayotgan tovar
    playerRig.onReach = function (p, basket) {
      p.ikL.goal = 0;
      p.ikR.goal = 0;
      if (viewMode !== "walk") return;
      if (carryMode === "trolley" && trolleyRig.visible) {
        trolleyRig.updateMatrixWorld();
        pRigTmp.set(-0.165, 0.944, 0.45);
        trolleyRig.localToWorld(pRigTmp);
        reach(p, "L", pRigTmp);
        pRigTmp.set(0.165, 0.944, 0.45);
        trolleyRig.localToWorld(pRigTmp);
        reach(p, "R", pRigTmp);
      } else if (basket && basket.visible && p.carry !== false) {
        reach(p, "L", localPt(p, BASKET_SIDE[0], BASKET_SIDE[1], BASKET_SIDE[2], pRigTmp));
      }
      if (heldState.active && heldState.product && heldState.inWorld) {
        reach(p, "R", localPt(p, -0.24, 1.31, 0.30, pRigTmp));
      }
    };

    function updatePlayerBody(dt) {
      var p = playerRig, walking = viewMode === "walk";
      p.moving = walking && player.speedMag > 0.16;
      p.speed = p.moving ? player.speedMag : 0;
      p.phase += dt * (p.moving ? (4.2 + p.speed * 2.2) : 1.1);
      if (p.av) {
        p.basket = (thirdPerson && walking && carryMode === "basket") ? carriedRig : null;
        p.lean = (thirdPerson && walking && carryMode === "trolley") ? (p.moving ? 0.15 : 0.07) : (p.moving ? 0.025 : 0);
        p.nod = 0;
        updateAvatar(p, dt);
      } else if (p.proc) {
        updatePlayerProc(dt);
      }
    }

    function updatePlayerProc(dt) {
      var pr = playerRig.proc, p = playerRig;
      var k = 1 - Math.exp(-12 * dt);
      var walking = viewMode === "walk";
      var sw = Math.sin(p.phase);
      var amp = walking ? Math.min(1, p.speed / 2.4) : 0;
      if (p.moving) {
        pr.legL.rotation.x = sw * 0.52 * amp;
        pr.legR.rotation.x = -sw * 0.52 * amp;
        pr.kneeL.rotation.x = Math.max(0, -sw) * 0.88 * amp;
        pr.kneeR.rotation.x = Math.max(0, sw) * 0.88 * amp;
        pr.upperBody.rotation.y = (thirdPerson && carryMode === "trolley") ? 0 : -sw * 0.065 * amp;
        pr.upperBody.rotation.z = sw * 0.022 * amp;
        pr.group.position.y = Math.abs(sw) * 0.018 * amp;
        pr.head.rotation.y = Math.sin(p.phase * 0.25) * 0.07;
        pr.head.rotation.x = 0.02;
      } else {
        pr.legL.rotation.x += (0 - pr.legL.rotation.x) * k;
        pr.legR.rotation.x += (0 - pr.legR.rotation.x) * k;
        pr.kneeL.rotation.x += (0 - pr.kneeL.rotation.x) * k;
        pr.kneeR.rotation.x += (0 - pr.kneeR.rotation.x) * k;
        pr.upperBody.rotation.y += (Math.sin(p.phase * 0.35) * 0.03 - pr.upperBody.rotation.y) * 0.1;
        pr.upperBody.rotation.z += (Math.sin(p.phase * 0.45) * 0.014 - pr.upperBody.rotation.z) * 0.1;
        pr.group.position.y = Math.sin(p.phase) * 0.002;
        pr.head.rotation.y = Math.sin(p.phase * 0.42) * 0.15;
        pr.head.rotation.x = 0.02;
      }
      var carrying = thirdPerson && walking;
      var pushing = carrying && carryMode === "trolley";
      var basketMode = carrying && carryMode === "basket";
      var holding = carrying && heldState.active && heldState.product;
      var goalL, goalR, elbowL, elbowR, zL, zR;
      if (pushing) {
        goalL = -0.95; goalR = -0.95;
        elbowL = -0.16; elbowR = -0.16;
        zL = -0.085; zR = 0.085;
      } else if (basketMode) {
        goalR = -0.14; elbowR = -0.12; zR = 0.16; // model chap qo'li (armR, +X) savatni ko'taradi
        if (p.moving) { goalL = sw * 0.34 * amp; elbowL = -0.15 - Math.max(0, -sw) * 0.15 * amp; }
        else { goalL = 0; elbowL = -0.12; }
        zL = -0.085;
      } else if (p.moving) {
        goalL = sw * 0.38 * amp; goalR = -sw * 0.38 * amp;
        elbowL = -0.16 - Math.max(0, -sw) * 0.14 * amp;
        elbowR = -0.16 - Math.max(0, sw) * 0.14 * amp;
        zL = -0.085; zR = 0.085;
      } else {
        goalL = 0.03; goalR = 0.03;
        elbowL = -0.14; elbowR = -0.14;
        zL = -0.085; zR = 0.085;
      }
      if (holding) { // model o'ng qo'li (armL, -X) tovarni ko'rsatadi
        goalL = -0.82; elbowL = -1.02; zL = -0.14;
      }
      pr.armL.rotation.x += (goalL - pr.armL.rotation.x) * k;
      pr.armR.rotation.x += (goalR - pr.armR.rotation.x) * k;
      pr.armL.rotation.z += (zL - pr.armL.rotation.z) * k;
      pr.armR.rotation.z += (zR - pr.armR.rotation.z) * k;
      pr.elbowL.rotation.x += (elbowL - pr.elbowL.rotation.x) * k;
      pr.elbowR.rotation.x += (elbowR - pr.elbowR.rotation.x) * k;
      pr.upperBody.rotation.x += ((pushing ? (p.moving ? 0.13 : 0.07) : 0) - pr.upperBody.rotation.x) * k;
      if (basketMode) {
        carriedRig.position.set(0.3, 0.56, 0.1);
        carriedRig.rotation.set(0, 0, 0);
      }
    }

    // Kamera qahramonga juda yaqinlashsa (devor / polka orqada qolsa) tana yashiriladi — soch ekranni to'smasin
    function setPlayerBodyVisible(v) {
      if (playerRig.av) playerRig.av.rig.visible = v;
      if (playerRig.proc) playerRig.proc.group.visible = v;
      if (playerRig.shadow) playerRig.shadow.visible = v;
    }

    function playerHeldWorldPos(out) {
      if (playerRig.av) {
        var bone = playerRig.av.bones.R_Hand;
        bone.updateWorldMatrix(true, false);
        out.copy(GRIP).applyMatrix4(bone.matrixWorld);
        out.y += 0.05;
        return out;
      }
      return localPt(playerRig, -0.31, 1.28, 0.32, out);
    }

    // Uchinchi shaxs kamerasi to'siqqa tushmasin: kollayderlarni qahramon radiusiga (0.38) nisbatan toraytirib tekshiradi.
    // Eshik teshigidan o'tishga ruxsat bor; tashqarida yo'lak/mashina/to'siqlar hisobga olinadi.
    function cameraSpotBlocked(x, z, pad) {
      var band = 0.18 + pad;
      if (z > FRONT_Z - band && z < FRONT_Z + band) {
        return x < DOOR_X_MIN + pad || x > DOOR_X_MAX - pad;
      }
      if (z <= FRONT_Z - band) {
        if (x < ROOM_BOUNDS.minX + pad || x > ROOM_BOUNDS.maxX - pad || z < ROOM_BOUNDS.minZ + pad) return true;
        var inset = 0.38 - pad;
        for (var i = 0; i < COLLIDERS.length; i++) {
          var b = COLLIDERS[i];
          if (x > b[0] + inset && x < b[1] - inset && z > b[2] + inset && z < b[3] - inset) return true;
        }
        return false;
      }
      // Kamera yo'lak chegarasidan sal tashqarida (gulzor/yo'l ustida) bo'lishi mumkin — devor yo'q
      if (x < PLAZA_BOUNDS.minX - 2.2 || x > PLAZA_BOUNDS.maxX + 2.2 || z > PLAZA_BOUNDS.maxZ + 5.2) return true;
      for (var j = 0; j < OUT_BLOCKERS.length; j++) {
        var ob = OUT_BLOCKERS[j];
        if (x > ob[0] - pad && x < ob[1] + pad && z > ob[2] - pad && z < ob[3] + pad) return true;
      }
      return false;
    }

    var orbit = {
      pos: new THREE.Vector3(OVERVIEW_CAM.pos[0], OVERVIEW_CAM.pos[1], OVERVIEW_CAM.pos[2]),
      target: new THREE.Vector3(OVERVIEW_CAM.target[0], OVERVIEW_CAM.target[1], OVERVIEW_CAM.target[2]),
      goalPos: new THREE.Vector3(OVERVIEW_CAM.pos[0], OVERVIEW_CAM.pos[1], OVERVIEW_CAM.pos[2]),
      goalTarget: new THREE.Vector3(OVERVIEW_CAM.target[0], OVERVIEW_CAM.target[1], OVERVIEW_CAM.target[2]),
      spherical: new THREE.Spherical()
    };
    orbit.spherical.setFromVector3(orbit.goalPos.clone().sub(orbit.goalTarget));

    function isBlocked(nx, nz) {
      // Old devor (vitrina) polosasi: faqat ochiq eshik teshigidan o'tiladi
      if (nz > FRONT_Z - DOOR_BAND && nz < FRONT_Z + DOOR_BAND) {
        return nx < DOOR_X_MIN + 0.45 || nx > DOOR_X_MAX - 0.45;
      }
      if (nz <= FRONT_Z - DOOR_BAND) {
        if (nx < ROOM_BOUNDS.minX || nx > ROOM_BOUNDS.maxX || nz < ROOM_BOUNDS.minZ) {
          return true;
        }
        for (var i = 0; i < COLLIDERS.length; i++) {
          var b = COLLIDERS[i];
          if (nx > b[0] && nx < b[1] && nz > b[2] && nz < b[3]) {
            return true;
          }
        }
        return false;
      }
      // Do'kon oldidagi yo'lak / avtoturargoh (tashqi maydon)
      if (nx < PLAZA_BOUNDS.minX || nx > PLAZA_BOUNDS.maxX || nz > PLAZA_BOUNDS.maxZ) {
        return true;
      }
      var r = 0.38;
      for (var j = 0; j < OUT_BLOCKERS.length; j++) {
        var ob = OUT_BLOCKERS[j];
        if (nx > ob[0] - r && nx < ob[1] + r && nz > ob[2] - r && nz < ob[3] + r) {
          return true;
        }
      }
      return false;
    }

    function movePlayerWithSlide(dx, dz) {
      var fx = -Math.sin(player.yaw);
      var fz = -Math.cos(player.yaw);
      var canX = !isBlocked(player.x + dx, player.z);
      if (canX && carryMode === "trolley") {
        // Prevent pushing the trolley's front bumper into shelves or walls
        canX = !isTrolleyBlocked(player.x + dx + fx * TROLLEY_DIST, player.z + fz * TROLLEY_DIST);
      }
      if (canX) player.x += dx;

      var canZ = !isBlocked(player.x, player.z + dz);
      if (canZ && carryMode === "trolley") {
        canZ = !isTrolleyBlocked(player.x + fx * TROLLEY_DIST, player.z + dz + fz * TROLLEY_DIST);
      }
      if (canZ) player.z += dz;

      player.goalX = player.x;
      player.goalZ = player.z;
    }

    function setThirdPerson(on) {
      var next = !!on;
      if (next === thirdPerson) return thirdPerson;
      thirdPerson = next;
      syncCarriedParent(thirdPerson);
      if (heldState.active && heldState.mesh) syncHeldAttachment();
      if (!thirdPerson) playerRig.basket = null;
      syncCarryVisibility();
      return thirdPerson;
    }

    function toggleThirdPerson() {
      return setThirdPerson(!thirdPerson);
    }

    var isOutsideState = false;
    function enterStoreAt(x, z, yaw, pitch) {
      viewMode = "walk";
      player.x = x; player.z = z;
      player.goalX = x; player.goalZ = z;
      player.yaw = yaw; player.goalYaw = yaw;
      player.pitch = pitch; player.goalPitch = pitch;
      player.autoGliding = false;
      player.speedMag = 0; player.fwdVel = 0;
      syncCarriedParent(thirdPerson);
      if (typeof syncCarryVisibility === "function") syncCarryVisibility();
      if (heldState.active && heldState.mesh) syncHeldAttachment();
      playerRig.group.position.set(x, 0, z);
      playerRig.group.rotation.y = yaw + Math.PI;
    }
    function goToEntrance() {
      enterStoreAt(1.3, FRONT_Z - 1.4, 0.0, -0.05); // eshikdan ichkarida, zalga qarab
      hooks.onModeChanged("walk");
    }
    function goToCheckout() {
      var wp = WALK_WAYPOINTS.checkout;
      enterStoreAt(wp.x, wp.z, wp.yaw, wp.pitch);
      hooks.onModeChanged("checkout");
    }

    function setCameraPreset(key) {
      if (key === "exit") loadExteriorCars(); // kassa/chiqishga o'tishda mashinalar oldindan yuklana boshlaydi
      if (key === "overview") {
        viewMode = "overview";
        syncCarriedParent(thirdPerson);
        carriedRig.visible = false;
        trolleyRig.visible = false;
        if (typeof syncCarryVisibility === "function") syncCarryVisibility();
        if (heldState.active && heldState.mesh) syncHeldAttachment();
        orbit.goalPos.set(OVERVIEW_CAM.pos[0], OVERVIEW_CAM.pos[1], OVERVIEW_CAM.pos[2]);
        orbit.goalTarget.set(OVERVIEW_CAM.target[0], OVERVIEW_CAM.target[1], OVERVIEW_CAM.target[2]);
        orbit.spherical.setFromVector3(orbit.goalPos.clone().sub(orbit.goalTarget));
        if (document.pointerLockElement && document.exitPointerLock) {
          try { document.exitPointerLock(); } catch (e) {}
        }
        return;
      }
      viewMode = "walk";
      syncCarriedParent(thirdPerson);
      if (typeof syncCarryVisibility === "function") syncCarryVisibility();
      if (heldState.active && heldState.mesh) syncHeldAttachment();
      var wp = WALK_WAYPOINTS[key] || WALK_WAYPOINTS.walk;
      if (player.z > FRONT_Z - 0.25) {
        // Tashqarida (yoki eshik oldida) preset tanlansa devordan o'tib siljimasin — darhol ichkariga
        player.x = wp.x; player.z = wp.z;
        player.goalX = wp.x; player.goalZ = wp.z;
        player.yaw = wp.yaw; player.goalYaw = wp.yaw;
        player.pitch = wp.pitch; player.goalPitch = wp.pitch;
        player.autoGliding = false;
        player.speedMag = 0; player.fwdVel = 0;
        return;
      }
      player.goalX = wp.x;
      player.goalZ = wp.z;
      player.goalYaw = wp.yaw;
      player.goalPitch = wp.pitch;
      player.autoGliding = true;
    }

    function isTrolleyBlocked(tx, tz) {
      var pad = 0.28;
      return isBlocked(tx, tz) || isBlocked(tx + pad, tz) || isBlocked(tx - pad, tz) || isBlocked(tx, tz + pad) || isBlocked(tx, tz - pad);
    }

    function focusProductBriefly(p) {
      if (!p || !p.pos) return;
      viewMode = "walk";
      if (typeof syncCarryVisibility === "function") syncCarryVisibility();
      if (heldState.active && heldState.mesh) syncHeldAttachment();
      var rotY = p.rotY != null ? p.rotY : (p.zone === "chiller" ? Math.PI / 2 : 0);
      var normalX = Math.sin(rotY);
      var normalZ = Math.cos(rotY);
      var standX = p.pos[0] + normalX * 1.55;
      var standZ = p.pos[2] + normalZ * 1.55;
      if (isBlocked(standX, standZ)) {
        standX = p.pos[0] + normalX * 1.15;
        standZ = p.pos[2] + normalZ * 1.15;
      }
      if (isBlocked(standX, standZ)) {
        setCameraPreset(p.zone);
        hooks.onModeChanged(p.zone);
        return;
      }
      var wantYaw = Math.atan2(standX - p.pos[0], standZ - p.pos[2]);
      var wantPitch = Math.max(-0.42, Math.min(0.25, (p.pos[1] - EYE_HEIGHT) * 0.45));
      if (player.z > FRONT_Z - 0.25) {
        // Tashqaridan tovar tanlansa — to'siqdan o'tmasin, darhol tokcha oldiga
        player.x = standX; player.z = standZ;
        player.goalX = standX; player.goalZ = standZ;
        player.yaw = wantYaw; player.goalYaw = wantYaw;
        player.pitch = wantPitch; player.goalPitch = wantPitch;
        player.autoGliding = false; player.speedMag = 0; player.fwdVel = 0;
      } else {
        player.goalX = standX;
        player.goalZ = standZ;
        player.goalYaw = wantYaw;
        player.goalPitch = wantPitch;
        player.autoGliding = true;
      }
      hooks.onModeChanged(p.zone);
    }

    // Input handling (Pointer Lock + Drag Look / Drag Rotate Held Item + WASD + Virtual D-Pad)
    var dom = renderer.domElement;
    dom.setAttribute("tabindex", "0");
    dom.setAttribute("aria-label", "TezSavdo 3D Virtual Supermarket");

    var dragging = false;
    var pointerDownPos = { x: 0, y: 0 };
    var lastPointer = { x: 0, y: 0 };
    var pointerNDC = new THREE.Vector2(0, 0);
    var pointerClient = { x: 0, y: 0, inside: false };
    var pointerLocked = false;
    var hoveredId = null;
    var hoveredCheckout = false;
    var hoveredCheckoutLane = 1;
    var externalHighlightId = null;
    var keysDown = {};
    var virtualKeys = {};

    function setVirtualKey(dir, down) {
      if (down) {
        virtualKeys[dir] = true;
        if (viewMode !== "walk") {
          viewMode = "walk";
          syncCarriedParent(thirdPerson);
          syncCarryVisibility();
          if (heldState.active && heldState.mesh) syncHeldAttachment();
          hooks.onModeChanged("walk");
        }
      } else {
        delete virtualKeys[dir];
      }
    }

    function togglePointerLock() {
      if (viewMode !== "walk") {
        setCameraPreset("walk");
        hooks.onModeChanged("walk");
      }
      if (document.pointerLockElement === dom) {
        if (document.exitPointerLock) document.exitPointerLock();
      } else if (dom.requestPointerLock) {
        try { dom.requestPointerLock(); } catch (e) {}
      }
    }

    document.addEventListener("pointerlockchange", function () {
      pointerLocked = document.pointerLockElement === dom;
      if (crosshair) crosshair.classList.toggle("is-locked", pointerLocked);
      if (fpsLockBtn) {
        fpsLockBtn.classList.toggle("is-on", pointerLocked);
        fpsLockBtn.setAttribute("aria-pressed", pointerLocked ? "true" : "false");
      }
      if (pointerLocked) {
        pointerNDC.set(0, 0);
        hooks.onPointerLockToast();
      }
    });

    function interactAimed() {
      if (hoveredCheckout) {
        hooks.onTriggerCheckout();
      } else if (hoveredId) {
        hooks.onGrabProduct(hoveredId);
      }
    }

    dom.addEventListener("pointerdown", function (e) {
      dom.focus({ preventScroll: true });
      if (pointerLocked) {
        if (e.button === 0) {
          if (hooks.getHeldId()) {
            // While holding an item in pointer-lock mode, left-click drops it cleanly into the basket!
            hooks.onPutHeldIntoBasket();
          } else {
            interactAimed();
          }
        }
        return;
      }
      dragging = true;
      pointerDownPos.x = e.clientX;
      pointerDownPos.y = e.clientY;
      lastPointer.x = e.clientX;
      lastPointer.y = e.clientY;
      try { dom.setPointerCapture(e.pointerId); } catch (err) {}
    });

    dom.addEventListener("pointermove", function (e) {
      if (pointerLocked) {
        var mx = e.movementX || 0;
        var my = e.movementY || 0;
        if (heldState.active && e.buttons === 2) {
          heldState.rotY += mx * 0.012;
          heldState.rotX = Math.max(-1.2, Math.min(1.2, heldState.rotX + my * 0.012));
          heldState.autoSpin = false;
        } else {
          player.autoGliding = false;
          player.goalYaw -= mx * 0.0024;
          player.goalPitch = Math.max(-0.85, Math.min(0.75, player.goalPitch - my * 0.0022));
        }
        pointerNDC.set(0, 0);
        pointerClient.inside = true;
        return;
      }

      var rect = dom.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        pointerNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
        pointerNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
        pointerClient.x = e.clientX - rect.left;
        pointerClient.y = e.clientY - rect.top;
        pointerClient.inside = true;
      }

      if (!dragging) return;
      var dx = e.clientX - lastPointer.x;
      var dy = e.clientY - lastPointer.y;
      lastPointer.x = e.clientX;
      lastPointer.y = e.clientY;

      // If holding a 3D product in hand, dragging rotates the product 360° in your hand!
      if (heldState.active) {
        heldState.rotY += dx * 0.014;
        heldState.rotX = Math.max(-1.25, Math.min(1.25, heldState.rotX + dy * 0.014));
        heldState.autoSpin = false;
        return;
      }

      if (viewMode === "walk") {
        player.autoGliding = false;
        player.goalYaw -= dx * 0.0045;
        player.goalPitch = Math.max(-0.82, Math.min(0.72, player.goalPitch - dy * 0.0038));
      } else {
        orbit.spherical.setFromVector3(orbit.goalPos.clone().sub(orbit.goalTarget));
        orbit.spherical.theta -= dx * 0.0055;
        orbit.spherical.phi = Math.max(0.32, Math.min(1.46, orbit.spherical.phi - dy * 0.0045));
        orbit.goalPos.copy(orbit.goalTarget).add(new THREE.Vector3().setFromSpherical(orbit.spherical));
      }
    });

    function endDrag(e) {
      if (pointerLocked || !dragging) return;
      var moved = Math.hypot(e.clientX - pointerDownPos.x, e.clientY - pointerDownPos.y);
      dragging = false;
      try { dom.releasePointerCapture(e.pointerId); } catch (err) {}
      if (moved < 6) {
        if (hoveredCheckout) {
          hooks.onTriggerCheckout();
        } else if (hoveredId) {
          if (e.shiftKey) {
            hooks.onQuickAddProduct(hoveredId);
          } else {
            hooks.onGrabProduct(hoveredId);
          }
        }
      }
    }

    dom.addEventListener("pointerup", endDrag);
    dom.addEventListener("pointercancel", function () { dragging = false; });
    dom.addEventListener("pointerleave", function () {
      if (!pointerLocked) {
        pointerClient.inside = false;
        pointerNDC.set(-99, -99);
      }
    });

    window.addEventListener("keydown", function (e) {
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      var activeTag = document.activeElement ? document.activeElement.tagName : "";
      if (activeTag === "INPUT" || activeTag === "TEXTAREA" || activeTag === "SELECT") return;
      var k = e.key.toLowerCase();
      var isWasd = k === "w" || k === "a" || k === "s" || k === "d" || k === "shift";
      var isArrow = k.indexOf("arrow") === 0;
      if (isWasd || isArrow) {
        var demoRoot = document.getElementById("demo-market");
        var strictFocus = pointerLocked || !!document.fullscreenElement || !!(demoRoot && demoRoot.contains(document.activeElement));
        var onScreen = false;
        if (!strictFocus && isWasd && viewport) {
          var vr = viewport.getBoundingClientRect();
          onScreen = pointerClient.inside || (vr.height > 0 && vr.top < window.innerHeight * 0.65 && vr.bottom > window.innerHeight * 0.35);
        }
        if (!strictFocus && !onScreen) return;
        keysDown[k] = true;
        if (k !== "shift") {
          e.preventDefault();
          if (viewMode !== "walk") {
            viewMode = "walk";
            syncCarriedParent(thirdPerson);
            syncCarryVisibility();
            if (heldState.active && heldState.mesh) syncHeldAttachment();
            hooks.onModeChanged("walk");
          }
        }
      }
    });

    window.addEventListener("keyup", function (e) {
      delete keysDown[e.key.toLowerCase()];
    });

    // Yakuniy ishlov: sahna HDR nishonga chiziladi, keyin to'liq ekran o'tishi burchak soyasini (chuqurlikdan —
    // SSAO), chiroq nurini (nishonning mipmaplaridan), vinyetka va donni qo'shadi. Tasvir ekranga faqat shu
    // o'tishda chiqadi — rang xaritasi (ACES) ham shu yerda. Kuchsiz GPU'da o'chiq, FPS tushsa o'zi o'chadi.
    var postOn = !liteGpu && (renderer.extensions.has("EXT_color_buffer_float") || renderer.extensions.has("EXT_color_buffer_half_float"));
    var postTarget = null, aoTarget = null, aoMat = null, postMat = null, postQuad = null;
    var postCam = new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1);
    skinMark.value = postOn ? 0.25 : 1;
    if (postOn) {
      // Zich (Retina) ekranda 1,5 baravardan ortiq piksel chizilmaydi: yakuniy ishlov har pikselga ishlaydi
      renderer.setPixelRatio(Math.min(renderer.getPixelRatio(), 1.5));
      postTarget = new THREE.WebGLRenderTarget(256, 256, {
        type: THREE.HalfFloatType,
        samples: renderer.getPixelRatio() > 1.25 ? 2 : 4, // zich ekranda piksel mayda — 2 namuna yetadi
        generateMipmaps: true,
        minFilter: THREE.LinearMipmapLinearFilter,
        depthTexture: new THREE.DepthTexture(256, 256)
      });
      aoTarget = new THREE.WebGLRenderTarget(128, 128, { depthBuffer: false });
      var POST_VERT = "varying vec2 vUv;\nvoid main() {\n  vUv = uv;\n  gl_Position = vec4(position.xy, 0.0, 1.0);\n}";
      var postDepth = { value: postTarget.depthTexture }, postNear = { value: camera.near }, postFar = { value: camera.far };
      // Burchak soyasi (Scalable Ambient Obscurance): nuqta atrofidagi yarim metr ichida to'siq bormi —
      // chuqurlikdan tiklangan joy va normal bo'yicha; shovqini yakuniy o'tishda tekislanadi
      aoMat = new THREE.ShaderMaterial({
        depthTest: false,
        depthWrite: false,
        toneMapped: false,
        uniforms: { tDepth: postDepth, uNear: postNear, uFar: postFar, uTexel: { value: new THREE.Vector2() }, uProj: { value: new THREE.Vector2(1, 1) } },
        vertexShader: POST_VERT,
        fragmentShader: [
          "#include <packing>",
          "uniform sampler2D tDepth;",
          "uniform vec2 uTexel;",
          "uniform vec2 uProj;",
          "uniform float uNear;",
          "uniform float uFar;",
          "varying vec2 vUv;",
          "const int TAPS = 16;",
          "const float RADIUS = 0.5;",
          "vec3 viewPos(vec2 uv) {",
          // yarim o'lchamli nuqta chuqurlikning to'rt texeli orasiga tushadi — bittasining markaziga tortiladi
          "  uv = (floor(uv / uTexel + 0.001) + 0.5) * uTexel;",
          "  float z = perspectiveDepthToViewZ(texture2D(tDepth, uv).x, uNear, uFar);",
          "  return vec3((uv * 2.0 - 1.0) * -z / uProj, z);",
          "}",
          "void main() {",
          "  if (texture2D(tDepth, vUv).x >= 0.99995) { gl_FragColor = vec4(1.0); return; }",
          "  vec3 P = viewPos(vUv);",
          "  vec3 Pr = viewPos(vUv + vec2(uTexel.x, 0.0)), Pl = viewPos(vUv - vec2(uTexel.x, 0.0));",
          "  vec3 Pu = viewPos(vUv + vec2(0.0, uTexel.y)), Pd = viewPos(vUv - vec2(0.0, uTexel.y));",
          "  vec3 dx = abs(Pr.z - P.z) < abs(P.z - Pl.z) ? Pr - P : P - Pl;",
          "  vec3 dy = abs(Pu.z - P.z) < abs(P.z - Pd.z) ? Pu - P : P - Pd;",
          "  vec3 N = normalize(cross(dx, dy));",
          // yaqin narsada radius ekranga sig'adigan qilib kichrayadi (qo'l, savat — bir necha santimetr)
          "  float R = min(RADIUS, 0.128 * -P.z);",
          "  vec2 ruv = uProj * 0.5 * R / -P.z;",
          // namunalar 2x2 naqshda buriladi: yakuniy o'tishning bitta nuqtasi (2x2 o'rtacha) ham shovqinni
          // yo'qotadi — chetda qo'shni nuqtalar rad etilganda ham katak-katak iz qolmaydi
          "  vec2 cell = mod(floor(gl_FragCoord.xy), 2.0);",
          "  float turn = cell.x + cell.y * 2.0;",
          "  float bias = R * 0.03 - P.z * 0.002;",
          "  float occ = 0.0;",
          "  for (int i = 0; i < TAPS; i++) {",
          "    float a = (float(i) + 0.2 + turn * 0.2) / float(TAPS);",
          "    float ang = turn * 1.5707963 + a * 43.98;",
          "    vec3 v = viewPos(vUv + vec2(cos(ang), sin(ang)) * a * ruv) - P;",
          "    float vv = dot(v, v);",
          "    float f = max(R * R - vv, 0.0);",
          "    occ += f * f * f * max((dot(v, N) - bias) / (vv + 0.0001), 0.0);",
          "  }",
          "  float ao = max(0.0, 1.0 - occ * 5.0 / (R * R * R * R * R * R * float(TAPS)));",
          "  gl_FragColor = vec4(ao, ao, ao, 1.0);",
          "}"
        ].join("\n")
      });
      postMat = new THREE.ShaderMaterial({
        depthTest: false,
        depthWrite: false,
        uniforms: {
          tColor: { value: postTarget.texture }, tDepth: postDepth, tAo: { value: aoTarget.texture },
          uNear: postNear, uFar: postFar, uAoTexel: { value: new THREE.Vector2() }, uTexel: aoMat.uniforms.uTexel,
          uAo: { value: 0.8 }, uBloom: { value: 0.06 }, uGlare: { value: 0.3 }, uVignette: { value: 0.3 }, uGrain: { value: 0.016 }, uTime: { value: 0 }
        },
        vertexShader: POST_VERT,
        fragmentShader: [
          "#include <packing>",
          "uniform sampler2D tColor;",
          "uniform sampler2D tDepth;",
          "uniform sampler2D tAo;",
          "uniform vec2 uAoTexel;",
          "uniform vec2 uTexel;",
          "uniform float uNear;",
          "uniform float uFar;",
          "uniform float uAo;",
          "uniform float uBloom;",
          "uniform float uGlare;",
          "uniform float uVignette;",
          "uniform float uGrain;",
          "uniform float uTime;",
          "varying vec2 vUv;",
          "float linZ(vec2 uv) { return -perspectiveDepthToViewZ(texture2D(tDepth, uv).x, uNear, uFar); }",
          "void main() {",
          "  vec4 src = texture2D(tColor, vUv);",
          "  vec3 col = src.rgb;",
          // soya qo'shni nuqtalar bilan tekislanadi, lekin faqat o'sha chuqurlikdagilari bilan (chetdan oqmasin)
          "  float zc = linZ(vUv);",
          "  float ao = 0.0;",
          "  float wsum = 0.0;",
          // to'rtta nuqta texel burchagida — har biri 2x2 ni o'rtalaydi, birga 4x4
          "  vec2 corner = floor(vUv / uAoTexel + 0.5) * uAoTexel;",
          // qiya sirtda chuqurlik qo'shni nuqtada qonuniy o'zgaradi — sirt qiyaligi bo'yicha kutilgani bilan solishtiriladi
          "  vec2 slope = vec2(dFdx(zc), dFdy(zc)) / uTexel;",
          "  for (int i = 0; i < 4; i++) {",
          "    vec2 t = corner + vec2(i < 2 ? -1.0 : 1.0, (i == 0 || i == 2) ? -1.0 : 1.0) * uAoTexel;",
          "    float w = max(0.0, 1.0 - abs(linZ(t) - zc - dot(slope, t - vUv)) / (0.035 * zc + 0.02));",
          "    ao += texture2D(tAo, t).r * w;",
          "    wsum += w;",
          "  }",
          // alfa 1 dan kichik — teri (skinMaterial): soya kuchsizroq
          "  ao = mix(1.0, wsum > 0.001 ? ao / wsum : texture2D(tAo, vUv).r, uAo * src.a);",
          // chiroqning o'zi (1 dan yorqin) soyalanmaydi
          "  col *= mix(ao, 1.0, smoothstep(0.9, 2.2, dot(col, vec3(0.2126, 0.7152, 0.0722))));",
          "  vec3 glow = textureLod(tColor, vUv, 2.5).rgb * 0.3 + textureLod(tColor, vUv, 4.0).rgb * 0.35 + textureLod(tColor, vUv, 5.5).rgb * 0.35;",
          "  col = mix(col, glow, uBloom) + max(glow - 1.0, 0.0) * uGlare;",
          "  vec2 q = vUv - 0.5;",
          "  col *= 1.0 - uVignette * dot(q, q) * 2.0;",
          "  gl_FragColor = vec4(col, 1.0);",
          "  #include <tonemapping_fragment>",
          "  #include <colorspace_fragment>",
          "  gl_FragColor.rgb += (fract(sin(dot(gl_FragCoord.xy + uTime, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) * uGrain;",
          "}"
        ].join("\n")
      });
      postQuad = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), postMat);
      postQuad.frustumCulled = false;
    }

    function resize() {
      if (!viewport) return;
      var w = Math.max(280, wrap.clientWidth || viewport.clientWidth);
      var h = Math.max(260, wrap.clientHeight || viewport.clientHeight || 480);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
      var buf = renderer.getDrawingBufferSize(new THREE.Vector2());
      var halfW = Math.max(64, Math.round(buf.x / 2)), halfH = Math.max(64, Math.round(buf.y / 2));
      if (reflectOn) reflTarget.setSize(halfW, halfH);
      if (postOn) {
        // Soya zich ekranda yarim o'lchamda (piksel mayda — ko'rinmaydi), oddiy ekranda to'liq o'lchamda
        var aoHalf = renderer.getPixelRatio() > 1.25;
        var aoW = aoHalf ? halfW : buf.x, aoH = aoHalf ? halfH : buf.y;
        postTarget.setSize(buf.x, buf.y);
        aoTarget.setSize(aoW, aoH);
        aoMat.uniforms.uTexel.value.set(1 / buf.x, 1 / buf.y);
        postMat.uniforms.uAoTexel.value.set(1 / aoW, 1 / aoH);
      }
    }
    resize();
    if ("ResizeObserver" in window) {
      new ResizeObserver(resize).observe(wrap);
    } else {
      window.addEventListener("resize", resize);
    }

    function refreshTheme() {
      var dark = getTheme() === "dark";
      var bg = dark ? 0x0d1114 : 0xe6e2d9;
      scene.background = new THREE.Color(bg);
      scene.fog = new THREE.Fog(bg, 36, 90);
      // Tungi mavzu: grafit pol va ship, chiroqlar pastroq — o'sha do'kon, kechki kayfiyat
      wallMat.color.setHex(dark ? 0x30353a : 0xf1eee7);
      ceilingMat.color.setHex(dark ? 0x24282c : 0xffffff);
      ceilingMat.emissiveIntensity = dark ? 0.05 : 0.34;
      // Atrof yorug'i past, yo'nalgan chiroqlar kuchli — polka ostida va polda haqiqiy soya ko'rinadi
      scene.environmentIntensity = dark ? 0.24 : 0.42;
      hemiLight.intensity = dark ? 0.07 : 0.14;
      keyLight.intensity = dark ? 0.95 : 1.5;
      entranceFillLight.intensity = dark ? 0.75 : 1.2;
      renderer.toneMappingExposure = dark ? 1.02 : 1.12;
      if (postMat) {
        // Qorong'i zalda chiroq nuri ko'proq yoyiladi
        postMat.uniforms.uBloom.value = dark ? 0.12 : 0.07;
        postMat.uniforms.uGlare.value = dark ? 0.6 : 0.35;
      }
      paintFloor(dark);
      paintOutdoorSky(dark);
      skyDome.material.color.setScalar(dark ? 1 : 1.16); // kunduzi osmon yorqin, kechasi yulduzli
      refreshOutdoorTheme(dark);
    }
    refreshTheme();

    var raycaster = new THREE.Raycaster();
    raycaster.far = 6.5;

    function updateTooltip(p, isKassa) {
      if (!tooltip) return;
      if (heldState.active || (!p && !isKassa) || (!pointerClient.inside && !pointerLocked) || dragging) {
        tooltip.classList.remove("is-visible");
        return;
      }
      var lang = getLang();
      var txt = UI_TEXT[lang];

      tooltip.replaceChildren();
      if (isKassa) {
        var kTitle = document.createElement("b");
        kTitle.textContent = "TezSavdo Kassa #0" + (hoveredCheckoutLane || 1);
        var kHint = document.createElement("small");
        kHint.textContent = txt.checkoutAim;
        tooltip.appendChild(kTitle);
        tooltip.appendChild(kHint);
      } else {
        var st = hooks.getProductState(p.id);
        var out = st.stockLeft < p.qtyStep - 0.001;

        var top = document.createElement("div");
        top.className = "dm-tt-top";
        var nm = document.createElement("b");
        nm.textContent = p.names[lang];
        var badge = document.createElement("span");
        badge.className = "dm-tt-badge";
        badge.textContent = p.plu || p.badge;
        top.appendChild(nm);
        top.appendChild(badge);

        var priceLine = document.createElement("div");
        priceLine.className = "dm-tt-price";
        priceLine.textContent = fmtMoney(p.price) + " " + txt.uzs + (p.unit === "kg" ? "/" + txt.kg : "");
        if (p.oldPrice > p.price) {
          var old = document.createElement("s");
          old.textContent = fmtMoney(p.oldPrice);
          priceLine.appendChild(old);
        }

        var hint = document.createElement("small");
        hint.textContent = (out ? txt.outOfStock : txt.stock + ": " + fmtQty(st.stockLeft, p.unit, lang)) + (out ? "" : " · " + txt.clickGrab);

        tooltip.appendChild(top);
        tooltip.appendChild(priceLine);
        tooltip.appendChild(hint);
      }

      var cx = pointerLocked ? (wrap.clientWidth || 600) * 0.5 + 18 : pointerClient.x + 14;
      var cy = pointerLocked ? (wrap.clientHeight || 460) * 0.5 - 36 : pointerClient.y - 78;
      var tx = Math.min(Math.max(12, cx), (wrap.clientWidth || 500) - 242);
      var ty = Math.max(12, cy);
      tooltip.style.transform = "translate3d(" + Math.round(tx) + "px," + Math.round(ty) + "px,0)";
      tooltip.classList.add("is-visible");
    }

    // -------------------------------------------------------------------------
    // UNCAPPED HIGH-REFRESH RENDER LOOP (60 / 120 / 144 / 240 FPS!)
    // -------------------------------------------------------------------------
    var running = false;
    var rafId = 0;
    var prevTime = performance.now();
    // Ish faqat 3D ko'rinib turganda, tab ochiq va foydalanuvchi harakatda bo'lganda davom etadi.
    // Tekshirilmaganda: IntersectionObserver -> setActive(false), document.hidden -> visibilitychange,
    // 5 daqiqa hech qanday harakat bo'lmasa -> pauseByIdle (rAF butunlay to'xtaydi, oxirgi kadr qoladi).
    var viewportActive = true;
    var pausedByIdle = false;
    var idleTimer = 0;
    var IDLE_PAUSE_MS = 5 * 60 * 1000; // 5 daqiqa tegilmasa GPU/CPU yukini to'xtatadi
    var lastActivityAt = performance.now();
    var fpsFrames = 0;
    var fpsAccum = 0;
    var centerNDC = new THREE.Vector2(0, 0);
    var tmpHaloPos = new THREE.Vector3();

    var reflRot = new THREE.Matrix4();
    var reflEye = new THREE.Vector3();
    var reflLook = new THREE.Vector3();
    function renderReflection() {
      camera.updateMatrixWorld();
      reflEye.setFromMatrixPosition(camera.matrixWorld);
      if (reflEye.y < 0.05) return;
      reflRot.extractRotation(camera.matrixWorld);
      reflLook.set(0, 0, -1).applyMatrix4(reflRot).add(reflEye);
      // Kamera pol tekisligiga (y = 0) nisbatan ko'zgulanadi
      reflCamera.position.set(reflEye.x, -reflEye.y, reflEye.z);
      reflCamera.up.set(0, 1, 0).applyMatrix4(reflRot);
      reflCamera.up.y = -reflCamera.up.y;
      reflCamera.lookAt(reflLook.x, -reflLook.y, reflLook.z);
      reflCamera.updateMatrixWorld();
      reflCamera.projectionMatrix.copy(camera.projectionMatrix);
      reflCamera.projectionMatrixInverse.copy(camera.projectionMatrixInverse);
      reflUniforms.uReflMatrix.value
        .set(0.5, 0, 0, 0.5, 0, 0.5, 0, 0.5, 0, 0, 0.5, 0.5, 0, 0, 0, 1)
        .multiply(reflCamera.projectionMatrix)
        .multiply(reflCamera.matrixWorldInverse);
      floorMesh.visible = false;
      floorAoMesh.visible = false;
      // Birinchi shaxsda qahramon tanasi asosiy kameraga yashirin, lekin pol aksida ko'rinadi (oyoq izi ham)
      var showBodyInRefl = !!(playerRig && playerRig.group && !playerRig.group.visible);
      if (showBodyInRefl) playerRig.group.visible = true;
      renderer.setRenderTarget(reflTarget);
      renderer.render(scene, reflCamera);
      renderer.setRenderTarget(null);
      floorMesh.visible = true;
      floorAoMesh.visible = true;
      if (showBodyInRefl) playerRig.group.visible = false;
    }
    // Aks sahnani ikki marta chizadi, yakuniy ishlov to'liq ekran o'tishlarini qo'shadi: qurilma ulgurmasa
    // avval aks, yana ulgurmasa yakuniy ishlov o'chadi (qayta yoqilmaydi)
    var slowWindows = 0;
    function qualityGovernor(fps) {
      if (!reflectOn && !postOn) return;
      slowWindows = fps < 45 ? slowWindows + 1 : 0;
      if (slowWindows < 4) return;
      slowWindows = 0;
      if (reflectOn) {
        reflectOn = false;
        reflUniforms.uReflGain.value = 0;
        floorMat.specularIntensity = 1;
        reflTarget.dispose();
      } else {
        postOn = false;
        skinMark.value = 1;
        postTarget.dispose();
        aoTarget.dispose();
      }
    }

    function canRun() {
      return viewportActive && !document.hidden && !pausedByIdle;
    }
    function syncLoop() {
      if (canRun()) {
        if (!running) {
          running = true;
          prevTime = performance.now();
          if (!rafId) rafId = requestAnimationFrame(tick);
        }
      } else {
        running = false;
        if (rafId) {
          cancelAnimationFrame(rafId);
          rafId = 0;
        }
      }
    }
    function armIdleTimer() {
      if (idleTimer || document.hidden) return;
      var wait = Math.max(250, IDLE_PAUSE_MS - (performance.now() - lastActivityAt));
      idleTimer = setTimeout(function () {
        idleTimer = 0;
        if (pausedByIdle || document.hidden) return;
        if (performance.now() - lastActivityAt < IDLE_PAUSE_MS) {
          armIdleTimer();
          return;
        }
        pausedByIdle = true;
        syncLoop();
      }, wait);
    }
    function noteUserActivity(ev) {
      var now = performance.now();
      if (ev && (ev.type === "pointermove" || ev.type === "touchmove" || ev.type === "scroll") &&
          !pausedByIdle && now - lastActivityAt < 400) return;
      lastActivityAt = now;
      if (pausedByIdle) {
        pausedByIdle = false;
        armIdleTimer();
      }
      syncLoop();
      if (!idleTimer) armIdleTimer();
    }
    function onVisibilityChange() {
      if (document.hidden) {
        if (idleTimer) {
          clearTimeout(idleTimer);
          idleTimer = 0;
        }
        syncLoop();
      } else {
        lastActivityAt = performance.now();
        pausedByIdle = false;
        if (!idleTimer) armIdleTimer();
        syncLoop();
      }
    }
    ["pointerdown", "pointermove", "keydown", "wheel", "touchstart", "touchmove", "mousedown"].forEach(function (name) {
      window.addEventListener(name, noteUserActivity, { passive: true, capture: true });
    });
    window.addEventListener("scroll", noteUserActivity, { passive: true, capture: true });
    document.addEventListener("scroll", noteUserActivity, { passive: true, capture: true });
    document.addEventListener("visibilitychange", onVisibilityChange);

    function tick(now) {
      rafId = 0;
      if (!running || !canRun()) {
        running = false;
        return;
      }
      rafId = requestAnimationFrame(tick);

      var dt = Math.min(0.05, Math.max(0.0005, (now - prevTime) / 1000));
      prevTime = now;

      fpsFrames++;
      fpsAccum += dt;
      if (fpsAccum >= 0.45) {
        var fps = Math.round(fpsFrames / fpsAccum);
        if (fpsBadge) fpsBadge.textContent = fps + " FPS · 3D PBR";
        qualityGovernor(fps);
        fpsFrames = 0;
        fpsAccum = 0;
      }

      var smoothAlpha = 1 - Math.exp(-11 * dt);

      if (viewMode === "walk") {
        // First-person walking input (WASD / Arrow keys / On-screen Walk D-Pad)
        var fwdInput = (keysDown["w"] || keysDown["arrowup"] || virtualKeys["up"] ? 1 : 0) -
                       (keysDown["s"] || keysDown["arrowdown"] || virtualKeys["down"] ? 1 : 0);
        var strInput = (keysDown["d"] || keysDown["arrowright"] || virtualKeys["right"] ? 1 : 0) -
                       (keysDown["a"] || keysDown["arrowleft"] || virtualKeys["left"] ? 1 : 0);

        if (virtualKeys["turnL"]) { player.goalYaw += 1.85 * dt; player.autoGliding = false; }
        if (virtualKeys["turnR"]) { player.goalYaw -= 1.85 * dt; player.autoGliding = false; }

        var prevYaw = player.yaw;
        player.yaw += (player.goalYaw - player.yaw) * smoothAlpha;
        player.pitch += (player.goalPitch - player.pitch) * smoothAlpha;
        player.yawVel = (player.yaw - prevYaw) / dt;

        var walkSpeed = (keysDown["shift"] ? 4.1 : 2.65);
        if (fwdInput !== 0 || strInput !== 0) {
          player.autoGliding = false;
          var len = Math.hypot(fwdInput, strInput) || 1;
          var nf = fwdInput / len;
          var ns = strInput / len;
          var sinY = Math.sin(player.yaw);
          var cosY = Math.cos(player.yaw);
          // Camera forward in Three.js with Y rotation `yaw` is (-sin(yaw), 0, -cos(yaw)), right is (cos(yaw), 0, -sin(yaw))
          var stepX = (-sinY * nf + cosY * ns) * walkSpeed * dt;
          var stepZ = (-cosY * nf - sinY * ns) * walkSpeed * dt;
          var ox = player.x, oz = player.z;
          movePlayerWithSlide(stepX, stepZ);
          var moveDx = player.x - ox;
          var moveDz = player.z - oz;
          var actualDist = Math.hypot(moveDx, moveDz);
          player.speedMag = actualDist / dt;
          player.fwdVel = (moveDx * (-sinY) + moveDz * (-cosY)) / dt;
          if (!reducedMotion) player.bobPhase += actualDist * 4.4;
        } else if (player.autoGliding) {
          var gAlpha = 1 - Math.exp(-5.5 * dt);
          var nx = player.x + (player.goalX - player.x) * gAlpha;
          var nz = player.z + (player.goalZ - player.z) * gAlpha;
          var distLeft = Math.hypot(player.goalX - nx, player.goalZ - nz);
          var gDx = nx - player.x;
          var gDz = nz - player.z;
          player.speedMag = Math.hypot(gDx, gDz) / dt;
          player.fwdVel = (gDx * (-Math.sin(player.yaw)) + gDz * (-Math.cos(player.yaw))) / dt;
          if (!reducedMotion) player.bobPhase += Math.hypot(gDx, gDz) * 3.6;
          player.x = nx;
          player.z = nz;
          if (distLeft < 0.02) player.autoGliding = false;
        } else {
          player.speedMag *= Math.exp(-10 * dt);
          player.fwdVel *= Math.exp(-10 * dt);
        }

        var headBobY = (!reducedMotion && player.speedMag > 0.08) ? Math.sin(player.bobPhase * 2) * 0.018 * Math.min(1, player.speedMag / 2.4) : 0;

        // Qahramon tanasi: kamera oldida (3-shaxs) yoki yashirin, lekin pol aksi uchun baribir yangilanadi
        if (thirdPerson) {
          syncCarriedParent(true);
          var bodyLead = (carryMode === "trolley" && trolleyRig.visible) ? 0.16 : 0;
          playerRig.group.position.set(player.x - Math.sin(player.yaw) * bodyLead, 0, player.z - Math.cos(player.yaw) * bodyLead);
          playerRig.group.rotation.y = player.yaw + Math.PI;
          playerRig.group.visible = true;
        } else {
          syncCarriedParent(false);
          playerRig.group.position.set(player.x, 0, player.z);
          playerRig.group.rotation.y = player.yaw + Math.PI;
          playerRig.group.visible = false;
          setPlayerBodyVisible(true);
        }
        updatePlayerBody(dt);

        if (thirdPerson) {
          // Orqadan kuzatuvchi kamera: yelka ustidan siljish + kollayder bilan qisqaruvchi "boom"
          var camPitch = Math.max(-0.56, Math.min(0.46, player.pitch));
          var cosP = Math.cos(camPitch), sinP = Math.sin(camPitch);
          var fwdX = -Math.sin(player.yaw) * cosP, fwdY = sinP, fwdZ = -Math.cos(player.yaw) * cosP;
          var rightX = Math.cos(player.yaw), rightZ = -Math.sin(player.yaw);
          var pivotY = 1.52 + headBobY * 0.5;
          var shoulder = 0.34;
          if (cameraSpotBlocked(player.x + rightX * shoulder, player.z + rightZ * shoulder, 0.16)) shoulder = 0;
          var boomDist = PLAYER_CAM_DIST;
          var camSteps = 12;
          for (var bs = 1; bs <= camSteps; bs++) {
            var bt = (bs / camSteps) * PLAYER_CAM_DIST;
            var bx = player.x - fwdX * bt + rightX * shoulder;
            var bz = player.z - fwdZ * bt + rightZ * shoulder;
            var by = pivotY - fwdY * bt + 0.16;
            if (by < 0.34 || by > 4.15 || cameraSpotBlocked(bx, bz, 0.17)) {
              boomDist = Math.max(0, ((bs - 1) / camSteps) * PLAYER_CAM_DIST - 0.04);
              break;
            }
          }
          var camY = pivotY - fwdY * boomDist + 0.16;
          if (camY < 0.34) camY = 0.34;
          if (camY > 4.15) camY = 4.15;
          camera.position.set(player.x - fwdX * boomDist + rightX * shoulder, camY, player.z - fwdZ * boomDist + rightZ * shoulder);
          camera.rotation.set(camPitch, player.yaw, 0, "YXZ");
          setPlayerBodyVisible(boomDist > 0.98);
        } else {
          camera.position.set(player.x, EYE_HEIGHT + headBobY, player.z);
          camera.rotation.set(player.pitch, player.yaw, 0, "YXZ");
        }

        syncCarryVisibility();
        if (!thirdPerson) {
          // Natural physical sway & drop-bounce on the carried 3D shopping basket (birinchi shaxs)!
          var swayX = (!reducedMotion ? Math.cos(player.bobPhase) * 0.010 * Math.min(1, player.speedMag / 2.4) : 0) - Math.max(-0.03, Math.min(0.03, player.yawVel * 0.008));
          var swayY = (!reducedMotion ? Math.abs(Math.sin(player.bobPhase)) * -0.012 * Math.min(1, player.speedMag / 2.4) : 0) - basketBump * 0.035;
          carriedRig.position.x += (basketRestPos.x + swayX - carriedRig.position.x) * smoothAlpha;
          carriedRig.position.y += (basketRestPos.y + swayY - carriedRig.position.y) * smoothAlpha;
          carriedRig.position.z = basketRestPos.z;
        }
        if (carryMode === "trolley" && trolleyRig.visible) {
          // Grounded floor-rolling shopping trolley ahead of player (never lifts or crams into chest!)
          var cartFx = -Math.sin(player.yaw);
          var cartFz = -Math.cos(player.yaw);
          var cartRx = Math.cos(player.yaw);
          var cartRz = -Math.sin(player.yaw);
          var walkingF = Math.min(1, player.speedMag / 2.4);
          var cartSway = (!reducedMotion ? Math.sin(player.bobPhase * 0.62) * 0.015 * walkingF : 0);
          var cartLead = thirdPerson ? 1.06 : TROLLEY_DIST;
          var tryDists = thirdPerson ? [0.94, 0.84] : [1.34, 1.24];
          var cartTx = player.x + cartFx * cartLead + cartRx * cartSway;
          var cartTz = player.z + cartFz * cartLead + cartRz * cartSway;
          if (isTrolleyBlocked(cartTx, cartTz)) {
            var foundClear = false;
            for (var tdi = 0; tdi < tryDists.length; tdi++) {
              var cxTry = player.x + cartFx * tryDists[tdi];
              var czTry = player.z + cartFz * tryDists[tdi];
              if (!isTrolleyBlocked(cxTry, czTry)) {
                cartTx = cxTry;
                cartTz = czTry;
                foundClear = true;
                break;
              }
            }
            if (!foundClear) {
              cartTx = trolleyRig.position.x;
              cartTz = trolleyRig.position.z;
            }
          }
          if (Math.hypot(cartTx - trolleyRig.position.x, cartTz - trolleyRig.position.z) > 3.5) {
            trolleyRig.position.set(cartTx, 0, cartTz);
            trolleyRig.rotation.y = player.yaw;
          } else {
            var followA = 1 - Math.exp(-10 * dt);
            var nextCx = trolleyRig.position.x + (cartTx - trolleyRig.position.x) * followA;
            var nextCz = trolleyRig.position.z + (cartTz - trolleyRig.position.z) * followA;
            if (!isTrolleyBlocked(nextCx, trolleyRig.position.z)) trolleyRig.position.x = nextCx;
            if (!isTrolleyBlocked(trolleyRig.position.x, nextCz)) trolleyRig.position.z = nextCz;
            var dyawC = player.yaw - trolleyRig.rotation.y;
            dyawC = Math.atan2(Math.sin(dyawC), Math.cos(dyawC));
            trolleyRig.rotation.y += dyawC * (1 - Math.exp(-10 * dt));
          }
          trolleyRig.position.y = 0;
          trolleyRig.rotation.x = 0;
          // Tires spin forward/backward independently of the upright chrome caster forks!
          var wheelRoll = -(player.fwdVel * dt) / 0.06;
          for (var twi = 0; twi < trolleyWheelGroups.length; twi++) {
            trolleyWheelGroups[twi].rotation.x += wheelRoll;
          }
        }
        basketBump = Math.max(0, basketBump - dt * 5.5);
      } else {
        var camAlpha = 1 - Math.exp(-8.5 * dt);
        orbit.pos.lerp(orbit.goalPos, camAlpha);
        orbit.target.lerp(orbit.goalTarget, camAlpha);
        camera.position.copy(orbit.pos);
        camera.lookAt(orbit.target);
        // Umumiy ko'rinishda qahramon ham zalda turadi (kamera juda yaqin bo'lsa ko'rinmaydi)
        var bodyNear = Math.hypot(player.x - camera.position.x, player.z - camera.position.z) < 2.6;
        playerRig.group.position.set(player.x, 0, player.z);
        playerRig.group.rotation.y = player.yaw + Math.PI;
        playerRig.group.visible = !bodyNear;
        setPlayerBodyVisible(true);
        updatePlayerBody(dt);
      }

      // Avtomatik suriladigan eshiklar: o'yinchi yoki xaridor yaqinlashsa ochiladi
      var nearDoor = (player.x > DOOR_X_MIN - 0.7 && player.x < DOOR_X_MAX + 0.7 &&
                      player.z > FRONT_Z - 3.6 && player.z < FRONT_Z + 3.0) ? 1 : 0;
      var doorTarget = Math.max(nearDoor, simDoorOpen || 0);
      doorOpen += (doorTarget - doorOpen) * (1 - Math.exp(-5 * dt));
      doorLeaves[0].position.x = 0.65 - 1.2 * doorOpen;
      doorLeaves[1].position.x = 1.95 + 1.2 * doorOpen;
      // Tashqariga chiqish / qaytib kirish hodisasi
      var nowOutside = player.z > FRONT_Z + 0.55;
      if (nowOutside !== isOutsideState) {
        isOutsideState = nowOutside;
        if (hooks.onOutsideChange) hooks.onOutsideChange(isOutsideState);
      }
      // Ko'cha mashinalari (GLB) faqat tashqariga qaralganda yoki eshikka yaqinlashganda yuklanadi;
      // do'kon ichida yurganda 4,4 MB model birinchi yuklanishni band qilmaydi.
      if (!liteGpu && (nowOutside || player.z > FRONT_Z - 0.9 ||
          (player.z > FRONT_Z - 2.2 && -Math.cos(player.yaw) > 0.2 && player.x > DOOR_X_MIN - 2.2 && player.x < DOOR_X_MAX + 2.2))) {
        loadExteriorCars();
      }

      // Held 3D Product in Right Hand (smooth arrival + interactive 360° spin)
      if (heldState.active && heldState.mesh) {
        heldState.lerpT = Math.min(1, heldState.lerpT + dt * 4.5);
        var ease = 1 - Math.pow(1 - heldState.lerpT, 3);
        if (heldState.autoSpin && !reducedMotion) {
          heldState.rotY += dt * 0.85;
        }
        if (heldState.inWorld) {
          playerHeldWorldPos(pRigTmp2);
          heldState.mesh.position.lerpVectors(heldState.startWorld, pRigTmp2, ease);
          heldState.mesh.rotation.set(heldState.rotX * 0.65, heldState.rotY + player.yaw, 0, "YXZ");
        } else {
          inspectRig.position.lerpVectors(heldState.startLocal, inspectRestPos, ease);
          heldState.mesh.rotation.set(heldState.rotX, heldState.rotY, 0);
        }
      }

      // World-space parabolic flyers (shelf/hand -> carried basket or trolley!)
      for (var fi = worldFlyers.length - 1; fi >= 0; fi--) {
        var fl = worldFlyers[fi];
        fl.t += dt * fl.speed;
        if (fl.t >= 1) {
          scene.remove(fl.mesh);
          if (fl.onDone) fl.onDone();
          worldFlyers.splice(fi, 1);
          continue;
        }
        var u = 1 - fl.t;
        var midX = (fl.start.x + fl.end.x) * 0.5;
        var midY = Math.max(fl.start.y, fl.end.y) + fl.arc;
        var midZ = (fl.start.z + fl.end.z) * 0.5;
        fl.mesh.position.set(
          u * u * fl.start.x + 2 * u * fl.t * midX + fl.t * fl.t * fl.end.x,
          u * u * fl.start.y + 2 * u * fl.t * midY + fl.t * fl.t * fl.end.y,
          u * u * fl.start.z + 2 * u * fl.t * midZ + fl.t * fl.t * fl.end.z
        );
        fl.mesh.rotation.y += dt * 5.0;
        fl.mesh.scale.multiplyScalar(1 - dt * 0.35);
      }

      // Raycast aim / hover detection (cursor when inside canvas, center reticle fallback in walk mode)
      var activeHoverProduct = null;
      var hoveredBackFace = false;
      hoveredCheckout = false;
      if ((pointerClient.inside || pointerLocked || viewMode === "walk") && !dragging && !heldState.active) {
        var aimVec = (pointerLocked || !pointerClient.inside) ? centerNDC : pointerNDC;
        raycaster.setFromCamera(aimVec, camera);
        var hits = raycaster.intersectObjects(pickables, false);
        if (hits.length > 0) {
          var hitObj = hits[0].object;
          if (hitObj.userData.isCheckout) {
            hoveredCheckout = true;
            hoveredCheckoutLane = hitObj.userData.laneNum || 1;
            hoveredId = null;
            dom.style.cursor = "pointer";
          } else {
            var pid = hitObj.userData.productId;
            hoveredId = pid;
            hoveredBackFace = !!hitObj.userData.isBackFace;
            activeHoverProduct = productNodes[pid] ? productNodes[pid].product : null;
            dom.style.cursor = "pointer";
          }
        } else {
          hoveredId = null;
          dom.style.cursor = "grab";
        }
      } else {
        hoveredId = null;
        dom.style.cursor = heldState.active ? (dragging ? "grabbing" : "grab") : (dragging ? "grabbing" : "grab");
      }

      if (crosshair) {
        crosshair.classList.toggle("is-aimed", !!(hoveredId || hoveredCheckout));
      }

      var targetHighlight = hoveredId || externalHighlightId;
      var haloTargetGroup = null;
      var liftAlpha = 1 - Math.exp(-14 * dt);

      for (var pi = 0; pi < PRODUCTS.length; pi++) {
        var pItem = PRODUCTS[pi];
        var node = productNodes[pItem.id];
        if (!node) continue;
        var want = pItem.id === targetHighlight ? 1 : 0;
        if (want === 0 && node.hoverT < 0.001) {
          if (node.hoverT !== 0) {
            node.hoverT = 0;
            node.group.position.y = node.baseY;
            if (node.backGroup) node.backGroup.position.y = node.baseY;
          }
          continue;
        }
        node.hoverT += (want - node.hoverT) * liftAlpha;
        var liftedY = node.baseY + node.hoverT * 0.045;
        node.group.position.y = liftedY;
        if (node.backGroup) node.backGroup.position.y = liftedY;
        if (want) haloTargetGroup = (hoveredBackFace && node.backGroup) ? node.backGroup : node.group;
      }

      if (haloTargetGroup) {
        haloTargetGroup.getWorldPosition(tmpHaloPos);
        haloRing.position.set(tmpHaloPos.x, tmpHaloPos.y + 0.015, tmpHaloPos.z);
        haloMat.opacity += (0.85 - haloMat.opacity) * liftAlpha;
        haloRing.rotation.z += dt * 1.8;
      } else {
        haloMat.opacity += (0 - haloMat.opacity) * liftAlpha;
      }

      updateTooltip(activeHoverProduct, hoveredCheckout);

      if (laserPulse > 0.005) {
        laserMat.opacity = laserPulse * 0.85;
        laserPlane.scale.y = 0.6 + laserPulse * 0.7;
        laserPulse = Math.max(0, laserPulse - dt * 3.2);
      } else {
        laserMat.opacity = 0;
      }

      if (receiptPop > 0.01) {
        var grow = 1 - Math.exp(-8 * dt);
        for (var ri = 0; ri < paperReceipts.length; ri++) {
          var pr = paperReceipts[ri];
          pr.scale.y += (1 - pr.scale.y) * grow;
          pr.position.y = 0.98 + pr.scale.y * 0.11;
        }
        receiptPop = Math.max(0, receiptPop - dt * 0.35);
      }

      updateStorePeople(dt);
      if (simOn) updateSim(dt);
      renderer.shadowMap.needsUpdate = true; // soya xaritasi kadrga bir marta (aks o'tishida qayta chizilmaydi)
      if (reflectOn) renderReflection();
      if (!postOn) {
        renderer.render(scene, camera);
        return;
      }
      renderer.setRenderTarget(postTarget);
      renderer.render(scene, camera);
      aoMat.uniforms.uProj.value.set(camera.projectionMatrix.elements[0], camera.projectionMatrix.elements[5]);
      postQuad.material = aoMat;
      renderer.setRenderTarget(aoTarget);
      renderer.render(postQuad, postCam);
      postQuad.material = postMat;
      postMat.uniforms.uTime.value = (now * 0.001) % 7;
      renderer.setRenderTarget(null);
      renderer.render(postQuad, postCam);
    }

    armIdleTimer();
    syncLoop();

    return {
      setCameraPreset: setCameraPreset,
      focusProductBriefly: focusProductBriefly,
      holdProductInHand: holdProductInHand,
      releaseHeldToShelf: releaseHeldToShelf,
      onProductAdded: onProductAdded,
      onCheckoutPrinted: onCheckoutPrinted,
      syncStockVisuals: syncStockVisuals,
      syncCarriedBasket: syncCarriedBasket,
      updatePosDisplay: updatePosDisplay,
      refreshLocale: paintSigns,
      refreshTheme: refreshTheme,
      togglePointerLock: togglePointerLock,
      setThirdPerson: setThirdPerson,
      toggleThirdPerson: toggleThirdPerson,
      goToEntrance: goToEntrance,
      goToCheckout: goToCheckout,
      setCarryMode: setCarryMode,
      setVirtualKey: setVirtualKey,
      interactAimed: interactAimed,
      resize: resize,
      highlightProduct: function (id) {
        externalHighlightId = id;
      },
      setActive: function (active) {
        active = !!active;
        if (active === viewportActive) return;
        viewportActive = active;
        if (active) {
          lastActivityAt = performance.now();
          pausedByIdle = false;
          if (!idleTimer) armIdleTimer();
        }
        syncLoop();
      }
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initDemoMarket);
  } else {
    initDemoMarket();
  }
})();
