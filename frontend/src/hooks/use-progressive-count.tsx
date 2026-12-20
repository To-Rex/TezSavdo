import { useEffect, useRef, useState, type RefObject } from "react";

const STEP = 150;

/**
 * Uzun ro'yxatlarni bosqichma-bosqich chizish.
 *
 * Minglab qatorni birdaniga chizish sahifani bir necha yuz millisekundga
 * "qotiradi". Bu yerda avval birinchi `step` ta qator chiziladi, foydalanuvchi
 * ro'yxat oxiriga yaqinlashganda — keyingilari. Hisob-kitoblar (jami soni,
 * yig'indilar, eksport) to'liq ma'lumot ustida avvalgidek ishlaydi.
 *
 * Kichik ro'yxatlar (2 × step dan kam) darhol to'liq chiziladi — ular uchun
 * hech narsa o'zgarmaydi.
 *
 * `resetKey` — ro'yxatning o'zi (filtr, saralash yoki yangi ma'lumot kelganda
 * yangi massiv): o'zgarsa hisob boshidan boshlanadi.
 */
export function useProgressiveCount(total: number, resetKey: unknown, step = STEP) {
  const initial = total <= step * 2 || typeof IntersectionObserver === "undefined" ? total : step;
  const [state, setState] = useState({ key: resetKey, count: initial });

  let count = state.count;
  if (state.key !== resetKey) {
    count = initial;
    setState({ key: resetKey, count });
  }

  const hasMore = count < total;
  const sentinelRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const el = sentinelRef.current;
    if (!hasMore || !el) return;
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((entry) => entry.isIntersecting)) {
        setState((prev) =>
          prev.key === resetKey ? { key: prev.key, count: prev.count + step } : prev,
        );
      }
    });
    observer.observe(el);
    return () => observer.disconnect();
    // `count` bog'liqlikda: har o'sishdan keyin belgi qayta kuzatiladi — hali ham
    // ko'rinib tursa (ro'yxat ekrandan qisqa), yana o'sadi.
  }, [hasMore, count, step, resetKey]);

  return { count: hasMore ? count : total, hasMore, sentinelRef };
}

/**
 * Ro'yxatdan keyin qo'yiladigan ko'rinmas belgi. Ro'yxat oxiridan ~1500px
 * yuqoridan boshlanadi — foydalanuvchi oxiriga yetmasdan keyingi qism tayyor bo'ladi.
 */
export function ProgressiveSentinel({
  sentinelRef,
}: {
  sentinelRef: RefObject<HTMLDivElement | null>;
}) {
  return (
    <div aria-hidden className="relative h-px">
      <div
        ref={sentinelRef}
        className="pointer-events-none absolute bottom-0 left-0 h-[1500px] w-px"
      />
    </div>
  );
}
