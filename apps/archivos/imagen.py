"""Validate and re-encode an uploaded photo. Everything that is not a plain photo is refused."""
import io

from PIL import Image, ImageOps, UnidentifiedImageError

FORMATOS = {"JPEG", "PNG", "WEBP"}
MAX_PIXELES = 60_000_000  # refuse decompression bombs before decoding


class ImagenInvalida(Exception):
    def __init__(self, codigo):
        super().__init__(codigo)
        self.codigo = codigo


def procesar(datos: bytes, lado_max: int, calidad: int):
    """Return (jpeg_bytes, ancho, alto). Strips metadata (GPS, device), fixes rotation, caps the longest side."""
    try:
        img = Image.open(io.BytesIO(datos))
        if img.format not in FORMATOS:
            raise ImagenInvalida("formato_no_permitido")
        if img.width * img.height > MAX_PIXELES:
            raise ImagenInvalida("imagen_demasiado_grande")
        img = ImageOps.exif_transpose(img)
        img.load()
    except ImagenInvalida:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise ImagenInvalida("imagen_invalida")
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fondo = Image.new("RGB", img.size, (255, 255, 255))
        fondo.paste(img, mask=img.getchannel("A"))
        img = fondo
    else:
        img = img.convert("RGB")
    img.thumbnail((lado_max, lado_max))
    salida = io.BytesIO()
    img.save(salida, "JPEG", quality=calidad, optimize=True)  # no exif argument: metadata is dropped
    return salida.getvalue(), img.width, img.height
