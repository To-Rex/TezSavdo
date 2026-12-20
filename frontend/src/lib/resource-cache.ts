// 1C va API'dan olingan JSON javoblarning xotiradagi keshi:
// "avval oldingi javobni ko'rsat, fonda yangisini ol".
//
// Sahifaga qaytilganda oldingi javob darhol ko'rsatiladi (skelet chiqmaydi),
// fonda yangi javob so'raladi va farq qilsagina ekran yangilanadi. So'rovlar
// soni o'zgarmaydi — har safar avvalgidek serverga murojaat qilinadi.
//
// Kesh faqat shu brauzer oynasining xotirasida: sahifa qayta yuklansa yoki
// foydalanuvchi tizimdan chiqsa tozalanadi. Kalit — URL + Authorization, ya'ni
// boshqa foydalanuvchining javobi hech qachon ko'rsatilmaydi.

type Entry = { text: string; at: number };

const MAX_ENTRIES = 40;
/** Keshdagi JSON matnlarining umumiy uzunligi chegarasi (belgilar). */
const MAX_TOTAL_CHARS = 24_000_000;
/** Bundan eski javob ko'rsatilmaydi — odatdagidek yuklanish holati chiqadi. */
const MAX_AGE_MS = 10 * 60 * 1000;

// Map kiritish tartibini saqlaydi: boshidagi yozuv — eng uzoq ishlatilmagani.
const entries = new Map<string, Entry>();
const inflight = new Map<string, Promise<Loaded>>();
// clearResourceCache() dan oldin boshlangan so'rovlar keshga yozmasligi uchun.
let generation = 0;

type Loaded = { text: string; take: () => unknown };

function keyOf(url: string, init?: RequestInit): string {
  const auth = new Headers(init?.headers).get("authorization") ?? "";
  return `${auth}\n${url}`;
}

function peek(key: string): Entry | undefined {
  const entry = entries.get(key);
  if (!entry) return undefined;
  if (Date.now() - entry.at > MAX_AGE_MS) {
    entries.delete(key);
    return undefined;
  }
  return entry;
}

function remember(key: string, text: string) {
  entries.delete(key);
  entries.set(key, { text, at: Date.now() });

  let total = 0;
  for (const entry of entries.values()) total += entry.text.length;
  for (const [oldKey, entry] of entries) {
    if (entries.size <= MAX_ENTRIES && total <= MAX_TOTAL_CHARS) break;
    if (oldKey === key) break; // eng so'nggi javob har doim qoladi
    entries.delete(oldKey);
    total -= entry.text.length;
  }
}

function request(key: string, url: string, init?: RequestInit): Promise<Loaded> {
  const pending = inflight.get(key);
  if (pending) return pending;

  const startedIn = generation;
  const promise = (async (): Promise<Loaded> => {
    const res = await fetch(url, init);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const text = await res.text();
    // Yaroqsiz JSON keshga tushmaydi — xato avvalgidek chaqiruvchiga qaytadi.
    let parsed: unknown = JSON.parse(text);
    let taken = false;
    if (startedIn === generation) remember(key, text);
    return {
      text,
      // Har bir oluvchiga alohida obyekt: biri o'zgartirsa, boshqasiga ta'sir qilmaydi.
      take: () => {
        if (taken) return JSON.parse(text);
        taken = true;
        const value = parsed;
        parsed = undefined;
        return value;
      },
    };
  })();

  inflight.set(key, promise);
  const done = () => {
    if (inflight.get(key) === promise) inflight.delete(key);
  };
  promise.then(done, done);
  return promise;
}

export type CachedRequest<T> = {
  /** Shu so'rovning oldingi javobi (bo'lsa) — darhol ko'rsatish uchun. */
  cached: T | undefined;
  /** Serverdan yangi javob; `changed=false` — `cached` bilan bir xil. */
  fresh: Promise<{ data: T; changed: boolean }>;
};

/**
 * GET so'rovi: oldingi javob (bo'lsa) va yangi javob va'dasi.
 * `skipCache` — oldingi javob ko'rsatilmaydi (qo'lda "yangilash" tugmasi uchun).
 */
export function cachedJson<T>(
  url: string,
  init?: RequestInit,
  options?: { skipCache?: boolean },
): CachedRequest<T> {
  const key = keyOf(url, init);
  let cached: T | undefined;
  let cachedText: string | undefined;

  const entry = options?.skipCache ? undefined : peek(key);
  if (entry) {
    try {
      cached = JSON.parse(entry.text) as T;
      cachedText = entry.text;
    } catch {
      entries.delete(key);
    }
  }

  const fresh = request(key, url, init).then((loaded) => ({
    data: loaded.take() as T,
    changed: loaded.text !== cachedText,
  }));

  return { cached, fresh };
}

export type LoadHandlers<T> = {
  /** Ma'lumot: avval keshdan (bo'lsa), keyin serverdan — faqat farq qilsa. */
  onData: (data: T) => void;
  onError: (error: Error) => void;
  /** Kesh bo'lmasa `true`, javob (yoki xato) kelgach `false`. */
  onLoading: (loading: boolean) => void;
};

/**
 * `useEffect`/`useLayoutEffect` ichida ishlatish uchun: tozalash funksiyasini
 * qaytaradi — undan keyin eskirgan javob holatga yozilmaydi.
 */
export function loadJson<T>(
  url: string,
  init: RequestInit | undefined,
  handlers: LoadHandlers<T>,
  options?: { skipCache?: boolean },
): () => void {
  let cancelled = false;
  const { cached, fresh } = cachedJson<T>(url, init, options);

  if (cached !== undefined) {
    handlers.onData(cached);
    handlers.onLoading(false);
  } else {
    handlers.onLoading(true);
  }

  fresh.then(
    ({ data, changed }) => {
      if (cancelled) return;
      if (changed) handlers.onData(data);
      handlers.onLoading(false);
    },
    (error: unknown) => {
      if (cancelled) return;
      handlers.onError(error instanceof Error ? error : new Error(String(error)));
      handlers.onLoading(false);
    },
  );

  return () => {
    cancelled = true;
  };
}

/** Ma'lumot o'zgartirilgandan keyin (masalan PATCH) eski javobni keshdan olib tashlash. */
export function forgetJson(url: string, init?: RequestInit) {
  entries.delete(keyOf(url, init));
}

/** Tizimdan chiqishda chaqiriladi. */
export function clearResourceCache() {
  generation += 1;
  entries.clear();
  inflight.clear();
}
