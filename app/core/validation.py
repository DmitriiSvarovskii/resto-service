from typing import Annotated

from pydantic import AfterValidator, StringConstraints


def postgres_text(value: str) -> str:
    if "\x00" in value:
        raise ValueError("Invalid text")
    value.encode("utf-8")
    return value


SafeText = Annotated[str, AfterValidator(postgres_text)]
Phone = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=40),
    AfterValidator(postgres_text),
]
