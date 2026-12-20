"""Passkey (WebAuthn) — admin panelga parolsiz kirish (`docs/PASSKEY.md`).

Jadvallar markaziy bazada (`control_models.py`): passkey BITTA qidiruv bilan hisobni topishi kerak (login
so'ralmaydi), hisob esa markaziy superadmin (`control_users`) yoki biror kompaniya bazasidagi xodim bo'lishi
mumkin. Qoidalar — `service.py`, sahifa va yo'llar — `apps/retail_admin/passkey_pages.py`.
"""
