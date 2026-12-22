"""Stream administrator uploads, publish sanitized WebP files and retire replaced images."""

import asyncio
import logging
import re
import struct
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile, SpooledTemporaryFile
from typing import BinaryIO, Literal
from uuid import UUID, uuid4

from anyio import to_thread
from fastapi import Request
from PIL import Image, ImageCms, ImageOps
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.modules.admin.thumbnails import (
    SIZES,
    install,
    make_public,
    previews,
    remove_family,
    variant,
)
from app.modules.catalog.models import Product

logger = logging.getLogger(__name__)
MAX_BYTES = 20 * 1024**2


def optimize(source: BinaryIO, versions: dict[int, bytes] | None = None) -> bytes:
    source.seek(0)
    try:
        with Image.open(source, formats=("JPEG", "PNG", "WEBP")) as image:
            if image.width * image.height > 50_000_000:
                raise ValueError("Разрешение фотографии превышает допустимый предел.")
            if getattr(image, "is_animated", False):
                raise ValueError("Загрузите статичную фотографию.")
            image.load()
            profile = image.info.get("icc_profile")
            ImageOps.exif_transpose(image, in_place=True)
            image.thumbnail((1920, 1920), Image.Resampling.LANCZOS)
            alpha = (
                image.convert("RGBA").getchannel("A")
                if "A" in image.getbands() or "transparency" in image.info
                else None
            )
            result = image.convert("RGB")
            if profile:
                try:
                    color_source = image if image.mode in {"RGB", "CMYK", "L"} else result
                    result = ImageCms.profileToProfile(
                        color_source,
                        BytesIO(profile),
                        ImageCms.createProfile("sRGB"),
                        outputMode="RGB",
                    )
                except (ImageCms.PyCMSError, OSError, ValueError):
                    pass
            if alpha is not None:
                result.putalpha(alpha)
            result.info.clear()
            output = BytesIO()
            result.save(output, "WEBP", quality=82, method=6)
            content = output.getvalue()
            if versions is not None:
                versions.update(previews(result, content, SIZES))
            return content
    except (
        Image.DecompressionBombError,
        OSError,
        SyntaxError,
        EOFError,
        ValueError,
        RuntimeError,
        TypeError,
        OverflowError,
        struct.error,
    ) as exc:
        raise AppError(422, "PHOTO_INVALID", "Некорректная фотография") from exc


def checked(root: Path, relative: str) -> Path:
    path = root / relative
    if path.resolve() != path:
        raise ValueError("Invalid media path")
    return path


def pending(root: Path, rid: UUID, actor: UUID, token: UUID) -> Path:
    return checked(root, f".pending/{rid}/{actor}/{token.hex}.webp")


def stage(root: Path, rid: UUID, actor: UUID, source: BinaryIO) -> UUID:
    versions: dict[int, bytes] = {}
    content = optimize(source, versions)
    token = uuid4()
    target = pending(root, rid, actor, token)
    private = root / ".pending"
    private.mkdir(mode=0o700, parents=True, exist_ok=True)
    private.chmod(0o700)
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, prefix=".upload-", delete=False) as file:
        temporary = Path(file.name)
        try:
            file.write(content)
            file.close()
            for size, data in versions.items():
                install(variant(target, size), data, private=True)
            temporary.replace(target)
        except OSError:
            for size in versions:
                variant(target, size).unlink(missing_ok=True)
            raise
        finally:
            temporary.unlink(missing_ok=True)
    return token


async def upload(request: Request, rid: UUID, actor: UUID) -> UUID:
    slots = request.app.state.photo_slots
    if slots.locked():
        raise AppError(429, "PHOTO_BUSY", "Идёт обработка фотографии")
    length = request.headers.get("content-length", "0").lstrip("0") or "0"
    if not length.isdecimal() or len(length) > 10 or int(length) > MAX_BYTES:
        raise AppError(413, "PHOTO_SIZE", "Слишком большой файл")
    async with slots:
        try:
            with SpooledTemporaryFile(max_size=1024**2) as source:
                size = 0
                async with asyncio.timeout(90):
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise AppError(413, "PHOTO_SIZE", "Слишком большой файл")
                        await to_thread.run_sync(source.write, chunk)
                return await to_thread.run_sync(
                    stage, request.app.state.settings.media_root, rid, actor, source
                )
        except TimeoutError as exc:
            raise AppError(408, "PHOTO_TIMEOUT", "Истекло время загрузки") from exc
        except (ValueError, OSError) as exc:
            raise AppError(503, "PHOTO_STORAGE", "Ошибка хранилища фотографий") from exc


def publish(
    root: Path,
    rid: UUID,
    actor: UUID,
    product: UUID,
    token: UUID,
    folder: Literal["products", "broadcasts"] = "products",
) -> str:
    source = pending(root, rid, actor, token)
    relative = f"{folder}/{rid}/{product}/{uuid4().hex}.webp"
    target = checked(root, relative)
    # Set setgid before creating each child, even with a restrictive service umask.
    directory = root
    for part in target.parent.relative_to(root).parts:
        directory /= part
        directory.mkdir(mode=0o750, exist_ok=True)
        directory.chmod(0o2750)

    # Claim the single-use token before moving its optional siblings.
    make_public(source, target.parent)
    source.replace(target)
    try:
        for size in SIZES:
            staged = variant(source, size)
            if not staged.exists():  # Token issued before the upgrade.
                continue
            if folder != "products":
                staged.unlink()
                continue
            make_public(staged, target.parent)
            staged.replace(variant(target, size))
    except OSError:
        remove_family(target)
        raise
    # The old image remains live until the SQL commit succeeds.
    return "/media/" + relative


async def remove_unused(
    session: AsyncSession, root: Path, rid: UUID, product: UUID, url: str | None
) -> None:
    prefix = f"/media/products/{rid}/{product}/"
    if (
        not url
        or not url.startswith(prefix)
        or not re.fullmatch(r"[a-f0-9]{32}\.webp", url[len(prefix) :])
    ):
        return
    try:
        if (
            await session.scalar(select(Product.id).where(Product.image_url == url).limit(1))
            is None
        ):
            path = checked(root, url.removeprefix("/media/"))
            await to_thread.run_sync(remove_family, path)
    except Exception:
        logger.warning("Could not clean up a photo for product %s", product)


async def commit_product(
    session: AsyncSession,
    root: Path,
    actor: UUID,
    row: Product,
    previous: str | None,
    token: UUID | None,
) -> None:
    rid, product = row.restaurant_id, row.id
    if token is not None:
        try:
            row.image_url = await to_thread.run_sync(publish, root, rid, actor, product, token)
        except FileNotFoundError as exc:
            raise AppError(409, "PHOTO_EXPIRED", "Загрузите файл повторно") from exc
        except (OSError, ValueError) as exc:
            raise AppError(503, "PHOTO_STORAGE", "Ошибка хранилища фотографий") from exc
    current = row.image_url
    try:
        await session.commit()
    except Exception:
        await session.rollback()
        if token is not None:
            await remove_unused(session, root, rid, product, current)
        raise
    if previous != current:
        await remove_unused(session, root, rid, product, previous)
