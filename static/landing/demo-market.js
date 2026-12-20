/* TezSavdo 3D Virtual Demo Market — First-Person Walkthrough, Carried 3D Basket,
 * 3D Product Hand-Inspection, Fullscreen Arena & Live POS / E-POS / 1C Flow (120+ FPS).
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
      pos: [-4.52, 1.96, -1.75],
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
      pos: [-4.52, 1.96, -0.35],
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
      pos: [-4.52, 1.26, -1.75],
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
      pos: [-4.52, 1.26, -0.35],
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
      pos: [-1.15, 1.72, -1.75],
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
      pos: [0.05, 1.72, -1.75],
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
      pos: [-1.15, 1.12, -1.75],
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
      pos: [0.05, 1.12, -1.75],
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
      pos: [-0.55, 0.56, -1.75],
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
  // (demo ma'lumotlari — 1C/backendga yozilmaydi)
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
    [1.12, 1.72, 0.56].forEach(function (y) {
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
    [1.26, 1.96].forEach(function (y) {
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
      receiptSync: "1C SINXRON: OK",
      receiptFiscal: "E-POS: IMZOLANDI",
      pay_cash: "Naqd pul",
      pay_card: "Plastik karta",
      pay_bonus: "Keshbek bonus (-5%)",
      signs: ["01 · SUT VA ICHIMLIK", "02 · CHOY VA BAKALEYA", "03 · NON VA TAROZI PLU", "04 · TEZSAVDO KASSA",
              "05 · OZIQ-OVQAT", "06 · KONSERVA", "07 · ICHIMLIKLAR", "08 · UY BUYUMLARI"],
      entrance: "XUSH KELIBSIZ · TEZSAVDO SUPERMARKET",
      posScreenTitle: "NAQDSAVDO POS",
      posItems: "Korzinkada",
      posTotal: "JAMI TO'LOV",
      fpsUnlockHint: "Sichqoncha rejimi faol (chiqish: Esc)",
      basketLabel: "Savat", trolleyLabel: "Aravacha"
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
      receiptSync: "1С СИНХР.: OK",
      receiptFiscal: "E-POS: ПОДПИСАН",
      pay_cash: "Наличные",
      pay_card: "Банковская карта",
      pay_bonus: "Кешбэк бонус (-5%)",
      signs: ["01 · МОЛОКО И НАПИТКИ", "02 · ЧАЙ И БАКАЛЕЯ", "03 · ПЕКАРНЯ И ВЕСЫ PLU", "04 · КАССА TEZSAVDO",
              "05 · ПРОДУКТЫ", "06 · КОНСЕРВЫ", "07 · НАПИТКИ", "08 · ХОЗТОВАРЫ"],
      entrance: "ДОБРО ПОЖАЛОВАТЬ · TEZSAVDO СУПЕРМАРКЕТ",
      posScreenTitle: "NAQDSAVDO POS",
      posItems: "В корзине",
      posTotal: "К ОПЛАТЕ",
      fpsUnlockHint: "Управление мышью активно (выход: Esc)",
      basketLabel: "Корзина", trolleyLabel: "Тележка"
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
      receiptSync: "1C SYNC: OK",
      receiptFiscal: "E-POS: SIGNED",
      pay_cash: "Cash",
      pay_card: "Bank card",
      pay_bonus: "Cashback bonus (-5%)",
      signs: ["01 · DAIRY & DRINKS", "02 · TEA & GROCERY", "03 · BAKERY & SCALE PLU", "04 · TEZSAVDO POS",
              "05 · GROCERY", "06 · CANNED GOODS", "07 · DRINKS", "08 · HOUSEHOLD"],
      entrance: "WELCOME · TEZSAVDO SUPERMARKET",
      posScreenTitle: "NAQDSAVDO POS",
      posItems: "In basket",
      posTotal: "TOTAL DUE",
      fpsUnlockHint: "Mouse look active (press Esc to release)",
      basketLabel: "Basket", trolleyLabel: "Trolley"
    }
  };

  // First-person human walk waypoints (eye height y = 1.64m) + panoramic overview
  var WALK_WAYPOINTS = {
    walk:     { x: 0, z: 16.2, yaw: 0.0, pitch: -0.05 },       // kirish eshigi oldida, zalga qarab
    chiller:  { x: -17.8, z: 8.2, yaw: 1.56, pitch: -0.04 },  // chap devor sovutgichi
    gondola:  { x: -3.4, z: 7.68, yaw: -1.08, pitch: -0.06 },  // yo'lak bo'ylab polkalar
    bakery:   { x: 2.85, z: 1.35,  yaw: 0.02, pitch: -0.22 },  // non va meva oroli
    checkout: { x: 7.2, z: 17.3, yaw: -0.9, pitch: -0.15 }     // katta kassa liniyasi (yon tomondan, navbat bilan)
  };

  var OVERVIEW_CAM = { pos: [0, 2.85, 17.15], target: [0, 1.15, 0] };

  // Store furniture AABB colliders [minX, maxX, minZ, maxZ] (expanded by player radius 0.38m)
  var COLLIDERS = [
    [-5.60, -3.92, -2.85, 0.78],   // eski chap sovutgich
    [-1.98, 0.88, -2.22, -1.16],   // eski markaziy gondola
    [1.82, 3.92, -1.78, 0.46],     // eski non/meva oroli
    [1.95, 6.05, 14.15, 15.95],    // Kassa #1 (orasida 1.9 m o'tish yo'lagi ochiq)
    [7.95, 12.05, 14.15, 15.95],   // Kassa #2
    [13.95, 18.05, 14.15, 15.95],  // Kassa #3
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

  var ROOM_BOUNDS = { minX: -21.2, maxX: 21.2, minZ: -9.2, maxZ: 17.7 };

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
      activePreset: "walk",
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
      if (receiptBox) receiptBox.hidden = true;
      renderQuickShelf();
      renderCart();
      renderInspectHud();
      if (state.engine) {
        state.engine.syncStockVisuals();
        state.engine.syncCarriedBasket([]);
        state.engine.updatePosDisplay(computeTotals());
      }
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
      document.body.classList.toggle("dm-body-fs", arena.classList.contains("is-pseudo-fs"));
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
        if (state.isFullscreen) setFsDrawer(false);
        if (state.engine) state.engine.setCameraPreset("walk");
        setActiveCamButton("walk");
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
      }
    });

    // Boot 3D WebGL Engine lazily
    function boot3D(initialCam) {
      if (state.engine || state.loading3d) return;
      state.loading3d = true;
      if (fpsBadge) fpsBadge.textContent = UI_TEXT[getLang()].loading3d;

      import("/static/vendor/three.module.min.js")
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
            onModeChanged: function (modeKey) {
              setActiveCamButton(modeKey);
            }
          });
          if (poster) poster.classList.add("is-hidden");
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
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.08;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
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

    // Studio PBR Environment (0 KB HDR download)
    (function buildEnvironment() {
      var envScene = new THREE.Scene();
      var boxGeo = new THREE.BoxGeometry(1, 1, 1);
      var roomMat = new THREE.MeshStandardMaterial({ color: 0xd8dee6, roughness: 0.85, side: THREE.BackSide });
      var room = new THREE.Mesh(boxGeo, roomMat);
      room.scale.set(44, 16, 28);
      room.position.set(0, 6, 4);
      envScene.add(room);

      function addLightPanel(x, y, z, sx, sy, sz, hex, intensity) {
        var m = new THREE.MeshBasicMaterial({ color: hex });
        m.color.multiplyScalar(intensity);
        var mesh = new THREE.Mesh(boxGeo, m);
        mesh.position.set(x, y, z);
        mesh.scale.set(sx, sy, sz);
        envScene.add(mesh);
      }

      for (var lpx = -18; lpx <= 18; lpx += 6) {
        addLightPanel(lpx, 11.5, 4, 1.6, 0.12, 24, lpx % 12 === 0 ? 0xffffff : 0xfff7ed, lpx % 12 === 0 ? 26 : 21);
      }
      addLightPanel(-21, 5.0, -2, 0.2, 4.5, 8, 0xbae6fd, 14);
      addLightPanel(21, 5.0, 2, 0.2, 4.5, 8, 0xfef3c7, 13);
      addLightPanel(0, 6.0, 17.5, 18, 4.5, 0.2, 0xe0f2fe, 12);

      var pmrem = new THREE.PMREMGenerator(renderer);
      var envRT = pmrem.fromScene(envScene, 0.035);
      scene.environment = envRT.texture;
      boxGeo.dispose();
      roomMat.dispose();
      pmrem.dispose();
    })();

    var hemiLight = new THREE.HemisphereLight(0xf8fafc, 0xcbd5e1, 0.92);
    scene.add(hemiLight);

    var keyLight = new THREE.DirectionalLight(0xfffcf5, 1.42);
    keyLight.position.set(5.5, 11.5, 10.5);
    keyLight.target.position.set(0, 0, 5.5);
    keyLight.castShadow = true;
    var shadowRes = (window.innerWidth && window.innerWidth < 768) ? 1024 : 2048;
    keyLight.shadow.mapSize.set(shadowRes, shadowRes);
    keyLight.shadow.camera.left = -24;
    keyLight.shadow.camera.right = 24;
    keyLight.shadow.camera.top = 20;
    keyLight.shadow.camera.bottom = -18;
    keyLight.shadow.camera.near = 2;
    keyLight.shadow.camera.far = 36;
    keyLight.shadow.bias = -0.00045;
    keyLight.shadow.normalBias = 0.025;
    scene.add(keyLight);
    scene.add(keyLight.target);

    // Subtle cool daylight fill streaming from the panoramic entrance glass
    var entranceFillLight = new THREE.DirectionalLight(0xdbeafe, 0.42);
    entranceFillLight.position.set(-2.5, 4.8, 19.5);
    scene.add(entranceFillLight);

    var chillerLight = new THREE.PointLight(0x7dd3fc, 2.2, 7.5, 1.8);
    chillerLight.position.set(-3.8, 2.3, -1.0);
    scene.add(chillerLight);

    var bakeryLight = new THREE.PointLight(0xfdba74, 2.1, 7.0, 1.8);
    bakeryLight.position.set(2.85, 2.5, -0.6);
    scene.add(bakeryLight);

    // -------------------------------------------------------------------------
    // Floor + Walls + Storefront Entrance Glass Doors + Ceiling
    // -------------------------------------------------------------------------
    var floorCanvas = document.createElement("canvas");
    floorCanvas.width = 1024;
    floorCanvas.height = 1024;
    var floorTexture = new THREE.CanvasTexture(floorCanvas);
    floorTexture.colorSpace = THREE.SRGBColorSpace;
    floorTexture.anisotropy = maxAniso;

    function paintFloor(isDark) {
      var ctx = floorCanvas.getContext("2d");
      var w = 1024, h = 1024;
      ctx.fillStyle = isDark ? "#232d35" : "#dedad0";
      ctx.fillRect(0, 0, w, h);

      var step = 32;
      for (var gy = 0; gy < 32; gy++) {
        for (var gx = 0; gx < 32; gx++) {
          var tone = ((gx * 7 + gy * 13) % 5) - 2;
          if (isDark) {
            var baseD = 30 + tone;
            ctx.fillStyle = "rgb(" + baseD + "," + (baseD + 7) + "," + (baseD + 12) + ")";
          } else {
            var baseL = 238 + tone * 2;
            ctx.fillStyle = "rgb(" + baseL + "," + (baseL - 2) + "," + (baseL - 7) + ")";
          }
          ctx.fillRect(gx * step + 0.75, gy * step + 0.75, step - 1.5, step - 1.5);
        }
      }

      // Subtle walkway guide lanes aligned with the 44x28m supermarket hall
      ctx.strokeStyle = isDark ? "rgba(63,192,212,0.14)" : "rgba(13,116,144,0.12)";
      ctx.lineWidth = 4;
      ctx.setLineDash([18, 14]);
      ctx.strokeRect(86, 148, 852, 740);
      ctx.setLineDash([]);

      // Baked Soft Ambient Occlusion shadows under all fixtures
      function aoRect(worldX, worldZ, widthM, depthM, alpha) {
        var cx = ((worldX + 22) / 44) * w;
        var cy = ((worldZ + 10) / 28) * h;
        var rw = (widthM / 44) * w;
        var rh = (depthM / 28) * h;
        ctx.save();
        ctx.filter = "blur(18px)";
        ctx.fillStyle = "rgba(5, 10, 14, " + alpha + ")";
        ctx.fillRect(cx - rw / 2, cy - rh / 2, rw, rh);
        ctx.restore();
      }

      aoRect(-4.65, -1.05, 1.35, 3.6, isDark ? 0.68 : 0.34);
      aoRect(-0.55, -1.75, 2.75, 1.05, isDark ? 0.65 : 0.32);
      aoRect(2.85, -0.65, 2.05, 2.15, isDark ? 0.62 : 0.29);
      // Yangi savdo zali: 3 qator gondola, devor sovutgichlari va kassa liniyasi
      [6, 9, 12].forEach(function (rowZ) {
        aoRect(0, rowZ - 0.32, 37, 1.5, isDark ? 0.55 : 0.26);
      });
      aoRect(-21.0, 5.0, 1.5, 19.0, isDark ? 0.55 : 0.28);
      aoRect(21.0, 5.0, 1.5, 19.0, isDark ? 0.55 : 0.28);
      aoRect(0, 15.1, 26, 2.2, isDark ? 0.6 : 0.3);

      floorTexture.needsUpdate = true;
    }

    // Porcelain tile roughness + micro-grout bump map for photorealistic ceiling LED reflections
    var floorRoughCanvas = document.createElement("canvas");
    floorRoughCanvas.width = 256;
    floorRoughCanvas.height = 256;
    (function drawFloorRough() {
      var rc = floorRoughCanvas.getContext("2d");
      rc.fillStyle = "#d8d8d8"; // matte grout lines
      rc.fillRect(0, 0, 256, 256);
      var st = 64;
      for (var ry = 0; ry < 4; ry++) {
        for (var rx = 0; rx < 4; rx++) {
          var v = 42 + ((rx * 13 + ry * 7) % 14); // glossy polished porcelain tiles
          rc.fillStyle = "rgb(" + v + "," + v + "," + v + ")";
          rc.fillRect(rx * st + 2, ry * st + 2, st - 4, st - 4);
        }
      }
    })();
    var floorRoughTex = new THREE.CanvasTexture(floorRoughCanvas);
    floorRoughTex.wrapS = THREE.RepeatWrapping;
    floorRoughTex.wrapT = THREE.RepeatWrapping;
    floorRoughTex.repeat.set(8, 8);
    floorRoughTex.anisotropy = maxAniso;

    var floorMat = new THREE.MeshStandardMaterial({
      map: floorTexture,
      roughnessMap: floorRoughTex,
      bumpMap: floorRoughTex,
      bumpScale: 0.005,
      roughness: 0.88,
      metalness: 0.06,
      envMapIntensity: 1.12
    });
    var floorMesh = new THREE.Mesh(new THREE.PlaneGeometry(44, 28), floorMat);
    floorMesh.rotation.x = -Math.PI / 2;
    floorMesh.position.set(0, 0, 4);
    floorMesh.receiveShadow = true;
    scene.add(floorMesh);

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
    var ceilingMat = new THREE.MeshStandardMaterial({ color: 0x1a2228, roughness: 0.9 });
    var darkMetalMat = new THREE.MeshStandardMaterial({ color: 0x1e262c, roughness: 0.30, metalness: 0.74 });
    var steelMat = new THREE.MeshStandardMaterial({ color: 0xcbd5e1, roughness: 0.20, metalness: 0.90 });
    var oakMat = new THREE.MeshStandardMaterial({ map: oakTex, bumpMap: oakTex, bumpScale: 0.01, color: 0xd4a472, roughness: 0.52, metalness: 0.04 });
    var brassMat = new THREE.MeshStandardMaterial({ color: 0xc98b2e, roughness: 0.24, metalness: 0.86 });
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

    // Ceiling & all 4 perimeter walls (real enclosed supermarket hall when looking 360°!)
    var ceilingMesh = new THREE.Mesh(new THREE.PlaneGeometry(44, 28), ceilingMat);
    ceilingMesh.rotation.x = Math.PI / 2;
    ceilingMesh.position.set(0, 4.12, 4);
    scene.add(ceilingMesh);

    var backWall = new THREE.Mesh(new THREE.BoxGeometry(44, 4.2, 0.2), wallMat);
    backWall.position.set(0, 2.1, -9.6);
    scene.add(backWall);

    var leftWall = new THREE.Mesh(new THREE.BoxGeometry(0.2, 4.2, 28), wallMat);
    leftWall.position.set(-21.6, 2.1, 4);
    scene.add(leftWall);

    var rightWall = new THREE.Mesh(new THREE.BoxGeometry(0.2, 4.2, 28), wallMat);
    rightWall.position.set(21.6, 2.1, 4);
    scene.add(rightWall);

    // Front Storefront Entrance Wall + Panoramic Glass Doors (behind player at z = 18)
    var frontHeader = new THREE.Mesh(new THREE.BoxGeometry(43.0, 1.3, 0.22), darkMetalMat);
    frontHeader.position.set(0, 3.55, 18.0);
    scene.add(frontHeader);

    [-12.5, 12.5].forEach(function (fx) {
      var sideWall = new THREE.Mesh(new THREE.BoxGeometry(19.0, 2.9, 0.2), wallMat);
      sideWall.position.set(fx, 1.45, 18.0);
      scene.add(sideWall);
    });

    var entranceGlass = new THREE.Mesh(new THREE.BoxGeometry(5.2, 2.85, 0.05), glassMat);
    entranceGlass.position.set(0, 1.42, 18.0);
    scene.add(entranceGlass);

    // Outdoor daylight sky & street horizon visible through entrance glass doors
    var skyCanvas = document.createElement("canvas");
    skyCanvas.width = 256;
    skyCanvas.height = 128;
    var skyTex = new THREE.CanvasTexture(skyCanvas);
    skyTex.colorSpace = THREE.SRGBColorSpace;
    function paintOutdoorSky(isDark) {
      var sc = skyCanvas.getContext("2d");
      var g = sc.createLinearGradient(0, 0, 0, 128);
      if (isDark) {
        g.addColorStop(0, "#0b192c");
        g.addColorStop(0.62, "#1c334a");
        g.addColorStop(0.65, "#232a32");
        g.addColorStop(1, "#14191f");
      } else {
        g.addColorStop(0, "#7dd3fc");
        g.addColorStop(0.58, "#e0f2fe");
        g.addColorStop(0.62, "#cbd5e1");
        g.addColorStop(1, "#94a3b8");
      }
      sc.fillStyle = g;
      sc.fillRect(0, 0, 256, 128);
      // Soft distant building silhouettes
      sc.fillStyle = isDark ? "#0f1c2b" : "#94a3b8";
      [[10, 48, 34, 34], [52, 36, 42, 46], [112, 44, 38, 38], [164, 32, 48, 50], [218, 50, 32, 32]].forEach(function (b) {
        sc.fillRect(b[0], b[1], b[2], b[3]);
      });
      skyTex.needsUpdate = true;
    }
    paintOutdoorSky(false);
    var outdoorBackdrop = new THREE.Mesh(
      new THREE.PlaneGeometry(7.2, 3.3),
      new THREE.MeshBasicMaterial({ map: skyTex, side: THREE.DoubleSide })
    );
    outdoorBackdrop.position.set(0, 1.55, 18.65);
    scene.add(outdoorBackdrop);

    [-2.6, 0, 2.6].forEach(function (fx) {
      var doorFrameMid = new THREE.Mesh(new THREE.BoxGeometry(0.06, 2.85, 0.09), darkMetalMat);
      doorFrameMid.position.set(fx, 1.42, 18.0);
      scene.add(doorFrameMid);
    });

    var welcomeMat = new THREE.Mesh(
      new THREE.BoxGeometry(5.2, 0.015, 1.8),
      new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.88 })
    );
    welcomeMat.position.set(0, 0.008, 17.05);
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
      // TezSavdo belgisi — plitka ichida (shakl static/landing/tezsavdo.svg bilan bir xil, 64 birlik)
      c.save();
      c.translate(22, 26);
      c.scale(76 / 64, 76 / 64);
      c.fillStyle = "#ffffff";
      c.fill(new Path2D("M15.5 14.5H52L49.5 22H13zM29 22h11l-4.5 10.5h9L24.5 54l5-15.5h-9z"));
      c.fillStyle = "#6fdef0";
      c.beginPath(); c.arc(46.5, 48, 4.3, 0, Math.PI * 2); c.fill();
      c.restore();
      c.textAlign = "left";
      c.font = "700 44px system-ui, sans-serif";
      c.fillStyle = "#ffffff";
      c.fillText("Tez", 118, 74);
      var tezW = c.measureText("Tez").width;
      c.fillStyle = "#3fc0d4";
      c.fillText("Savdo Market", 118 + tezW, 74, 380 - tezW);
      c.font = "600 16px monospace";
      c.fillStyle = "#94a3b8";
      c.fillText("POS · 1C SYNC · E-POS · MXMANAGER", 120, 102);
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

    // Ceiling Linear LED Fixtures
    var ledMat = new THREE.MeshBasicMaterial({ color: 0xf8fafc });
    for (var lx = -18; lx <= 18; lx += 6) {
      for (var lz = 0; lz <= 16; lz += 5.4) {
        var ledHousing = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.06, 4.1), darkMetalMat);
        ledHousing.position.set(lx, 4.02, lz);
        scene.add(ledHousing);
        var ledStrip = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.02, 3.9), ledMat);
        ledStrip.position.set(lx, 3.98, lz);
        scene.add(ledStrip);
      }
    }

    // Hanging Department Signboards
    var signEntries = [];
    var signCoords = [
      [-4.22, 3.12, -1.05, Math.PI / 2],
      [-0.55, 3.05, -1.75, 0],
      [2.85, 3.05, -0.65, 0],
      [12.0, 3.05, 13.9, 0],
      [-12, 3.15, 5.55, 0],
      [0, 3.15, 5.55, 0],
      [12, 3.15, 5.55, 0],
      [0, 3.15, 11.55, 0]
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
    }
    paintSigns();

    // -------------------------------------------------------------------------
    // ZONE 1: Left Wall Refrigerated Chiller
    // -------------------------------------------------------------------------
    var chillerGroup = new THREE.Group();
    chillerGroup.position.set(-4.65, 0, -1.05);
    scene.add(chillerGroup);

    var chillerBack = new THREE.Mesh(new THREE.BoxGeometry(0.18, 2.55, 3.3), darkMetalMat);
    chillerBack.position.set(-0.36, 1.275, 0);
    chillerGroup.add(chillerBack);
    var chillerInner = new THREE.Mesh(
      new THREE.BoxGeometry(0.02, 2.2, 3.2),
      new THREE.MeshStandardMaterial({ color: 0xf4fbff, emissive: 0xdfefff, emissiveIntensity: 0.32, roughness: 0.75 })
    );
    chillerInner.position.set(-0.25, 1.3, 0);
    chillerGroup.add(chillerInner);

    var chillerBase = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.42, 3.34), darkMetalMat);
    chillerBase.position.set(0, 0.21, 0);
    chillerGroup.add(chillerBase);

    var chillerCanopy = new THREE.Mesh(new THREE.BoxGeometry(0.95, 0.22, 3.34), darkMetalMat);
    chillerCanopy.position.set(0, 2.56, 0);
    chillerGroup.add(chillerCanopy);

    var chillerLed = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.04, 3.12), new THREE.MeshBasicMaterial({ color: 0xdff6ff }));
    chillerLed.position.set(0.34, 2.44, 0);
    chillerGroup.add(chillerLed);

    [-1.63, 1.63].forEach(function (gz) {
      var cheek = new THREE.Mesh(new THREE.BoxGeometry(0.84, 2.02, 0.04), glassMat);
      cheek.position.set(0.02, 1.43, gz);
      chillerGroup.add(cheek);
    });

    [1.02, 1.72].forEach(function (sy) {
      var shelf = new THREE.Mesh(new THREE.BoxGeometry(0.74, 0.04, 3.22), steelMat);
      shelf.position.set(-0.02, sy, 0);
      chillerGroup.add(shelf);
      var rail = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.055, 3.22), darkMetalMat);
      rail.position.set(0.35, sy + 0.01, 0);
      chillerGroup.add(rail);
    });

    // -------------------------------------------------------------------------
    // ZONE 2: Center Retail Gondola
    // -------------------------------------------------------------------------
    var gondolaGroup = new THREE.Group();
    gondolaGroup.position.set(-0.55, 0, -1.75);
    scene.add(gondolaGroup);

    // Gondola orqa paneli: ochiq kulrang, nozik gorizontal chiziqlar va brend tasma
    var panelCanvas = document.createElement("canvas");
    panelCanvas.width = 256;
    panelCanvas.height = 192;
    (function drawPanel() {
      var pc = panelCanvas.getContext("2d");
      pc.fillStyle = "#ded8ca";
      pc.fillRect(0, 0, 256, 192);
      pc.strokeStyle = "rgba(150,140,120,0.22)";
      pc.lineWidth = 1;
      for (var py = 10; py < 192; py += 9) {
        pc.beginPath(); pc.moveTo(0, py); pc.lineTo(256, py); pc.stroke();
      }
      for (var px = 12; px < 256; px += 28) {
        pc.strokeStyle = "rgba(150,140,120,0.16)";
        pc.beginPath(); pc.moveTo(px, 0); pc.lineTo(px, 192); pc.stroke();
      }
      pc.fillStyle = "#0d7490";
      pc.fillRect(0, 12, 256, 7);
      pc.fillStyle = "#3fc0d4";
      pc.fillRect(0, 19, 256, 2);
      pc.fillStyle = "rgba(13,116,144,0.42)";
      pc.font = "700 13px system-ui, sans-serif";
      pc.fillText("TS", 12, 44);
      pc.font = "600 8px monospace";
      pc.fillStyle = "rgba(80,70,55,0.5)";
      pc.fillText("SHELF  ·  02", 40, 43);
    })();
    var panelTex = new THREE.CanvasTexture(panelCanvas);
    panelTex.colorSpace = THREE.SRGBColorSpace;
    var panelMat = new THREE.MeshStandardMaterial({ map: panelTex, roughness: 0.82, metalness: 0.02 });
    var gonBack = new THREE.Mesh(new THREE.BoxGeometry(2.55, 1.9, 0.1), panelMat);
    gonBack.position.set(0, 0.97, -0.32);
    gonBack.name = "gon-back";
    gondolaGroup.add(gonBack);
    var gonCap = new THREE.Mesh(new THREE.BoxGeometry(2.57, 0.055, 0.13), darkMetalMat);
    gonCap.position.set(0, 1.945, -0.32);
    gonCap.name = "gon-cap";
    gondolaGroup.add(gonCap);

    [-1.24, 1.24].forEach(function (ux) {
      var post = new THREE.Mesh(new THREE.BoxGeometry(0.07, 2.3, 0.72), darkMetalMat);
      post.position.set(ux, 1.15, -0.02);
      gondolaGroup.add(post);
    });

    [0.34, 0.94, 1.54].forEach(function (gy) {
      var board = new THREE.Mesh(new THREE.BoxGeometry(2.44, 0.045, 0.66), darkMetalMat);
      board.position.set(0, gy, 0);
      gondolaGroup.add(board);
      var lip = new THREE.Mesh(new THREE.BoxGeometry(2.44, 0.055, 0.02), brassMat);
      lip.position.set(0, gy + 0.005, 0.33);
      gondolaGroup.add(lip);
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
    posGroup.position.set(10, 0, 15.05);
    posGroup.scale.setScalar(1.28);
    scene.add(posGroup);

    // ---- Kassa peshtaxtasi: konveyer, skaner, kassa apparati, terminallar ----
    var counterMat = new THREE.MeshStandardMaterial({ color: 0xe9e7e1, roughness: 0.52, metalness: 0.08 });
    var counterTopMat = new THREE.MeshStandardMaterial({ color: 0xc2c6ca, roughness: 0.26, metalness: 0.7 });
    var tealMat = new THREE.MeshStandardMaterial({ color: 0x0d7490, roughness: 0.34, metalness: 0.22 });
    var rubberMat = new THREE.MeshStandardMaterial({ color: 0x14181d, roughness: 0.84, metalness: 0.03 });
    var whitePlastic = new THREE.MeshStandardMaterial({ color: 0xf2f1ec, roughness: 0.58 });

    var deskBody = new THREE.Mesh(new THREE.BoxGeometry(2.62, 0.86, 0.98), counterMat);
    deskBody.position.set(0, 0.43, 0);
    posGroup.add(deskBody);

    var deskFrontAccent = new THREE.Mesh(new THREE.BoxGeometry(2.62, 0.48, 0.02), tealMat);
    deskFrontAccent.position.set(0, 0.32, 0.5);
    posGroup.add(deskFrontAccent);

    var deskTop = new THREE.Mesh(new THREE.BoxGeometry(2.7, 0.055, 1.04), counterTopMat);
    deskTop.position.set(0, 0.89, 0);
    posGroup.add(deskTop);

    // Konveyer: qora rezina lenta + po'lat yon to'siqlar + roliklar
    var belt = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.045, 0.62), rubberMat);
    belt.position.set(-0.62, 0.925, 0.02);
    posGroup.add(belt);
    [-0.345, 0.345].forEach(function (rz) {
      var rail = new THREE.Mesh(new THREE.BoxGeometry(1.36, 0.05, 0.035), counterTopMat);
      rail.position.set(-0.62, 0.955, rz);
      posGroup.add(rail);
    });
    [-1.25, -1.12].forEach(function (rx) {
      var roller = new THREE.Mesh(new THREE.CylinderGeometry(0.045, 0.045, 0.66, 14), counterTopMat);
      roller.rotation.x = Math.PI / 2;
      roller.position.set(rx, 0.916, 0.02);
      posGroup.add(roller);
    });
    // Xaridorlarni ajratuvchi plastik bar
    var divider = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.13, 0.5), whitePlastic);
    divider.position.set(-0.12, 1.005, 0.02);
    posGroup.add(divider);

    // Skaner oynasi + qizil lazer
    var scannerPad = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.05, 0.4), counterTopMat);
    scannerPad.position.set(0.34, 0.92, 0.02);
    posGroup.add(scannerPad);
    var scanGlass = new THREE.Mesh(
      new THREE.BoxGeometry(0.28, 0.018, 0.3),
      new THREE.MeshStandardMaterial({ color: 0x0b1a1f, roughness: 0.12, metalness: 0.3, emissive: 0x0d3a44, emissiveIntensity: 0.28 })
    );
    scanGlass.position.set(0.34, 0.95, 0.02);
    posGroup.add(scanGlass);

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
      c.fillText("1C · E-POS", 390, 34);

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
    }

    var posStand = new THREE.Mesh(new THREE.CylinderGeometry(0.035, 0.055, 0.3), counterTopMat);
    posStand.position.set(0.74, 1.02, -0.14);
    posGroup.add(posStand);

    var posBezel = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.4, 0.045), darkMetalMat);
    posBezel.position.set(0.74, 1.245, -0.12);
    posBezel.rotation.x = -0.14;
    posBezel.rotation.y = -0.4;
    posGroup.add(posBezel);

    var posMonitor = new THREE.Mesh(
      new THREE.PlaneGeometry(0.55, 0.335),
      new THREE.MeshStandardMaterial({ map: posScreenTex, emissive: 0xffffff, emissiveMap: posScreenTex, emissiveIntensity: 0.72, roughness: 0.2 })
    );
    posMonitor.position.set(0.74, 1.245, -0.12);
    posMonitor.rotation.x = -0.14;
    posMonitor.rotation.y = -0.4;
    posMonitor.translateZ(0.024);
    posGroup.add(posMonitor);

    // Klaviatura
    var posKeyboard = new THREE.Mesh(new THREE.BoxGeometry(0.3, 0.02, 0.13), darkMetalMat);
    posKeyboard.position.set(0.56, 0.91, 0.2);
    posGroup.add(posKeyboard);

    // Kassa apparati (fiskal) — yashil indikator
    var fiscalBox = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.08, 0.2), darkMetalMat);
    fiscalBox.position.set(0.2, 0.955, -0.22);
    posGroup.add(fiscalBox);
    var fiscalLed = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.012, 0.012), new THREE.MeshBasicMaterial({ color: 0x22c55e }));
    fiscalLed.position.set(0.2, 1.002, -0.11);
    posGroup.add(fiscalLed);

    // Chek printeri + chek qog'ozi
    var printerBox = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.16, 0.24), darkMetalMat);
    printerBox.position.set(0.86, 0.955, 0.26);
    posGroup.add(printerBox);
    var paperReceipt = new THREE.Mesh(
      new THREE.BoxGeometry(0.12, 0.22, 0.008),
      new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.75 })
    );
    paperReceipt.name = "pos-receipt";
    paperReceipt.position.set(0.86, 0.96, 0.26);
    paperReceipt.scale.y = 0.01;
    posGroup.add(paperReceipt);

    // Bank kartasi terminali (UZCARD/HUMO) — xaridorga qaragan
    var pinPad = new THREE.Group();
    pinPad.position.set(1.03, 0.945, 0.34);
    pinPad.rotation.x = -0.62;
    pinPad.rotation.y = 0.12;
    var pinBody = new THREE.Mesh(new THREE.BoxGeometry(0.13, 0.035, 0.2), darkMetalMat);
    pinPad.add(pinBody);
    var pinScreen = new THREE.Mesh(
      new THREE.BoxGeometry(0.1, 0.006, 0.055),
      new THREE.MeshBasicMaterial({ color: 0x1c4a3a })
    );
    pinScreen.position.set(0, 0.021, -0.06);
    pinPad.add(pinScreen);
    var keyBtnMat = new THREE.MeshStandardMaterial({ color: 0x3a3f46, roughness: 0.6 });
    for (var pk = 0; pk < 9; pk++) {
      var key = new THREE.Mesh(new THREE.BoxGeometry(0.022, 0.006, 0.016), keyBtnMat);
      key.position.set(-0.038 + (pk % 3) * 0.038, 0.021, 0.018 + Math.floor(pk / 3) * 0.026);
      pinPad.add(key);
    }
    posGroup.add(pinPad);

    // Xaridor displeyi (ustunli)
    var custPole = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.024, 0.34), counterTopMat);
    custPole.position.set(0.92, 1.09, 0.16);
    posGroup.add(custPole);
    var custBody = new THREE.Mesh(new THREE.BoxGeometry(0.38, 0.23, 0.04), darkMetalMat);
    custBody.position.set(0.92, 1.3, 0.16);
    posGroup.add(custBody);
    var custScreen = new THREE.Mesh(
      new THREE.PlaneGeometry(0.33, 0.19),
      new THREE.MeshStandardMaterial({ map: custTex, emissive: 0xffffff, emissiveMap: custTex, emissiveIntensity: 0.6, roughness: 0.25 })
    );
    custScreen.position.set(0.92, 1.3, 0.182);
    posGroup.add(custScreen);

    // Paket ushlagichi — uchta oq paket
    var bagStand = new THREE.Group();
    bagStand.position.set(1.18, 0, 0.04);
    var bagBar = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.62, 10), counterTopMat);
    bagBar.rotation.x = Math.PI / 2;
    bagBar.position.set(0, 1.06, 0);
    bagStand.add(bagBar);
    [-0.26, 0.26].forEach(function (bz) {
      var bp = new THREE.Mesh(new THREE.CylinderGeometry(0.012, 0.012, 0.28, 10), counterTopMat);
      bp.position.set(0, 0.92, bz);
      bagStand.add(bp);
    });
    [-0.2, 0, 0.2].forEach(function (bz) {
      var bag = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.3, 0.16), whitePlastic);
      bag.position.set(0.02, 0.86, bz);
      bag.rotation.z = 0.04;
      bagStand.add(bag);
      var bagB = new THREE.Mesh(new THREE.BoxGeometry(0.02, 0.3, 0.16), whitePlastic);
      bagB.position.set(-0.06, 0.86, bz);
      bagB.rotation.z = -0.04;
      bagStand.add(bagB);
    });
    posGroup.add(bagStand);

    // Kassa ostidagi tortma (pul qutisi) va tovoq
    var drawer = new THREE.Mesh(new THREE.BoxGeometry(0.52, 0.12, 0.02), counterMat);
    drawer.position.set(-0.1, 0.64, 0.495);
    posGroup.add(drawer);
    var drawerLock = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.014, 0.02), counterTopMat);
    drawerLock.rotation.x = Math.PI / 2;
    drawerLock.position.set(-0.1, 0.64, 0.51);
    posGroup.add(drawerLock);

    // Interactive Hit-box (kassaga yaqinlashib bosilsa — checkout)
    var checkoutHitBox = new THREE.Mesh(
      new THREE.BoxGeometry(1.5, 0.85, 0.95),
      new THREE.MeshBasicMaterial({ visible: false })
    );
    checkoutHitBox.name = "pos-hitbox";
    checkoutHitBox.position.set(0.3, 1.05, 0.05);
    checkoutHitBox.userData.isCheckout = true;
    checkoutHitBox.userData.laneNum = 2;
    posGroup.add(checkoutHitBox);

    // -------------------------------------------------------------------------
    // Katta zal: uch uzun gondola qatori, ikki devor sovutgichi va kassa liniyasi
    // -------------------------------------------------------------------------
    AISLE_ROWS.forEach(function (row) {
      AISLE_UNITS.forEach(function (ux) {
        var aisle = gondolaGroup.clone(true);
        aisle.position.set(ux, 0, row.z);
        aisle.rotation.y = row.rotY;
        scene.add(aisle);
        // Ikkinchi tomon: orqasi bilan qo'shni yo'lakka qaraydigan polka.
        // Ikki nusxa BITTA markaziy panelni bo'lishadi — shuning uchun 0.64 m suriladi.
        var back = gondolaGroup.clone(true);
        var backPanel = back.getObjectByName("gon-back");
        if (backPanel) backPanel.visible = false;
        var backCap = back.getObjectByName("gon-cap");
        if (backCap) backCap.visible = false;
        back.position.set(ux, 0, row.z + (row.rotY === 0 ? -0.64 : 0.64));
        back.rotation.y = row.rotY + Math.PI;
        scene.add(back);
      });
    });
    WALL_CHILLER_Z.forEach(function (z) {
      var left = chillerGroup.clone(true);
      left.position.set(-21.3, 0, z);
      scene.add(left);
      var right = chillerGroup.clone(true);
      right.position.set(21.3, 0, z);
      right.rotation.y = Math.PI;
      scene.add(right);
    });
    var laneGroups = [];
    var checkoutHitBoxes = [];
    var paperReceipts = [];
    [4, 16].forEach(function (laneX) {
      var lane = posGroup.clone(true);
      lane.position.set(laneX, 0, 15.05);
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

    function addLaneSign(lane, num) {
      var c = document.createElement("canvas");
      c.width = 256;
      c.height = 72;
      var ctx = c.getContext("2d");
      ctx.fillStyle = "#0f1b22";
      ctx.fillRect(0, 0, 256, 72);
      ctx.fillStyle = "#0d7490";
      ctx.beginPath();
      ctx.arc(36, 36, 22, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#ffffff";
      ctx.font = "800 30px system-ui, sans-serif";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(String(num), 36, 38);
      ctx.textAlign = "left";
      ctx.font = "700 21px system-ui, sans-serif";
      ctx.fillText("KASSA", 70, 28);
      ctx.fillStyle = "#3fc0d4";
      ctx.font = "600 12px monospace";
      ctx.fillText("TEZSAVDO · E-POS", 70, 50);
      var tex = new THREE.CanvasTexture(c);
      tex.colorSpace = THREE.SRGBColorSpace;
      var sign = new THREE.Mesh(
        new THREE.BoxGeometry(0.82, 0.23, 0.05),
        new THREE.MeshStandardMaterial({ map: tex, emissive: 0xffffff, emissiveMap: tex, emissiveIntensity: 0.55, roughness: 0.4 })
      );
      sign.position.set(-1.14, 1.73, -0.14);
      lane.add(sign);
      var pole = new THREE.Mesh(new THREE.CylinderGeometry(0.017, 0.017, 0.5, 10), counterTopMat);
      pole.position.set(-1.14, 1.475, -0.14);
      lane.add(pole);
      var queueLine = new THREE.Mesh(
        new THREE.PlaneGeometry(2.3, 0.08),
        new THREE.MeshBasicMaterial({ color: 0x0d7490, transparent: true, opacity: 0.65 })
      );
      queueLine.rotation.x = -Math.PI / 2;
      queueLine.position.set(0, 0.004, 0.72);
      lane.add(queueLine);
    }
    laneGroups.forEach(function (lane, i) { addLaneSign(lane, i + 1); });

    // -------------------------------------------------------------------------
    // Product Meshes & Shelf Displays
    // -------------------------------------------------------------------------
    function makePackagingTexture(p) {
      var cv = document.createElement("canvas");
      cv.width = 256;
      cv.height = 256;
      var c = cv.getContext("2d");

      c.fillStyle = p.accent;
      c.fillRect(0, 0, 256, 256);

      c.fillStyle = p.color;
      c.fillRect(0, 26, 256, 118);

      c.fillStyle = "rgba(255,255,255,0.22)";
      c.fillRect(0, 26, 256, 12);

      c.fillStyle = "#ffffff";
      c.font = "800 25px system-ui, sans-serif";
      c.textAlign = "center";
      c.fillText(p.brand, 128, 86);

      c.fillStyle = p.oldPrice > p.price ? "#dc2626" : "#111827";
      c.fillRect(72, 102, 112, 30);
      c.fillStyle = "#ffffff";
      c.font = "700 18px monospace";
      c.fillText(p.badge, 128, 123);

      c.fillStyle = "#111827";
      for (var bi = 0; bi < 28; bi++) {
        var bw = ((p.code.charCodeAt(bi % p.code.length) + bi) % 3) + 1.5;
        c.fillRect(46 + bi * 5.8, 172, bw, 44);
      }
      c.font = "600 14px monospace";
      c.fillText(p.plu || p.code, 128, 234);

      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      tex.anisotropy = maxAniso;
      return tex;
    }

    function makePriceTagMesh(p) {
      var cv = document.createElement("canvas");
      cv.width = 192;
      cv.height = 72;
      var c = cv.getContext("2d");
      c.fillStyle = p.oldPrice > p.price ? "#fef08a" : "#ffffff";
      c.fillRect(0, 0, 192, 72);
      c.fillStyle = "#0d7490";
      c.fillRect(0, 0, 192, 16);
      c.fillStyle = "#111827";
      c.font = "800 26px monospace";
      c.fillText(fmtMoney(p.price), 12, 46);
      c.font = "600 13px monospace";
      c.fillStyle = "#475569";
      c.fillText(p.plu || p.code.slice(-6), 12, 65);
      var tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      return new THREE.Mesh(
        new THREE.PlaneGeometry(0.22, 0.08),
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
        productMatCache[p.id] = {
          body: new THREE.MeshStandardMaterial({
            map: pkgTex,
            roughness: p.shape.indexOf("Bottle") >= 0 || p.shape === "jar" ? 0.14 : 0.38,
            metalness: p.shape === "tin" ? 0.45 : 0.06,
            envMapIntensity: 1.28
          }),
          cap: new THREE.MeshStandardMaterial({ color: p.capColor, roughness: 0.25, metalness: 0.35 }),
          roof: new THREE.MeshStandardMaterial({ color: p.color, roughness: 0.35 }),
          neck: new THREE.MeshStandardMaterial({
            color: p.color,
            roughness: 0.12,
            metalness: 0.1,
            transparent: p.shape === "waterBottle",
            opacity: p.shape === "waterBottle" ? 0.82 : 1.0
          })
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
        var box = new THREE.Mesh(getBoxGeo(0.15, 0.27, 0.15), bodyMat);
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
        var radius = p.shape === "waterBottle" ? 0.075 : 0.068;
        var cyl = new THREE.Mesh(getCylGeo(radius * 0.92, radius, 0.24, 14), bodyMat);
        cyl.position.y = 0.12;
        g.add(cyl);
        var neck = new THREE.Mesh(getCylGeo(0.026, radius * 0.82, 0.08, 12), mats.neck);
        neck.position.y = 0.28;
        g.add(neck);
        var bCap = new THREE.Mesh(getCylGeo(0.03, 0.03, 0.03, 10), capMat);
        bCap.position.y = 0.33;
        g.add(bCap);
      } else if (p.shape === "tin" || p.shape === "jar") {
        var r = p.shape === "jar" ? 0.082 : 0.078;
        var h = p.shape === "jar" ? 0.20 : 0.24;
        var jarBody = new THREE.Mesh(getCylGeo(r, r, h, 14), bodyMat);
        jarBody.position.y = h / 2;
        g.add(jarBody);
        var lid = new THREE.Mesh(getCylGeo(r * 1.03, r * 1.03, 0.032, 14), capMat);
        lid.position.y = h + 0.016;
        g.add(lid);
      } else if (p.shape === "box" || p.shape === "chocoBox") {
        var w = p.shape === "chocoBox" ? 0.20 : 0.19;
        var bh = p.shape === "chocoBox" ? 0.23 : 0.24;
        var bd = p.shape === "chocoBox" ? 0.06 : 0.11;
        var teaBox = new THREE.Mesh(getBoxGeo(w, bh, bd), bodyMat);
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
        for (var row = 0; row < 2; row++) {
          for (var col = -1; col <= 1; col++) {
            var unit = buildSingleProductMesh(p, pkgTex, false);
            unit.position.set(col * 0.21, 0, -row * 0.18);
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
        tag.position.set(0, -0.045, 0.17);
      }
      tag.userData.pTag = true;
      slotGroup.add(tag);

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

    // -------------------------------------------------------------------------
    // Shelvingni "to'la do'kon" ko'rinishiga keltiruvchi dekorativ qadoqlar.
    // Ular katalog/POS ga kirmaydi (faqat vizual to'ldirish), real tovarlar esa
    // o'z joyida bosiladi va savatga tushadi.
    // -------------------------------------------------------------------------
    var fillerColors = [0xef4444, 0x22c55e, 0xf59e0b, 0x3b82f6, 0xf8fafc, 0xa855f7, 0x14b8a6];
    var fillerLists = fillerColors.map(function () { return []; });
    var fillerNo = 0;
    var fillerCanvas = document.createElement("canvas");
    fillerCanvas.width = 128;
    fillerCanvas.height = 128;
    (function drawFiller() {
      var fc = fillerCanvas.getContext("2d");
      fc.fillStyle = "#f8f5ee";
      fc.fillRect(0, 0, 128, 128);
      fc.fillStyle = "#e2ddd2";
      fc.fillRect(0, 0, 128, 16);
      fc.fillStyle = "#1f2937";
      fc.font = "700 15px system-ui, sans-serif";
      fc.fillText("TEZ", 10, 48);
      fc.fillStyle = "#64748b";
      fc.font = "600 8px monospace";
      fc.fillText("PREMIUM", 10, 64);
      fc.fillStyle = "#111827";
      for (var b = 0; b < 20; b++) fc.fillRect(10 + b * 5, 82, b % 3 ? 2 : 4, 28);
      fc.fillStyle = "#94a3b8";
      fc.font = "600 7px monospace";
      fc.fillText("4 780003 000000", 12, 121);
    })();
    var fillerTexture = new THREE.CanvasTexture(fillerCanvas);
    fillerTexture.colorSpace = THREE.SRGBColorSpace;
    function addFiller(x, y, z, rot) {
      fillerLists[fillerNo % fillerLists.length].push({ x: x, y: y, z: z, rot: rot });
      fillerNo++;
    }
    AISLE_ROWS.forEach(function (row) {
      AISLE_UNITS.forEach(function (ux) {
        [0.34, 0.94, 1.54].forEach(function (shelfY) {
          [-1.22, -0.76, -0.5, 0.5, 0.76, 1.22].forEach(function (dx) {
            // Old tomon (row.z atrofida) va ORQA tomon (markaziy paneldan narigi) —
            // ikki tomonlama gondolada ikkala yuz ham to'la ko'rinadi.
            [0.16, -0.16, -0.48, -0.8].forEach(function (dz) {
              addFiller(ux + dx, shelfY + 0.115, row.z + dz, row.rotY + (dz < -0.3 ? Math.PI : 0));
            });
          });
        });
      });
    });
    WALL_CHILLER_Z.forEach(function (z) {
      [1.02, 1.72].forEach(function (shelfY) {
        for (var wz = -1.48; wz <= 1.49; wz += 0.215) {
          addFiller(-20.8, shelfY + 0.115, z + wz, Math.PI / 2);
          addFiller(-21.08, shelfY + 0.115, z + wz, Math.PI / 2);
          addFiller(21.08, shelfY + 0.115, z + wz, -Math.PI / 2);
          addFiller(20.8, shelfY + 0.115, z + wz, -Math.PI / 2);
        }
      });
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

    fillerLists.forEach(function (list, ci) {
      if (!list.length) return;
      var inst = new THREE.InstancedMesh(
        new THREE.BoxGeometry(0.145, 0.19, 0.12),
        new THREE.MeshStandardMaterial({ map: fillerTexture, color: fillerColors[ci], roughness: 0.52, metalness: 0.04 }),
        list.length
      );
      var fd = new THREE.Object3D();
      list.forEach(function (pos, i) {
        fd.position.set(pos.x, pos.y, pos.z);
        fd.rotation.set(0, pos.rot + ((i * 37) % 7 - 3) * 0.02, 0);
        var sv = 0.88 + ((i * 53) % 11) * 0.022;
        fd.scale.set(sv, 0.9 + ((i * 29) % 9) * 0.02, sv);
        fd.updateMatrix();
        inst.setMatrixAt(i, fd.matrix);
      });
      inst.instanceMatrix.needsUpdate = true;
      scene.add(inst);
    });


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
            sz += chinBell * 0.009;
          }
          if (uz < 0.32 && uy < -0.60) {
            sy *= 0.95;
          }
        }
        // Gentle supraorbital brow ridge
        if (uz > 0.62 && uy > 0.15 && uy < 0.31 && Math.abs(ux) < 0.62) {
          var browW = Math.cos((ux / 0.62) * Math.PI * 0.5) * Math.sin(((uy - 0.15) / 0.16) * Math.PI);
          sz += browW * 0.0045;
        }
        // Gently recessed orbital eye sockets
        if (uz > 0.58 && uy > -0.05 && uy < 0.20) {
          var exDist = Math.hypot((Math.abs(ux) - 0.35) / 0.21, (uy - 0.06) / 0.13);
          if (exDist < 1) {
            sz -= (1 - exDist * exDist) * 0.0078;
          }
        }
        // Soft zygomatic cheekbones
        if (uz > 0.30 && uy > -0.22 && uy < 0.06 && Math.abs(ux) > 0.36 && Math.abs(ux) < 0.84) {
          var ck = Math.sin(((Math.abs(ux) - 0.36) / 0.48) * Math.PI) * Math.sin(((uy + 0.22) / 0.28) * Math.PI);
          sx += ck * 0.0055;
          sz += ck * 0.0035;
        }
        // Natural anatomical 3D nose bridge + soft rounded tip + subtle nostril wings (no pointy beak!)
        if (uz > 0.72 && uy > -0.24 && uy < 0.15 && Math.abs(ux) < 0.19) {
          var ny = (uy + 0.24) / 0.39; // 0 at base, 1 at bridge top
          var noseProfile = Math.sin(ny * Math.PI) * (1.12 - ny * 0.48);
          var noseWidth = 0.092 + (1 - ny) * 0.072;
          if (Math.abs(ux) < noseWidth) {
            var nxBell = Math.cos((Math.abs(ux) / noseWidth) * Math.PI * 0.5);
            sz += noseProfile * nxBell * 0.0142;
          }
        }
        // Soft sculpted 3D lips (upper & lower lip cushion)
        if (uz > 0.68 && uy > -0.45 && uy < -0.23 && Math.abs(ux) < 0.27) {
          var lx = Math.cos((Math.abs(ux) / 0.27) * Math.PI * 0.5);
          var upLip = Math.exp(-Math.pow((uy + 0.308) / 0.044, 2));
          var loLip = Math.exp(-Math.pow((uy + 0.376) / 0.050, 2));
          sz += lx * (upLip * 0.0062 + loLip * 0.0074);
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
    var torsoGeos = {
      // Smooth athletic shoulder-to-trapezius slope (blends seamlessly with deltoid, zero robot gap!)
      male: makeBodyLathe([
        [0.01, 0.90], [0.155, 0.915], [0.160, 0.99], [0.155, 1.09],
        [0.168, 1.21], [0.194, 1.325], [0.196, 1.375], [0.174, 1.42],
        [0.125, 1.448], [0.072, 1.464], [0.056, 1.472]
      ], 28),
      female: makeBodyLathe([
        [0.01, 0.90], [0.166, 0.92], [0.156, 1.00], [0.128, 1.11],
        [0.156, 1.24], [0.172, 1.335], [0.170, 1.38], [0.148, 1.42],
        [0.105, 1.446], [0.064, 1.462], [0.050, 1.470]
      ], 28),
      tunic: makeBodyLathe([
        [0.198, 0.67], [0.188, 0.78], [0.174, 0.89], [0.162, 0.99],
        [0.132, 1.11], [0.156, 1.24], [0.172, 1.335], [0.168, 1.38],
        [0.146, 1.42], [0.105, 1.446], [0.064, 1.462], [0.050, 1.470]
      ], 30),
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
        [0.0, -0.302], [0.026, -0.294], [0.041, -0.270], [0.045, -0.19],
        [0.051, -0.09], [0.056, -0.015], [0.054, 0.020], [0.042, 0.046], [0.020, 0.058], [0.0, 0.062]
      ], 16),
      shortSleeve: makeBodyLathe([
        [0.0, -0.202], [0.036, -0.198], [0.049, -0.178], [0.053, -0.09],
        [0.057, -0.015], [0.055, 0.020], [0.042, 0.046], [0.020, 0.058], [0.0, 0.062]
      ], 16),
      forearm: makeBodyLathe([
        [0.0, -0.264], [0.018, -0.258], [0.027, -0.240], [0.033, -0.16],
        [0.041, -0.055], [0.041, -0.010], [0.030, 0.020], [0.0, 0.030]
      ], 16)
    };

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
          if (uz > 0.12 && uy < 0.56) {
            var faceMask = Math.min(1, (uz - 0.12) / 0.35) * Math.min(1, (0.56 - uy) / 0.28);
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
    function getFaceMat(skinHex, irisHex, hairHex, female, beard, child, bald) {
      var key = [skinHex, irisHex, hairHex, female ? 1 : 0, beard ? 1 : 0, child ? 1 : 0, bald ? 1 : 0].join(":");
      if (faceTexCache[key]) return faceTexCache[key];

      var cv = document.createElement("canvas");
      cv.width = 512;
      cv.height = 512;
      var c = cv.getContext("2d");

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
        var scalpGrad = c.createLinearGradient(0, 0, 0, 198);
        scalpGrad.addColorStop(0, hexStr(hairHex));
        scalpGrad.addColorStop(0.72, hexStr(hairHex));
        scalpGrad.addColorStop(1, "rgba(0,0,0,0)");
        c.fillStyle = scalpGrad;
        c.fillRect(0, 0, 512, 198);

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
        sock.addColorStop(0, "rgba(62,34,22,0.24)");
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

        // Multi-stroke realistic eyebrows
        c.strokeStyle = hexStr(hairHex);
        c.lineCap = "round";
        for (var bh = 0; bh < 9; bh++) {
          var bt = bh / 8;
          var bx0 = (ex - s * 18) + s * bt * 36;
          var by0 = ey - 18.5 - Math.sin(bt * Math.PI) * 6.5;
          c.lineWidth = (female ? 2.5 : 3.8) * (1 - bt * 0.35);
          c.beginPath();
          c.moveTo(bx0, by0 + 2);
          c.lineTo(bx0 + s * 4.8, by0 - 2.5);
          c.stroke();
        }
      });

      // Nose bridge subtle highlight, side shading & natural nostrils
      c.strokeStyle = "rgba(255,246,236,0.22)";
      c.lineWidth = 4.2;
      c.lineCap = "round";
      c.beginPath();
      c.moveTo(256, 240);
      c.lineTo(256, 275);
      c.stroke();
      c.fillStyle = "rgba(74,40,26,0.22)";
      c.beginPath();
      c.ellipse(256, 285, 13.5, 4.6, 0, 0, Math.PI * 2);
      c.fill();
      c.fillStyle = "rgba(44,20,14,0.56)";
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
        var bGrad = c.createRadialGradient(256, 344, 10, 256, 344, 62);
        bGrad.addColorStop(0, "rgba(24,18,14,0.70)");
        bGrad.addColorStop(0.7, "rgba(24,18,14,0.44)");
        bGrad.addColorStop(1, "rgba(24,18,14,0)");
        c.fillStyle = bGrad;
        c.beginPath();
        c.ellipse(256, 344, 58, 38, 0, 0, Math.PI * 2);
        c.fill();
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
      faceTexCache[key] = new THREE.MeshStandardMaterial({
        map: tex,
        bumpMap: skinBumpTex,
        bumpScale: 0.0020,
        roughness: 0.54,
        metalness: 0.01,
        emissive: 0x26150d,
        emissiveIntensity: 0.12
      });
      return faceTexCache[key];
    }

    // 6) Tailored 512x512 High-Res Clothing Texture (true-height UV, u=0.5 -> x=256 is EXACT front chest!)
    function getOutfitMat(shirtHex, cashier, female, jacket) {
      var key = [shirtHex, cashier ? 1 : 0, female ? 1 : 0, jacket ? 1 : 0].join(":");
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

      // Subtle tailored vertical fabric folds & side torso shading
      for (var fx = 16; fx < 512; fx += 34) {
        c.fillStyle = "rgba(0,0,0,0.035)";
        c.fillRect(fx, 0, 9, 512);
        c.fillStyle = "rgba(255,255,255,0.025)";
        c.fillRect(fx + 9, 0, 5, 512);
      }

      var frontX = 256; // u = 0.5 dead-center on chest!
      if (jacket) {
        // Crisp tailored open blazer/jacket over clean inner white shirt (no boxy glued slabs!)
        // Soft V-shaped white inner shirt opening
        c.fillStyle = "#f4f6f9";
        c.beginPath();
        c.moveTo(frontX - 36, 48);
        c.lineTo(frontX + 36, 48);
        c.lineTo(frontX + 26, 496);
        c.lineTo(frontX - 26, 496);
        c.closePath();
        c.fill();
        // Inner shirt collar shadow & subtle center seam
        c.fillStyle = "#d8e0ea";
        c.beginPath();
        c.arc(frontX, 66, 30, 0, Math.PI);
        c.fill();
        c.strokeStyle = "rgba(15,23,42,0.12)";
        c.lineWidth = 2;
        c.beginPath(); c.moveTo(frontX, 94); c.lineTo(frontX, 496); c.stroke();

        // Tailored notched blazer lapels with soft depth shadow along inner edge
        [-1, 1].forEach(function (s) {
          // Soft drop shadow cast by lapel onto white shirt
          c.fillStyle = "rgba(15,23,42,0.18)";
          c.beginPath();
          c.moveTo(frontX + s * 32, 54);
          c.lineTo(frontX + s * 22, 315);
          c.lineTo(frontX + s * 24, 496);
          c.lineTo(frontX + s * 34, 496);
          c.lineTo(frontX + s * 42, 54);
          c.closePath();
          c.fill();

          // Lapel face (slightly lighter/darker tailored wool contrast)
          c.fillStyle = shadeHex(shirtHex, 0.88);
          c.beginPath();
          c.moveTo(frontX + s * 34, 52);
          c.lineTo(frontX + s * 62, 138);
          c.lineTo(frontX + s * 44, 154);
          c.lineTo(frontX + s * 58, 178);
          c.lineTo(frontX + s * 28, 326);
          c.lineTo(frontX + s * 24, 326);
          c.closePath();
          c.fill();

          // Crisp lapel edge stitching
          c.strokeStyle = shadeHex(shirtHex, 0.62);
          c.lineWidth = 2.4;
          c.stroke();
        });
        // Tailored breast pocket + subtle white folded pocket square
        c.fillStyle = "#f1f5f9";
        c.fillRect(frontX + 46, 178, 34, 8);
        c.strokeStyle = shadeHex(shirtHex, 0.58);
        c.lineWidth = 3;
        c.strokeRect(frontX + 44, 185, 38, 12);
        // Subtle matte blazer buttons
        c.fillStyle = shadeHex(shirtHex, 0.42);
        c.beginPath(); c.arc(frontX + 36, 336, 5.5, 0, Math.PI * 2); c.fill();
        c.beginPath(); c.arc(frontX + 36, 392, 5.5, 0, Math.PI * 2); c.fill();
      } else if (cashier) {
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
      hairTexCache[hairHex] = new THREE.MeshPhysicalMaterial({
        map: tex,
        bumpMap: tex,
        bumpScale: 0.004,
        roughness: 0.46,
        metalness: 0.04,
        clearcoat: 0.22,
        clearcoatRoughness: 0.48
      });
      return hairTexCache[hairHex];
    }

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
      var skin = pmat(skinHex, 0.54);
      if (!skin.userData.lifted) {
        skin.bumpMap = skinBumpTex;
        skin.bumpScale = 0.0018;
        skin.emissive.setHex(0x26150d);
        skin.emissiveIntensity = 0.12;
        skin.userData.lifted = true;
      }
      var shirt = getOutfitMat(opt.shirt || 0x334155, !!opt.cashier, female, !!opt.jacket);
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
      torso.scale.set(build, 1, (female ? 0.62 : 0.65) * build);
      torso.castShadow = true;
      upperBody.add(torso);

      // 3D Folded Shirt Collar hugging the neck seamlessly
      var collarMat = opt.cashier ? pmat(0xf8fafc, 0.72) : (opt.jacket ? pmat(0xf4f6f9, 0.76) : sleeveMatP);
      var collar = new THREE.Mesh(torsoGeos.collar, collarMat);
      collar.position.set(0, 0.506, 0.004);
      collar.scale.set(1.06, 1, 1.02);
      upperBody.add(collar);

      // Natural anatomical neck & trapezius transition (no narrow stalk gap!)
      tube(upperBody, skin, 0.050, 0.062, 0.125, 0, 0.556, 0.006, 16);

      // Pelvis / hip trouser base + flush fitted leather belt with brushed steel buckle
      var pelvis = ball(g, pants, 0.156 * build, 0.106, 0.101 * build, 0, 0.935, 0, 14);
      pelvis.castShadow = true;
      if (!opt.tunic) {
        var belt = tube(g, pmat(0x1f2228, 0.44), 0.157 * build, 0.157 * build, 0.028, 0, 0.962, 0, 20);
        belt.scale.z = 0.65;
        cube(g, pmat(0xb0b8c2, 0.22), 0.038, 0.026, 0.010, 0, 0.962, 0.104 * build);
      }

      // --- Sculpted Anatomical Legs + Trouser Cuff + Detailed Sneakers ---
      function buildLeg(side) {
        var hip = new THREE.Group();
        hip.position.set(side * 0.086 * build, 0.915, 0);
        g.add(hip);
        var thigh = new THREE.Mesh(limbGeos.thigh, pants);
        thigh.scale.set(build, 1, build);
        thigh.castShadow = true;
        hip.add(thigh);

        var knee = new THREE.Group();
        knee.position.set(0, -0.435, 0);
        knee.rotation.y = -side * 0.05;
        hip.add(knee);
        var shin = new THREE.Mesh(limbGeos.shin, pants);
        shin.scale.set(build, 1, build);
        shin.castShadow = true;
        knee.add(shin);
        // Trouser ankle cuff fold
        tube(knee, pants, 0.045, 0.047, 0.030, 0, -0.406, 0, 14);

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
        sh.position.set(side * (female ? 0.168 : 0.186) * build, 0.418, 0);
        sh.rotation.z = side * 0.055;
        upperBody.add(sh);

        if (opt.longSleeves) {
          var upperLong = new THREE.Mesh(limbGeos.upperArm, sleeveMatP);
          upperLong.scale.set(build, 1, build);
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
        sh.add(elbow);
        var fMat = opt.longSleeves ? sleeveMatP : skin;
        var forearm = new THREE.Mesh(limbGeos.forearm, fMat);
        forearm.scale.set(build, 1, build);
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

        // Real 5-Finger Sculpted Hand (palm + thumb + 4 gently curved fingers!)
        var handGrp = new THREE.Group();
        handGrp.position.set(0, -0.260, 0.004);
        elbow.add(handGrp);
        ball(handGrp, skin, 0.023, 0.035, 0.027, 0, -0.016, 0, 10);
        for (var fi = 0; fi < 4; fi++) {
          var fz = -0.016 + fi * 0.011;
          var fLen = fi === 1 || fi === 2 ? 0.042 : 0.035;
          var finger = tube(handGrp, skin, 0.0052, 0.0044, fLen, -side * 0.004, -0.049 - (fLen - 0.035) * 0.4, fz, 6);
          finger.rotation.z = side * 0.14;
        }
        var thumb = tube(handGrp, skin, 0.0065, 0.0052, 0.031, -side * 0.010, -0.025, 0.023, 6);
        thumb.rotation.x = 0.42;
        thumb.rotation.z = -side * 0.25;

        // Optional Smartphone in right hand (shopper browsing TezSavdo app!)
        if (side === 1 && opt.phone) {
          var phBody = cube(handGrp, pmat(0x111827, 0.25), 0.010, 0.135, 0.068, -0.018, -0.025, 0.032);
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
        cornea.position.set(s * 0.0275, 0.074, 0.0835);
        cornea.scale.set(1.04, 0.72, 0.48);
        head.add(cornea);

        var lid = new THREE.Mesh(getSphGeo(0.0110, 10, 8), skin);
        lid.position.set(s * 0.0275, 0.076, 0.0842);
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
        var brim = ball(head, capMat, 0.078, 0.009, 0.068, 0, 0.118, 0.084, 12);
        brim.rotation.x = 0.08;
      }

      // Cashier retail headset with slim mic boom
      if (opt.cashier) {
        var hsMat = pmat(0x181c22, 0.34);
        var band = new THREE.Mesh(getTorGeo(0.099, 0.0042, 6, 20), hsMat);
        band.position.set(0, 0.092, -0.006);
        band.rotation.z = -Math.PI * 0.04;
        head.add(band);
        ball(head, hsMat, 0.012, 0.022, 0.018, 0.094, 0.065, -0.004, 10);
        var mic = tube(head, hsMat, 0.0026, 0.0026, 0.095, 0.055, 0.032, 0.068, 6);
        mic.rotation.z = 1.25;
        mic.rotation.y = 0.55;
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

      // --- Hand-carried supermarket basket (NPC shopper) ---
      if (opt.basket) {
        var basket = new THREE.Group();
        basket.position.set(-0.305 * build, 0.785, 0.14);
        var shell = new THREE.Mesh(getBoxGeo(0.28, 0.17, 0.20), pmat(0x0d7490, 0.36));
        shell.castShadow = true;
        basket.add(shell);
        var rim = new THREE.Mesh(getBoxGeo(0.30, 0.024, 0.22), pmat(0x3fc0d4, 0.30));
        rim.position.y = 0.09;
        basket.add(rim);
        var handle = new THREE.Mesh(getBoxGeo(0.20, 0.018, 0.018), pmat(0x1f2937, 0.48));
        handle.position.y = 0.16;
        basket.add(handle);
        [0xef4444, 0xf5c542, 0x10b981].forEach(function (cc, ci) {
          var pkg = new THREE.Mesh(getBoxGeo(0.068, 0.09, 0.058), pmat(cc, 0.50));
          pkg.position.set(-0.075 + ci * 0.075, 0.065, 0.0);
          pkg.rotation.y = 0.2 + ci * 0.35;
          basket.add(pkg);
        });
        AL.sh.rotation.x = -0.48;
        AL.elbow.rotation.x = -0.14;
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
        phase: opt.phase || Math.random() * 6.28, speed: opt.speed || 0.55,
        path: opt.path || null, idx: opt.idx || 1, moving: false, cashier: !!opt.cashier,
        holdsBasket: !!opt.basket, holdsCart: !!opt.cart, holdsPhone: !!opt.phone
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
    addPerson({ x: -14, z: 13.62, path: [[-14, 13.62], [14, 13.62]], speed: 0.52,
      shirt: 0x3b5b7a, pants: 0x232a33, skin: 0xc99872, hair: 0x171310, jacket: true, longSleeves: true, watch: true, basket: true });
    addPerson({ x: 14, z: 10.42, path: [[14, 10.42], [-14, 10.42]], speed: 0.58,
      shirt: 0x7a2b2b, pants: 0x2b3440, skin: 0xd8ab86, hair: 0x2a1d14, female: true, bun: true, tunic: true, build: 0.94, bag: true, bagColor: 0x3b2a22, basket: true });
    addPerson({ x: -14, z: 7.42, path: [[-14, 7.42], [14, 7.42]], speed: 0.48,
      shirt: 0x2f5d4a, pants: 0x232a33, skin: 0xb87f58, hair: 0x171310, jacket: true, longSleeves: true, beard: true, cart: true });
    addPerson({ x: -17.55, z: 2.2, path: [[-17.55, 2.2], [-17.55, 12.2]], speed: 0.42,
      shirt: 0xb07a3c, pants: 0x2b3440, skin: 0xd8ab86, hair: 0x3a2a1e, glasses: true, watch: true, basket: true });
    addPerson({ x: 10, z: 3.62, path: [[10, 3.62], [-12, 3.62]], speed: 0.5,
      shirt: 0x4b3b6b, pants: 0x1f2a44, skin: 0xa96f4a, hair: 0x171310, female: true, jacket: true, longSleeves: true, build: 1.03, bag: true, bagColor: 0x5a2f38 });
    addPerson({ x: 2.85, z: 4.35, path: [[2.85, 4.1], [2.85, 4.85]], speed: 0.3,
      shirt: 0x284b63, pants: 0x3b3b3b, skin: 0xd8ab86, hair: 0x3a2a1e, female: true, tunic: true, build: 0.96, bag: true, bagColor: 0x2f3a2c, scale: 0.93, basket: true });
    addPerson({ x: 8.6, z: 6.95, path: [[8.6, 6.95], [-8.6, 6.95]], speed: 0.4,
      shirt: 0x525a66, pants: 0x232a33, skin: 0xc99872, hair: 0x2a1d14, jacket: true, longSleeves: true, glasses: true, cart: true });
    addPerson({ x: -11.4, z: 9.85, path: [[-11.4, 9.85], [11.4, 9.85]], speed: 0.36,
      shirt: 0x8a4b5c, pants: 0x2b3440, skin: 0xd8ab86, hair: 0x171310, female: true, tunic: true, longSleeves: true, hijab: true, hijabColor: 0x6b4a3a });

    // Polka oldida to'xtab tanlayotgan xaridorlar (savatcha / telefon / aravacha bilan)
    addPerson({ x: -6.0, z: 13.1, rotY: Math.PI, shirt: 0x8a4b5c, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x171310, female: true, tunic: true, longSleeves: true, hijab: true, hijabColor: 0x7a4a5c, basket: true, phone: true, phase: 1.2 });
    addPerson({ x: 10.5, z: 13.15, rotY: Math.PI, shirt: 0x284b63, pants: 0x2b3440,
      skin: 0xc99872, hair: 0x171310, jacket: true, longSleeves: true, cart: true, phase: 2.4 });
    addPerson({ x: 1.9, z: 10.55, rotY: Math.PI, shirt: 0x4a4f57, pants: 0x3b3b3b,
      skin: 0xd8ab86, hair: 0x9aa0a3, glasses: true, receding: true, jacket: true, longSleeves: true, build: 1.12, basket: true, phase: 0.7 });
    addPerson({ x: 2.7, z: 10.7, rotY: Math.PI, shirt: 0x7a3b5c, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, phone: true, bag: true, phase: 3.1 });
    addPerson({ x: -7.2, z: 13.45, rotY: Math.PI, shirt: 0xb07a3c, pants: 0x232a33,
      skin: 0xd8ab86, hair: 0x171310, scale: 0.58, child: true, phase: 1.9 });
    addPerson({ x: -18.6, z: 6.45, rotY: -Math.PI / 2, shirt: 0x334155, pants: 0x1f2a44,
      skin: 0xb87f58, hair: 0x2a1d14, beard: true, watch: true, basket: true, phase: 2.2 });
    addPerson({ x: 18.7, z: 10.4, rotY: Math.PI / 2, shirt: 0x1f4e79, pants: 0x232a33,
      skin: 0xa96f4a, hair: 0x171310, beard: true, phone: true, phase: 0.4 });
    addPerson({ x: 17.55, z: 5.0, path: [[17.55, 5.0], [17.55, 13.0]], speed: 0.44,
      shirt: 0x8a6a3b, pants: 0x2b3440, skin: 0xc99872, hair: 0x171310, watch: true, basket: true });

    // Kirish eshigidagi qo'riqchi
    addPerson({ x: -4.6, z: 16.85, rotY: Math.PI, shirt: 0x1e293b, pants: 0x0f172a,
      skin: 0xb87f58, hair: 0x171310, cap: true, capColor: 0x1e293b, badge: true, longSleeves: true, watch: true, phase: 0.5 });

    // Kassa navbati va peshtaxtadagi xaridorlar (orqasi kameraga qaragan)
    addPerson({ x: 10.1, z: 16.05, rotY: Math.PI, shirt: 0x8a4b5c, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, tunic: true, bag: true, basket: true, phase: 1.2 });
    addPerson({ x: 12.45, z: 16.6, rotY: Math.PI, shirt: 0x374151, pants: 0x334155,
      skin: 0xc99872, hair: 0x171310, beard: true, jacket: true, longSleeves: true, basket: true, phase: 2.5 });
    addPerson({ x: 11.65, z: 16.9, rotY: Math.PI, shirt: 0x2f5d4a, pants: 0x3b3b3b,
      skin: 0xd8ab86, hair: 0x171310, female: true, tunic: true, longSleeves: true, hijab: true, hijabColor: 0x5a6b4a, phone: true, phase: 4.1 });
    addPerson({ x: 4.1, z: 16.05, rotY: Math.PI, shirt: 0x3b5b7a, pants: 0x232a33,
      skin: 0xc99872, hair: 0x171310, watch: true, basket: true, phase: 3.4 });
    addPerson({ x: 15.95, z: 16.05, rotY: Math.PI, shirt: 0x2f5d4a, pants: 0x2b3440,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, bag: true, basket: true, phase: 0.9 });

    // Kassirlar — TezSavdo uniforma, naushnik-mikrofon, beyjik, peshtaxta orqasida
    addPerson({ x: 10, z: 14.08, rotY: 0, cashier: true, shirt: 0x0d7490, pants: 0x1f2937,
      skin: 0xc99872, hair: 0x171310, badge: true, longSleeves: true, phase: 0.3 });
    addPerson({ x: 4, z: 14.08, rotY: 0, cashier: true, shirt: 0x0d7490, pants: 0x1f2937,
      skin: 0xd8ab86, hair: 0x2a1d14, female: true, bun: true, badge: true, longSleeves: true, phase: 1.6 });
    addPerson({ x: 16, z: 14.08, rotY: 0, cashier: true, shirt: 0x0d7490, pants: 0x1f2937,
      skin: 0xb87f58, hair: 0x171310, badge: true, glasses: true, beard: true, longSleeves: true, phase: 3.2 });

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
            p.group.rotation.y = Math.atan2(dx, dz);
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
          p.legL.rotation.x *= 0.85;
          p.legR.rotation.x *= 0.85;
          p.kneeL.rotation.x *= 0.85;
          p.kneeR.rotation.x *= 0.85;
          p.group.position.y = 0;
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
            p.armL.rotation.x = -0.48 + sw * 0.03;
            p.elbowL.rotation.x = -0.14;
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
          p.legL.rotation.x *= 0.9;
          p.legR.rotation.x *= 0.9;
          p.kneeL.rotation.x *= 0.9;
          p.kneeR.rotation.x *= 0.9;
          // Subtle breathing & relaxed stance weight shift
          p.upperBody.rotation.y = Math.sin(p.phase * 0.35) * 0.03;
          p.upperBody.rotation.z = Math.sin(p.phase * 0.45) * 0.014;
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
              p.armL.rotation.x = -0.48 + Math.sin(p.phase) * 0.015;
              p.elbowL.rotation.x = -0.14;
            } else {
              p.armL.rotation.x = 0.04;
              p.elbowL.rotation.x = -0.16;
            }
          } else if (p.holdsBasket) {
            p.armL.rotation.x = -0.48 + Math.sin(p.phase) * 0.015;
            p.elbowL.rotation.x = -0.14;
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
    var basketRestPos = new THREE.Vector3(-0.27, -0.33, -0.64);
    carriedRig.position.copy(basketRestPos);
    carriedRig.rotation.set(0.22, 0.26, -0.04);
    camera.add(carriedRig);

    var basketShell = new THREE.Group();
    carriedRig.add(basketShell);

    var basketPlasticMat = new THREE.MeshStandardMaterial({
      color: 0x0d7490,
      roughness: 0.34,
      metalness: 0.12,
      envMapIntensity: 1.15
    });
    var basketRimMat = new THREE.MeshStandardMaterial({
      color: 0x3fc0d4,
      roughness: 0.28,
      metalness: 0.22
    });
    var basketWallMat = new THREE.MeshStandardMaterial({
      color: 0x0e7490,
      roughness: 0.36,
      metalness: 0.1,
      transparent: true,
      opacity: 0.88
    });

    // Basket floor + 4 tapered walls + top rim + dual handles
    var cbFloor = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.018, 0.26), basketPlasticMat);
    basketShell.add(cbFloor);

    [
      [0, 0.075, -0.125, 0.36, 0.14, 0.016],
      [0, 0.075,  0.125, 0.36, 0.14, 0.016],
      [-0.175, 0.075, 0, 0.016, 0.14, 0.25],
      [ 0.175, 0.075, 0, 0.016, 0.14, 0.25]
    ].forEach(function (d) {
      var wMesh = new THREE.Mesh(new THREE.BoxGeometry(d[3], d[4], d[5]), basketWallMat);
      wMesh.position.set(d[0], d[1], d[2]);
      basketShell.add(wMesh);
    });

    [
      [0, 0.148, -0.128, 0.38, 0.022, 0.024],
      [0, 0.148,  0.128, 0.38, 0.022, 0.024],
      [-0.18, 0.148, 0, 0.024, 0.022, 0.27],
      [ 0.18, 0.148, 0, 0.024, 0.022, 0.27]
    ].forEach(function (r) {
      var rMesh = new THREE.Mesh(new THREE.BoxGeometry(r[3], r[4], r[5]), basketRimMat);
      rMesh.position.set(r[0], r[1], r[2]);
      basketShell.add(rMesh);
    });

    // Ergonomic folded dark handles
    [-0.04, 0.04].forEach(function (hx) {
      var hBar = new THREE.Mesh(new THREE.BoxGeometry(0.022, 0.018, 0.26), darkMetalMat);
      hBar.position.set(hx, 0.19, 0);
      basketShell.add(hBar);
    });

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
    var skinMat = new THREE.MeshStandardMaterial({ color: 0xc98d63, roughness: 0.56, metalness: 0.02, emissive: 0x26150d, emissiveIntensity: 0.12 });
    var sleeveMat = new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.84, bumpMap: fabricBumpTex, bumpScale: 0.004 });

    function makeHandModel(scale) {
      var g = new THREE.Group();
      var palm = new THREE.Mesh(getSphGeo(0.061, 14, 10), skinMat);
      palm.scale.set(0.84, 0.52, 1.02);
      palm.position.set(0, 0.012, -0.012);
      g.add(palm);
      for (var fi = 0; fi < 4; fi++) {
        var fx = -0.034 + fi * 0.0226;
        var prox = new THREE.Mesh(getCylGeo(0.0092, 0.0104, 0.05, 8), skinMat);
        prox.position.set(fx, 0.002, -0.062);
        prox.rotation.x = 1.16;
        g.add(prox);
        var dist = new THREE.Mesh(getCylGeo(0.0082, 0.0092, 0.038, 8), skinMat);
        dist.position.set(fx, -0.017, -0.075);
        dist.rotation.x = 2.15;
        g.add(dist);
        var tip = new THREE.Mesh(getSphGeo(0.009, 8, 6), skinMat);
        tip.position.set(fx, -0.033, -0.068);
        g.add(tip);
      }
      var thumb = new THREE.Mesh(getCylGeo(0.0124, 0.014, 0.05, 8), skinMat);
      thumb.position.set(-0.054, 0.002, -0.026);
      thumb.rotation.z = 1.02;
      thumb.rotation.x = 0.66;
      g.add(thumb);
      var wrist = new THREE.Mesh(getCylGeo(0.029, 0.035, 0.14, 12), skinMat);
      wrist.position.set(0, -0.072, 0.01);
      wrist.rotation.x = 0.12;
      g.add(wrist);
      var cuff = new THREE.Mesh(getCylGeo(0.041, 0.045, 0.032, 12), sleeveMat);
      cuff.position.set(0, -0.146, 0.018);
      cuff.rotation.x = 0.12;
      g.add(cuff);
      var sleeve = new THREE.Mesh(getCylGeo(0.044, 0.052, 0.22, 12), sleeveMat);
      sleeve.position.set(0, -0.268, 0.03);
      sleeve.rotation.x = 0.12;
      g.add(sleeve);
      g.scale.setScalar(scale);
      return g;
    }

    // Compact horizontal pushing hand resting cleanly ON TOP of the trolley handlebar (no floating vertical rods)
    function makeGripHand(side) {
      var g = new THREE.Group();
      var palm = new THREE.Mesh(getSphGeo(0.046, 12, 10), skinMat);
      palm.scale.set(0.92, 0.48, 1.08);
      palm.position.set(0, 0.022, 0.012);
      g.add(palm);
      for (var fi = 0; fi < 4; fi++) {
        var fx = -0.026 + fi * 0.0175;
        var f1 = new THREE.Mesh(getCylGeo(0.0075, 0.0085, 0.036, 8), skinMat);
        f1.position.set(fx, 0.012, -0.024);
        f1.rotation.x = 1.35;
        g.add(f1);
        var f2 = new THREE.Mesh(getCylGeo(0.0068, 0.0075, 0.028, 8), skinMat);
        f2.position.set(fx, -0.006, -0.032);
        f2.rotation.x = 2.55;
        g.add(f2);
      }
      var th = new THREE.Mesh(getCylGeo(0.009, 0.010, 0.038, 8), skinMat);
      th.position.set(-side * 0.038, 0.008, 0.0);
      th.rotation.z = side * 0.95;
      th.rotation.x = 0.7;
      g.add(th);
      var wrist = new THREE.Mesh(getCylGeo(0.026, 0.031, 0.11, 10), skinMat);
      wrist.position.set(side * 0.012, 0.018, 0.088);
      wrist.rotation.x = Math.PI / 2 - 0.12;
      g.add(wrist);
      var cuff = new THREE.Mesh(getCylGeo(0.036, 0.044, 0.24, 12), sleeveMat);
      cuff.position.set(side * 0.032, 0.002, 0.245);
      cuff.rotation.x = Math.PI / 2 - 0.14;
      cuff.rotation.z = -side * 0.10;
      g.add(cuff);
      return g;
    }

    var basketHand = makeHandModel(1.0);
    basketHand.position.set(0.01, 0.235, 0.0);
    basketHand.rotation.x = -0.2;
    basketHand.visible = false;
    carriedRig.add(basketHand);

    var trolleyHandL = makeGripHand(-1);
    trolleyHandL.position.set(-0.165, 0.942, 0.45);
    trolleyHandL.visible = false;
    trolleyRig.add(trolleyHandL);
    var trolleyHandR = makeGripHand(1);
    trolleyHandR.position.set(0.165, 0.942, 0.45);
    trolleyHandR.visible = false;
    trolleyRig.add(trolleyHandR);
    var trolleySleeves = [];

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
      carriedRig.visible = walking && carryMode === "basket";
      trolleyRig.visible = walking && carryMode === "trolley";
      basketHand.visible = walking && carryMode === "basket";
      trolleyHandL.visible = walking && carryMode === "trolley";
      trolleyHandR.visible = walking && carryMode === "trolley";
      for (var tsi = 0; tsi < trolleySleeves.length; tsi++) {
        trolleySleeves[tsi].visible = walking && carryMode === "trolley";
      }
      if (typeof inspectHand !== "undefined") inspectHand.visible = heldState ? heldState.active : false;
    }

    function placeTrolleyNow() {
      var fx = -Math.sin(player.yaw);
      var fz = -Math.cos(player.yaw);
      var tx = player.x + fx * TROLLEY_DIST;
      var tz = player.z + fz * TROLLEY_DIST;
      if (typeof isTrolleyBlocked === "function" && isTrolleyBlocked(tx, tz)) {
        tx = player.x + fx * 1.24;
        tz = player.z + fz * 1.24;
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

    var inspectHand = makeHandModel(0.92);
    inspectHand.position.set(0.12, -0.03, 0.04);
    inspectHand.rotation.set(-0.22, 0.28, -0.18);
    inspectHand.visible = false;
    inspectRig.add(inspectHand);

    var heldState = {
      active: false,
      product: null,
      mesh: null,
      lerpT: 0,
      startLocal: new THREE.Vector3(),
      rotX: 0.14,
      rotY: -0.35,
      autoSpin: true
    };

    function clearHeldMesh() {
      if (heldState.mesh) {
        inspectRig.remove(heldState.mesh);
      }
      heldState.active = false;
      heldState.product = null;
      heldState.mesh = null;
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

      // Convert shelf world position into camera local coordinates for seamless pickup flight!
      var worldStart = new THREE.Vector3();
      node.group.getWorldPosition(worldStart);
      worldStart.y += 0.15;
      camera.updateMatrixWorld();
      var localStart = camera.worldToLocal(worldStart.clone());

      inspectRig.position.copy(localStart);
      inspectRig.add(pivot);
      inspectHand.visible = true;

      heldState.active = true;
      heldState.product = p;
      heldState.mesh = pivot;
      heldState.startLocal.copy(localStart);
      heldState.lerpT = 0;
      heldState.rotX = 0.14;
      heldState.rotY = -0.35;
      heldState.autoSpin = true;

      if (p.plu) {
        paintScaleScreen(p.qtyStep.toFixed(3) + " kg", p.plu + " · " + fmtMoney(p.price * p.qtyStep));
      }
    }

    // Camera-local flyers (from held hand -> into carried basket, OR from shelf -> into carried basket!)
    var localFlyers = [];
    var laserPulse = 0;
    var receiptPop = 0;

    function releaseHeldToShelf() {
      if (!heldState.active || !heldState.product) {
        clearHeldMesh();
        return;
      }
      var p = heldState.product;
      var node = productNodes[p.id];
      if (node && heldState.mesh) {
        var worldEnd = new THREE.Vector3();
        node.group.getWorldPosition(worldEnd);
        worldEnd.y += 0.14;
        camera.updateMatrixWorld();
        var localEnd = camera.worldToLocal(worldEnd);
        var returningMesh = heldState.mesh;
        inspectRig.remove(returningMesh);
        returningMesh.position.copy(inspectRig.position);
        camera.add(returningMesh);
        localFlyers.push({
          mesh: returningMesh,
          start: inspectRig.position.clone(),
          end: localEnd,
          arc: 0.10,
          t: 0,
          speed: 3.4,
          onDone: null
        });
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
      var startLocal;
      if (fromHand && heldState.active && heldState.mesh) {
        flyMesh = heldState.mesh;
        inspectRig.remove(flyMesh);
        startLocal = inspectRig.position.clone();
        clearHeldMesh();
      } else {
        flyMesh = buildSingleProductMesh(p, node.pkgTex, true);
        flyMesh.scale.setScalar(0.68);
        var worldStart = new THREE.Vector3();
        node.group.getWorldPosition(worldStart);
        worldStart.y += 0.15;
        camera.updateMatrixWorld();
        startLocal = camera.worldToLocal(worldStart);
      }

      var targetLocal =
        viewMode === "walk"
          ? (carryMode === "trolley"
              ? (function () {
                  trolleyRig.updateMatrixWorld();
                  camera.updateMatrixWorld();
                  var cartPt = trolleyRig.localToWorld(new THREE.Vector3(0, 0.54, -0.06));
                  return camera.worldToLocal(cartPt);
                })()
              : basketRestPos.clone().add(new THREE.Vector3(0, 0.10, 0)))
          : camera.worldToLocal(new THREE.Vector3(10, 1.05, 15.05));

      flyMesh.position.copy(startLocal);
      camera.add(flyMesh);

      localFlyers.push({
        mesh: flyMesh,
        start: startLocal,
        end: targetLocal,
        arc: fromHand ? 0.16 : 0.26,
        t: 0,
        speed: fromHand ? 3.2 : 2.3,
        onDone: function () {
          basketBump = 1.0;
          syncCarriedBasket(basketUnits);
        }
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

    var orbit = {
      pos: new THREE.Vector3(OVERVIEW_CAM.pos[0], OVERVIEW_CAM.pos[1], OVERVIEW_CAM.pos[2]),
      target: new THREE.Vector3(OVERVIEW_CAM.target[0], OVERVIEW_CAM.target[1], OVERVIEW_CAM.target[2]),
      goalPos: new THREE.Vector3(OVERVIEW_CAM.pos[0], OVERVIEW_CAM.pos[1], OVERVIEW_CAM.pos[2]),
      goalTarget: new THREE.Vector3(OVERVIEW_CAM.target[0], OVERVIEW_CAM.target[1], OVERVIEW_CAM.target[2]),
      spherical: new THREE.Spherical()
    };
    orbit.spherical.setFromVector3(orbit.goalPos.clone().sub(orbit.goalTarget));

    function isBlocked(nx, nz) {
      if (nx < ROOM_BOUNDS.minX || nx > ROOM_BOUNDS.maxX || nz < ROOM_BOUNDS.minZ || nz > ROOM_BOUNDS.maxZ) {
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

    function setCameraPreset(key) {
      if (key === "overview") {
        viewMode = "overview";
        carriedRig.visible = false;
        trolleyRig.visible = false;
        if (typeof syncCarryVisibility === "function") syncCarryVisibility();
        orbit.goalPos.set(OVERVIEW_CAM.pos[0], OVERVIEW_CAM.pos[1], OVERVIEW_CAM.pos[2]);
        orbit.goalTarget.set(OVERVIEW_CAM.target[0], OVERVIEW_CAM.target[1], OVERVIEW_CAM.target[2]);
        orbit.spherical.setFromVector3(orbit.goalPos.clone().sub(orbit.goalTarget));
        if (document.pointerLockElement && document.exitPointerLock) {
          try { document.exitPointerLock(); } catch (e) {}
        }
        return;
      }
      viewMode = "walk";
      if (typeof syncCarryVisibility === "function") syncCarryVisibility();
      var wp = WALK_WAYPOINTS[key] || WALK_WAYPOINTS.walk;
      player.goalX = wp.x;
      player.goalZ = wp.z;
      player.goalYaw = wp.yaw;
      player.goalPitch = wp.pitch;
      player.autoGliding = true;
    }

    function isTrolleyBlocked(tx, tz) {
      var pad = 0.28;
      if (tx < ROOM_BOUNDS.minX + pad || tx > ROOM_BOUNDS.maxX - pad || tz < ROOM_BOUNDS.minZ + pad || tz > ROOM_BOUNDS.maxZ - pad) {
        return true;
      }
      return isBlocked(tx, tz) || isBlocked(tx + pad, tz) || isBlocked(tx - pad, tz) || isBlocked(tx, tz + pad) || isBlocked(tx, tz - pad);
    }

    function focusProductBriefly(p) {
      if (!p || !p.pos) return;
      viewMode = "walk";
      if (typeof syncCarryVisibility === "function") syncCarryVisibility();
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
      player.goalX = standX;
      player.goalZ = standZ;
      player.goalYaw = Math.atan2(standX - p.pos[0], standZ - p.pos[2]);
      player.goalPitch = Math.max(-0.42, Math.min(0.25, (p.pos[1] - EYE_HEIGHT) * 0.45));
      player.autoGliding = true;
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
          syncCarryVisibility();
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
            syncCarryVisibility();
            hooks.onModeChanged("walk");
          }
        }
      }
    });

    window.addEventListener("keyup", function (e) {
      delete keysDown[e.key.toLowerCase()];
    });

    function resize() {
      if (!viewport) return;
      var w = Math.max(280, wrap.clientWidth || viewport.clientWidth);
      var h = Math.max(260, wrap.clientHeight || viewport.clientHeight || 480);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h, false);
    }
    resize();
    if ("ResizeObserver" in window) {
      new ResizeObserver(resize).observe(wrap);
    } else {
      window.addEventListener("resize", resize);
    }

    function refreshTheme() {
      var dark = getTheme() === "dark";
      scene.background = new THREE.Color(dark ? 0x0b1116 : 0xe9e6de);
      scene.fog = new THREE.Fog(dark ? 0x0b1116 : 0xe9e6de, 24, 52);
      wallMat.color.setHex(dark ? 0x161f26 : 0xf4f2ec);
      ceilingMat.color.setHex(dark ? 0x0e1419 : 0x1e262d);
      hemiLight.intensity = dark ? 0.72 : 0.94;
      keyLight.intensity = dark ? 1.18 : 1.42;
      entranceFillLight.intensity = dark ? 0.24 : 0.44;
      paintFloor(dark);
      paintOutdoorSky(dark);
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
    var running = true;
    var rafId = 0;
    var prevTime = performance.now();
    var fpsFrames = 0;
    var fpsAccum = 0;
    var centerNDC = new THREE.Vector2(0, 0);
    var tmpHaloPos = new THREE.Vector3();

    function tick(now) {
      if (!running) {
        rafId = 0;
        return;
      }
      rafId = requestAnimationFrame(tick);
      if (document.hidden) {
        prevTime = now;
        return;
      }

      var dt = Math.min(0.05, Math.max(0.0005, (now - prevTime) / 1000));
      prevTime = now;

      fpsFrames++;
      fpsAccum += dt;
      if (fpsAccum >= 0.45) {
        var fps = Math.round(fpsFrames / fpsAccum);
        if (fpsBadge) fpsBadge.textContent = fps + " FPS · 3D PBR";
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
        camera.position.set(player.x, EYE_HEIGHT + headBobY, player.z);
        camera.rotation.set(player.pitch, player.yaw, 0, "YXZ");

        syncCarryVisibility();
        // Natural physical sway & drop-bounce on the carried 3D shopping basket!
        var swayX = (!reducedMotion ? Math.cos(player.bobPhase) * 0.010 * Math.min(1, player.speedMag / 2.4) : 0) - Math.max(-0.03, Math.min(0.03, player.yawVel * 0.008));
        var swayY = (!reducedMotion ? Math.abs(Math.sin(player.bobPhase)) * -0.012 * Math.min(1, player.speedMag / 2.4) : 0) - basketBump * 0.035;
        carriedRig.position.x += (basketRestPos.x + swayX - carriedRig.position.x) * smoothAlpha;
        carriedRig.position.y += (basketRestPos.y + swayY - carriedRig.position.y) * smoothAlpha;
        carriedRig.position.z = basketRestPos.z;
        if (carryMode === "trolley" && trolleyRig.visible) {
          // Grounded floor-rolling shopping trolley ahead of player (never lifts or crams into chest!)
          var cartFx = -Math.sin(player.yaw);
          var cartFz = -Math.cos(player.yaw);
          var cartRx = Math.cos(player.yaw);
          var cartRz = -Math.sin(player.yaw);
          var walkingF = Math.min(1, player.speedMag / 2.4);
          var cartSway = (!reducedMotion ? Math.sin(player.bobPhase * 0.62) * 0.015 * walkingF : 0);
          var cartTx = player.x + cartFx * TROLLEY_DIST + cartRx * cartSway;
          var cartTz = player.z + cartFz * TROLLEY_DIST + cartRz * cartSway;
          if (isTrolleyBlocked(cartTx, cartTz)) {
            var tryDists = [1.34, 1.24];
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
      }

      // Held 3D Product in Right Hand (smooth arrival + interactive 360° spin)
      if (heldState.active && heldState.mesh) {
        heldState.lerpT = Math.min(1, heldState.lerpT + dt * 4.5);
        var ease = 1 - Math.pow(1 - heldState.lerpT, 3);
        inspectRig.position.lerpVectors(heldState.startLocal, inspectRestPos, ease);
        if (heldState.autoSpin && !reducedMotion) {
          heldState.rotY += dt * 0.85;
        }
        heldState.mesh.rotation.set(heldState.rotX, heldState.rotY, 0);
      }

      // Camera-local parabolic flyers (shelf/hand -> carried basket!)
      for (var fi = localFlyers.length - 1; fi >= 0; fi--) {
        var fl = localFlyers[fi];
        fl.t += dt * fl.speed;
        if (fl.t >= 1) {
          camera.remove(fl.mesh);
          if (fl.onDone) fl.onDone();
          localFlyers.splice(fi, 1);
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
      renderer.render(scene, camera);
    }

    rafId = requestAnimationFrame(tick);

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
      setCarryMode: setCarryMode,
      setVirtualKey: setVirtualKey,
      interactAimed: interactAimed,
      resize: resize,
      highlightProduct: function (id) {
        externalHighlightId = id;
      },
      setActive: function (active) {
        if (active && !running) {
          running = true;
          prevTime = performance.now();
          if (!rafId) rafId = requestAnimationFrame(tick);
        } else if (!active && running) {
          running = false;
        }
      }
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initDemoMarket);
  } else {
    initDemoMarket();
  }
})();
