import io
import warnings
import wave

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_IMAGE_BYTES = 6 * 1024 * 1024
MAX_AUDIO_BYTES = 4 * 1024 * 1024
Image.MAX_IMAGE_PIXELS = 20_000_000


def normalize_image(data: bytes, clockwise: int = 0) -> bytes:
    if not data or len(data) > MAX_IMAGE_BYTES:
        raise ValueError("Image must be between 1 byte and 6 MB.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as original:
                if original.format not in ("JPEG", "PNG", "WEBP"):
                    raise ValueError("Use a JPEG, PNG or WebP image.")
                original.load()
                image = ImageOps.exif_transpose(original).convert("RGB")
                if clockwise:
                    image = image.rotate(-clockwise, expand=True)
                image.thumbnail((1280, 1280))
                output = io.BytesIO()
                image.save(output, format="JPEG", quality=85)
                return output.getvalue()
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:
        raise ValueError("The image is invalid or too large to decode.") from exc


def normalize_audio(data: bytes) -> bytes:
    """Accept Safari MP4/Chrome WebM and WAV, with a hard decoded-duration bound."""
    import av

    if not data or len(data) > MAX_AUDIO_BYTES:
        raise ValueError("Recording must be between 1 byte and 4 MB.")
    try:
        output = io.BytesIO()
        count = 0
        with av.open(io.BytesIO(data)) as container, wave.open(output, "wb") as wav:
            if not container.streams.audio:
                raise ValueError("No audio track")
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
            for original in container.decode(audio=0):
                for frame in resampler.resample(original):
                    count += frame.samples
                    if count > 31 * 16000:
                        raise ValueError("Recording exceeds 30 seconds")
                    wav.writeframes(frame.to_ndarray().tobytes())
            for frame in resampler.resample(None):
                count += frame.samples
                if count > 31 * 16000:
                    raise ValueError("Recording exceeds 30 seconds")
                wav.writeframes(frame.to_ndarray().tobytes())
        if count == 0:
            raise ValueError("Empty recording")
        return output.getvalue()
    except Exception as exc:
        raise ValueError("Use a valid audio recording of up to 30 seconds.") from exc
