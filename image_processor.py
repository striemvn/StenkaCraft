from io import BytesIO
from typing import BinaryIO, Iterator

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

import config


class ImageInputError(Exception):
    """Raised when an uploaded image cannot be safely processed."""


def target_size(rows: int, cols: int) -> tuple[int, int]:
    return (
        cols * config.TILE_W + (cols - 1) * config.GAP,
        rows * config.TILE_H + (rows - 1) * config.GAP,
    )


def aspect_difference(image_size: tuple[int, int], target: tuple[int, int]) -> float:
    return abs((image_size[0] / image_size[1]) / (target[0] / target[1]) - 1)


def open_image(data: bytes | BinaryIO) -> Image.Image:
    """Load an image as RGB while closing Pillow's source image and file handle."""
    owns_stream = isinstance(data, (bytes, bytearray))
    stream = BytesIO(data) if owns_stream else data

    try:
        with Image.open(stream) as opened:
            if opened.width * opened.height > config.MAX_IMAGE_PIXELS:
                raise ImageInputError("Изображение превышает лимит по количеству пикселей.")

            oriented = ImageOps.exif_transpose(opened)
            try:
                oriented.load()
                has_alpha = oriented.mode in ("RGBA", "LA") or "transparency" in oriented.info
                if has_alpha:
                    rgba = oriented.convert("RGBA")
                    alpha = None
                    try:
                        result = Image.new("RGB", rgba.size, "white")
                        alpha = rgba.getchannel("A")
                        result.paste(rgba, mask=alpha)
                        return result
                    finally:
                        if alpha is not None:
                            alpha.close()
                        rgba.close()
                return oriented.convert("RGB")
            finally:
                if oriented is not opened:
                    oriented.close()
    except ImageInputError:
        raise
    except Exception as exc:
        raise ImageInputError("Не удалось прочитать изображение. Проверь файл и формат.") from exc
    finally:
        if owns_stream:
            stream.close()


def prepare_canvas(source: Image.Image, rows: int, mode: str, cols: int) -> Image.Image:
    size = target_size(rows, cols)
    if mode == "cover":
        return ImageOps.fit(source, size, method=Image.Resampling.LANCZOS)
    if mode == "contain":
        background = ImageOps.fit(source, size, method=Image.Resampling.LANCZOS)
        foreground = None
        try:
            blurred = background.filter(ImageFilter.GaussianBlur(config.BLUR_RADIUS))
            background.close()
            background = blurred
            foreground = ImageOps.contain(source, size, method=Image.Resampling.LANCZOS)
            background.paste(
                foreground,
                ((size[0] - foreground.width) // 2, (size[1] - foreground.height) // 2),
            )
            return background
        except Exception:
            background.close()
            raise
        finally:
            if foreground is not None:
                foreground.close()
    raise ValueError("Unknown fitting mode")


def iter_story_documents(
    source: Image.Image, rows: int, mode: str, cols: int
) -> Iterator[tuple[str, bytes]]:
    canvas = prepare_canvas(source, rows, mode, cols)
    try:
        total = rows * cols
        index = 0
        for row in range(rows - 1, -1, -1):
            for col in range(cols - 1, -1, -1):
                index += 1
                x = col * (config.TILE_W + config.GAP)
                y = row * (config.TILE_H + config.GAP)
                tile = None
                story = None
                output = None
                try:
                    tile = canvas.crop((x, y, x + config.TILE_W, y + config.TILE_H))
                    story = ImageOps.fit(
                        tile,
                        (config.STORY_W, config.STORY_H),
                        method=Image.Resampling.LANCZOS,
                    )
                    blurred = story.filter(ImageFilter.GaussianBlur(config.BLUR_RADIUS))
                    story.close()
                    story = blurred
                    story.paste(
                        tile,
                        ((config.STORY_W - config.TILE_W) // 2, config.TOP_OFFSET),
                    )

                    output = BytesIO()
                    story.save(
                        output,
                        "JPEG",
                        quality=config.JPEG_QUALITY,
                        optimize=True,
                    )
                    payload = output.getvalue()
                    output.close()
                    output = None
                finally:
                    if output is not None:
                        output.close()
                    if story is not None:
                        story.close()
                    if tile is not None:
                        tile.close()

                # Yield only after Pillow objects are closed; only the JPEG bytes remain alive.
                yield f"{index}/{total}", payload
    finally:
        canvas.close()


def make_test_image(rows: int, cols: int) -> Image.Image:
    width, height = target_size(rows, cols)
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", 80)
    except OSError:
        font = ImageFont.load_default()

    for row in range(rows):
        for col in range(cols):
            x = col * (config.TILE_W + config.GAP)
            y = row * (config.TILE_H + config.GAP)
            draw.rectangle(
                (x, y, x + config.TILE_W - 1, y + config.TILE_H - 1),
                outline="black",
                width=8,
            )
            draw.text((x + 30, y + 30), f"ROW {row + 1} COL {col + 1}", fill="black", font=font)
            draw.line((x, y, x + config.TILE_W, y + config.TILE_H), fill="red", width=5)
            draw.line((x + config.TILE_W, y, x, y + config.TILE_H), fill="blue", width=5)
    return image
