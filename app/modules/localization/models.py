from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, ForeignKeyConstraint, Index, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Language(Base):
    __tablename__ = "languages"
    __table_args__ = (
        CheckConstraint("code ~ '^[a-z]{2,8}(-[a-z0-9]{1,8})*$'", name="ck_language_code"),
        CheckConstraint("native_name ~ '[^[:space:]]'", name="ck_language_native_name"),
    )

    code: Mapped[str] = mapped_column(String(35), primary_key=True)
    native_name: Mapped[str] = mapped_column(String(100))


class RestaurantLanguage(Base):
    __tablename__ = "restaurant_languages"
    __table_args__ = (
        CheckConstraint("language_code <> 'en' OR is_enabled", name="ck_restaurant_en_enabled"),
        Index("ix_restaurant_languages_code", "language_code"),
    )

    restaurant_id: Mapped[UUID] = mapped_column(
        ForeignKey("restaurants.id", ondelete="CASCADE"), primary_key=True
    )
    language_code: Mapped[str] = mapped_column(
        String(35), ForeignKey("languages.code", ondelete="RESTRICT"), primary_key=True
    )
    is_enabled: Mapped[bool] = mapped_column(server_default=true())


class RestaurantTranslation(Base):
    __tablename__ = "restaurant_translations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "language_code"],
            ["restaurant_languages.restaurant_id", "restaurant_languages.language_code"],
            ondelete="CASCADE",
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_restaurant_translations_name"),
        CheckConstraint(
            "name IS NOT NULL OR description IS NOT NULL", name="ck_restaurant_translations_content"
        ),
    )

    restaurant_id: Mapped[UUID] = mapped_column(primary_key=True)
    language_code: Mapped[str] = mapped_column(String(35), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(2000))


class CategoryTranslation(Base):
    __tablename__ = "category_translations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "language_code"],
            ["restaurant_languages.restaurant_id", "restaurant_languages.language_code"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "category_id"],
            ["categories.restaurant_id", "categories.id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_category_translations_batch", "restaurant_id", "language_code", "category_id"
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_category_translations_name"),
        CheckConstraint(
            "name IS NOT NULL OR description IS NOT NULL", name="ck_category_translations_content"
        ),
    )

    restaurant_id: Mapped[UUID] = mapped_column(primary_key=True)
    category_id: Mapped[UUID] = mapped_column(primary_key=True)
    language_code: Mapped[str] = mapped_column(String(35), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(2000))


class ProductTranslation(Base):
    __tablename__ = "product_translations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "language_code"],
            ["restaurant_languages.restaurant_id", "restaurant_languages.language_code"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "product_id"],
            ["products.restaurant_id", "products.id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_product_translations_batch", "restaurant_id", "language_code", "product_id"
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_product_translations_name"),
        CheckConstraint(
            "name IS NOT NULL OR description IS NOT NULL", name="ck_product_translations_content"
        ),
    )

    restaurant_id: Mapped[UUID] = mapped_column(primary_key=True)
    product_id: Mapped[UUID] = mapped_column(primary_key=True)
    language_code: Mapped[str] = mapped_column(String(35), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(2000))


class ModifierGroupTranslation(Base):
    __tablename__ = "modifier_group_translations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "language_code"],
            ["restaurant_languages.restaurant_id", "restaurant_languages.language_code"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "modifier_group_id"],
            ["modifier_groups.restaurant_id", "modifier_groups.id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_modifier_group_translations_batch",
            "restaurant_id",
            "language_code",
            "modifier_group_id",
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_modifier_group_translations_name"),
        CheckConstraint(
            "name IS NOT NULL OR description IS NOT NULL",
            name="ck_modifier_group_translations_content",
        ),
    )

    restaurant_id: Mapped[UUID] = mapped_column(primary_key=True)
    modifier_group_id: Mapped[UUID] = mapped_column(primary_key=True)
    language_code: Mapped[str] = mapped_column(String(35), primary_key=True)
    name: Mapped[str | None] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(2000))


class ModifierTranslation(Base):
    __tablename__ = "modifier_translations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["restaurant_id", "language_code"],
            ["restaurant_languages.restaurant_id", "restaurant_languages.language_code"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["restaurant_id", "modifier_id"],
            ["modifiers.restaurant_id", "modifiers.id"],
            ondelete="CASCADE",
        ),
        Index(
            "ix_modifier_translations_batch", "restaurant_id", "language_code", "modifier_id"
        ),
        CheckConstraint("name ~ '[^[:space:]]'", name="ck_modifier_translations_name"),
    )

    restaurant_id: Mapped[UUID] = mapped_column(primary_key=True)
    modifier_id: Mapped[UUID] = mapped_column(primary_key=True)
    language_code: Mapped[str] = mapped_column(String(35), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
