"""Konfiguratsiya paketi. Birinchi bo'lib vaqt zonasi o'rnatiladi — hamma
`datetime.now()` va DB ulanishlari shundan keyin (config/timezone.py)."""
from config import timezone as _timezone  # noqa: F401  (import effekti: TZ o'rnatiladi)
