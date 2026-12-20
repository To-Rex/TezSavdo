from pydantic import BaseModel, ConfigDict, Field


class AlembicVersionCreate(BaseModel):
    """POST /api/v1/admin/alembic-version/create (faqat SUPERADMIN): alembic_version jadvaliga qator qo'shadi."""

    version_num: str = Field(
        ..., max_length=32, description="Alembic migration version raqami (revision id, migrations/versions dagi fayl identifikatori). Mavjud bo'lsa 400.", examples=["3857bcf60c5a"]
    )

    model_config = ConfigDict(json_schema_extra={"examples": [{"version_num": "3857bcf60c5a"}]})


class AlembicVersionResponse(BaseModel):
    version_num: str = Field(description="Alembic migration version raqami (revision id).", examples=["3857bcf60c5a"])

    model_config = ConfigDict(from_attributes=True)
