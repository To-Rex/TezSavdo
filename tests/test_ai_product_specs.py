"""MX Agent tovar tavsiflarini (specs) BILADI va yubora oladi.

    uv run python -m unittest tests.test_ai_product_specs -v

Uch qavat: (1) 1C `PRODUCT` hujjati — `specs` kaliti registrdagi HAMMA maydon bilan (yangi maydon qo'shilsa
matn o'zi yangilanadi); (2) bilim xaritasi — `products` ustunlari va hisob qoidasi; (3) panel amallari
katalogi — tovar yaratish/tahrirlash amali bor va `specs` maydoni ko'rinadi (MX Agent shu orqali yozadi).
"""
import unittest
from types import SimpleNamespace


class EntityDocTests(unittest.TestCase):
    def test_1c_product_documents_every_spec_field(self):
        from apps.product import specs
        from apps.retail_admin.ai_assistant import get_1c_entity

        out = get_1c_entity("PRODUCT")
        key = next((k for k in out["keys"] if k["key"] == "specs"), None)
        self.assertIsNotNone(key, "PRODUCT kalitlarida `specs` yo'q")
        for field in specs.FIELDS:
            self.assertIn(f"`{field.name}`", key["description"], field.name)
        self.assertTrue(any("Tovar tavsiflari" in x["title"] for x in out["named_examples"]))
        self.assertTrue(any("specs" in note for note in out["notes"]))

    def test_1c_product_documents_models_and_descriptions(self):
        from apps.retail_admin.ai_assistant import get_1c_entity

        out = get_1c_entity("PRODUCT")
        keys = {k["key"] for k in out["keys"]}
        self.assertTrue({"description", "description_html", "models"} <= keys)
        models = next(k for k in out["keys"] if k["key"] == "models")
        self.assertIn("colors", models["description"])
        self.assertIn("specs", models["description"])

    def test_knowledge_map_and_rules_know_specs(self):
        from apps.ai_chat import knowledge

        scope = SimpleNamespace(signature=lambda: "ai-test", table_allowed=lambda name: True)
        text = knowledge.schema_map(scope)
        for col in ("height_mm", "width_mm", "weight_g", "warranty_months", "country_of_origin",
                    "color_swatches", "image_colors"):
            self.assertIn(col, text, col)
        self.assertIn("Tovar tavsiflari", text)                 # HISOB QOIDALARI qatori
        self.assertIn("`specs`", text)

    def test_api_map_points_to_the_entity(self):
        import app as app_module

        from apps.ai_chat import knowledge

        text = knowledge.api_map(app_module.app)
        self.assertIn("PRODUCT", text)
        self.assertIn("tovar tavsiflari", text.lower())


class ActionCatalogTests(unittest.TestCase):
    def test_agent_can_create_and_edit_products_with_specs(self):
        """Panel amallari katalogida tovar yaratish/tahrirlash BOR (fayl parametri uni yashirmasin) va `specs` ko'rinadi."""
        from apps.ai_chat import actions

        cat = actions.catalog()
        for path in ("/retail-admin/products/create", "/retail-admin/products/{product_id}/update"):
            action = next((a for a in cat if a.path == path), None)
            self.assertIsNotNone(action, f"{path} amallar katalogida yo'q")
            self.assertIn("specs", [f[0] for f in action.fields], path)

    def test_agent_can_create_categories_and_brands(self):
        """Kategoriya / brend qo'shish ham katalogda — ixtiyoriy rasm `File(...)` parametr bo'lib uni yashirmasin."""
        from apps.ai_chat import actions

        paths = {a.path for a in actions.catalog()}
        for path in ("/retail-admin/catalog/category", "/retail-admin/catalog/brand"):
            self.assertIn(path, paths)


class ReadJsonTests(unittest.TestCase):
    def test_read_json(self):
        from apps.product import specs

        self.assertIsNone(specs.read_json(None))
        self.assertEqual(specs.read_json('{"height_mm": 10}'), {"height_mm": 10})
        self.assertEqual(specs.read_json({"color": "oq"}), {"color": "oq"})
        with self.assertRaises(ValueError):
            specs.read_json("{buzuq")
        with self.assertRaises(ValueError):
            specs.read_json("[1, 2]")


class AgentKnowledgeTests(unittest.TestCase):
    """MX Agent yangi o'zgarishlarni biladi: `docs/AI_KNOWLEDGE.md` tizim matnida va `read_guide("updates")` da."""

    def test_recent_changes_and_models_are_in_the_prompt(self):
        from apps.ai_chat import agent
        from apps.ai_chat.scope import Scope
        from apps.user.models import UserType

        scope = Scope.of(SimpleNamespace(id=1, username="u", user_type=UserType.ADMIN, admin_sections=None,
                                         company_id=1))
        text = agent.system_prompt(scope)
        self.assertIn("SO'NGGI O'ZGARISHLAR", text)
        self.assertIn("models", text)
        self.assertIn("description_html", text)
        self.assertEqual(text, agent.system_prompt(scope))       # barqaror — kesh buzilmaydi

    def test_updates_guide_is_public_and_has_the_notes(self):
        from apps.retail_admin import api_docs

        self.assertIn("updates", api_docs.PUBLIC_GUIDES)
        guide = api_docs.render_guide("updates")
        self.assertIsNotNone(guide)
        self.assertIn("tovar modellari", guide.html.lower())
        self.assertIn("rang variantlari", guide.html.lower())
