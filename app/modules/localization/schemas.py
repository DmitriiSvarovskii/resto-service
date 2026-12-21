from typing import Annotated, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.validation import SafeText


class Preference(BaseModel):
    model_config = ConfigDict(extra="forbid")
    language_code: SafeText | None = Field(max_length=35)


class TranslationPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: SafeText | None = Field(default=None, min_length=1, max_length=200)
    description: SafeText | None = Field(default=None, max_length=2000)

    @model_validator(mode="after")
    def nonempty(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("Empty translation")
        return self


TranslationChanges = Annotated[
    dict[SafeText, TranslationPatch | None], Field(min_length=1, max_length=32)
]
TranslationsView = dict[str, dict[str, str | None]]


class LanguageView(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    code: str
    native_name: str


class LanguageStats(LanguageView):
    is_enabled: bool
    total: int
    translated: int
    missing: int
    percent: float


class RestaurantLanguages(BaseModel):
    default_language_code: str
    source_language_code: str | None
    languages: list[LanguageStats]


class LanguageSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_language_code: SafeText | None = Field(default=None, max_length=35)
    enabled_language_codes: list[SafeText] | None = Field(default=None, max_length=32)

    @model_validator(mode="after")
    def supplied(self) -> Self:
        if not self.model_fields_set or any(
            getattr(self, field) is None for field in self.model_fields_set
        ):
            raise ValueError("Provide settings without nulls")
        codes = self.enabled_language_codes
        if codes is not None and len(set(codes)) != len(codes):
            raise ValueError("Duplicate language")
        return self
