from typing import Annotated

from pydantic import AfterValidator


def postgres_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Invalid text")
    value.encode("utf-8")
    return value


SafeText = Annotated[str, AfterValidator(postgres_text)]
