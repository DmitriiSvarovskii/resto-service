"""Immutable WebP variants of product photos."""

import os
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile

from PIL import Image

SIZES = (256, 672)


def variant(path: Path, size: int) -> Path:
    return path.with_name(f"{path.stem}-{size}.webp")


def previews(image: Image.Image, original: bytes, sizes: tuple[int, ...]) -> dict[int, bytes]:
    results: dict[int, bytes] = {}
    for size in sizes:
        if max(image.size) <= size:
            results[size] = original
            continue
        with image.copy() as small:
            small.thumbnail((size, size), Image.Resampling.LANCZOS)
            small.info.clear()
            output = BytesIO()
            small.save(output, "WEBP", quality=88, method=4)
            data = output.getvalue()
            results[size] = data if len(data) < len(original) else original
    return results


def make_public(path: Path, directory: Path) -> None:
    gid = directory.stat().st_gid
    if path.stat().st_gid != gid:
        os.chown(path, -1, gid)
    path.chmod(0o640)


def install(path: Path, data: bytes, private: bool = False) -> None:
    with NamedTemporaryFile(dir=path.parent, prefix=".preview-", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(data)
            file.close()
            if not private:
                make_public(temporary, path.parent)
            # Atomic publication without replacing a concurrent writer.
            os.link(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def remove_family(path: Path) -> None:
    path.unlink(missing_ok=True)
    for size in SIZES:
        variant(path, size).unlink(missing_ok=True)
