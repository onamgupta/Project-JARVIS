import io
from PIL import Image, ImageGrab


def capture_screen_jpeg(max_width: int = 1280, quality: int = 75) -> bytes:
    """Capture the primary screen and compress it to JPEG bytes for Gemini Live."""
    img = ImageGrab.grab().convert("RGB")
    if img.width > max_width:
        ratio = max_width / float(img.width)
        new_size = (max_width, int(img.height * ratio))
        img = img.resize(new_size, Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue()