from io import BytesIO

from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 8 * 1024 * 1024
MAX_PIXELS = 20_000_000
MAX_SIDE = 8192
IMAGE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG"}


class InvalidPhoto(ValueError):
    """The upload cannot be safely normalized."""


def _validate(image: Image.Image, expected_format: str) -> None:
    width, height = image.size
    if image.format != expected_format or getattr(image, "n_frames", 1) != 1:
        raise InvalidPhoto("사진 형식과 내용을 확인하세요.")
    if max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
        raise InvalidPhoto("사진 해상도가 허용 범위를 벗어났습니다.")


def sanitize_photo(raw: bytes | bytearray, media_type: str) -> bytes:
    expected_format = IMAGE_FORMATS[media_type]
    try:
        with Image.open(BytesIO(raw), formats=[expected_format]) as image:
            _validate(image, expected_format)
            image.verify()
        with Image.open(BytesIO(raw), formats=[expected_format]) as image:
            image.load()
            # A fresh RGB image copies only oriented pixels and carries no source metadata.
            with ImageOps.exif_transpose(image) as oriented, oriented.convert("RGBA") as pixels:
                with Image.new("RGB", pixels.size, "white") as clean, BytesIO() as output:
                    clean.paste(pixels, mask=pixels.getchannel("A"))
                    clean.save(output, format="JPEG", quality=90)
                    if output.tell() > MAX_UPLOAD_BYTES:
                        raise InvalidPhoto("저장할 사진의 크기가 허용 범위를 벗어났습니다.")
                    return output.getvalue()
    except (Image.DecompressionBombError, OSError, SyntaxError, OverflowError, ValueError) as error:
        if isinstance(error, InvalidPhoto):
            raise
        raise InvalidPhoto("사진을 읽을 수 없습니다.") from None
