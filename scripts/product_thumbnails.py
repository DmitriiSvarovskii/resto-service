"""Check, generate or repair previews from published, immutable local product photos."""

import argparse
import os
import re
import stat
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from PIL import Image

from app.modules.admin.thumbnails import SIZES, make_public, previews, variant


def directories(parent: Path) -> Iterator[Path]:
    for child in sorted(parent.iterdir()):
        if child.is_symlink() or not child.is_dir():
            continue
        try:
            if str(UUID(child.name)) == child.name:
                yield child
        except ValueError:
            continue


def originals(products: Path) -> Iterator[Path]:
    for restaurant in directories(products):
        for product in directories(restaurant):
            for path in sorted(product.iterdir()):
                if (re.fullmatch(r"[a-f0-9]{32}\.webp", path.name)
                        and not path.is_symlink() and path.is_file()):
                    yield path


MAX_BYTES = 32 * 1024**2
DECODE_ERRORS = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


def read_photo(path: Path, info: os.stat_result) -> bytes:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Unsafe file")
    if info.st_size > MAX_BYTES:
        raise ValueError("Unexpected file size")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as file:
        if not unchanged(info, os.fstat(file.fileno())):
            raise ValueError("File changed")
        content = file.read(MAX_BYTES + 1)
        if len(content) != info.st_size or not unchanged(info, os.fstat(file.fileno())):
            raise ValueError("File changed")
        return content


def unchanged(before: os.stat_result, current: os.stat_result) -> bool:
    return (
        os.path.samestat(before, current)
        and before.st_size == current.st_size
        and before.st_ctime_ns == current.st_ctime_ns
    )


def validate(image: Image.Image) -> None:
    if max(image.size) > 1920 or getattr(image, "is_animated", False):
        raise ValueError("Unexpected dimensions or animation")
    image.load()


def valid(data: bytes, original: bytes, size: int) -> bool:
    if data == original:  # previews may deliberately reuse the validated original
        return True
    try:
        with Image.open(BytesIO(data), formats=("WEBP",)) as image:
            validate(image)
            return max(image.size) == size
    except DECODE_ERRORS:
        return False


def publish(
    source: Path, before: os.stat_result, target: Path, old: os.stat_result | None, data: bytes
) -> None:
    with NamedTemporaryFile(dir=target.parent, prefix=".preview-", delete=False) as file:
        temp = Path(file.name)
        try:
            file.write(data)
            file.close()
            make_public(temp, target.parent)
            ready = temp.stat()
            if not unchanged(before, source.lstat()):
                raise ValueError("Original changed")
            if old is None:
                os.link(temp, target)
            else:
                if not unchanged(old, target.lstat()):
                    raise ValueError("Preview changed")
                os.replace(temp, target)
            try:
                if not unchanged(before, source.lstat()):
                    raise ValueError("Original changed")
            except (FileNotFoundError, ValueError):
                if os.path.samestat(ready, target.lstat()):
                    target.unlink()
                raise
        finally:
            temp.unlink(missing_ok=True)


def inspect_photo(path: Path, apply: bool, repair: bool) -> tuple[int, int, int]:
    before = path.lstat()
    content = read_photo(path, before)
    changes: dict[int, os.stat_result | None] = {}
    written = 0
    with Image.open(BytesIO(content), formats=("WEBP",)) as image:
        validate(image)
        for size in SIZES:
            target = variant(path, size)
            try:
                info = target.lstat()
            except FileNotFoundError:
                changes[size] = None
                continue
            if not valid(read_photo(target, info), content, size):
                print("invalid", target.relative_to(path.parents[2]))
                changes[size] = info
        if apply:
            sizes = tuple(s for s, old in changes.items() if old is None or repair)
            for size, data in previews(image, content, sizes).items():
                if not valid(data, content, size):
                    raise ValueError("Invalid generated preview")
                publish(path, before, variant(path, size), changes[size], data)
                written += len(data)
    invalid = sum(old is not None for old in changes.values())
    return len(changes) - invalid, invalid, written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media-root", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--repair", action="store_true", help="Also replace corrupt previews")
    args = parser.parse_args()
    if args.repair and not args.apply:
        parser.error("--repair requires --apply")
    products = args.media_root / "products"
    if not products.is_absolute() or products.resolve() != products or not products.is_dir():
        parser.error("Expected an absolute media root with a real products directory")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit must be positive")
    candidates = errors = total = written = missing = invalid = 0
    for path in originals(products):
        try:
            absent, damaged, count = inspect_photo(path, args.apply, args.repair)
            if not absent and not damaged:
                continue
            if absent or args.repair or not args.apply:
                candidates += 1
            missing += absent
            invalid += damaged
            written += count
            total += path.stat().st_size
        except DECODE_ERRORS as exc:
            errors += 1
            print(path.relative_to(products), type(exc).__name__)
        if candidates == args.limit:
            break
    print(f"apply={args.apply} repair={args.repair} candidates={candidates} errors={errors} "
          f"missing={missing} invalid={invalid} original_bytes={total} written_bytes={written}")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
