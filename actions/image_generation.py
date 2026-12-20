"""Generate images with Pollinations or Gemini and save them under Pictures."""
from __future__ import annotations

import datetime
import re
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


def _pictures_dir() -> Path:
    base = Path.home() / "Pictures"
    target = base / "JARVIS_Generated"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _slug(text: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", text.strip().lower()).strip("-")
    return (slug[:48] or "image")


def _open_saved_image(path: Path) -> str:
    """Open a saved image with the OS default viewer when supported."""
    import os
    import webbrowser

    try:
        if os.name == "nt":
            os.startfile(str(path))  # type: ignore[attr-defined]
        else:
            if not webbrowser.open(path.resolve().as_uri()):
                return " The image was saved, but no image viewer opened."
        return ""
    except OSError as exc:
        return f" The image was saved, but I could not open it: {str(exc)[:120]}"


def _pollinations_image(prompt: str, aspect: str) -> tuple[bytes, str] | str:
    """Fetch one image from Pollinations' no-key Classic endpoint.

    Keep this deliberately small: the endpoint is rate-limited, and this action
    must not send user credentials or repeatedly retry a failed cloud request.
    """
    dimensions = {
        "1:1": (768, 768),
        "3:4": (576, 768),
        "4:3": (768, 576),
        "9:16": (432, 768),
        "16:9": (768, 432),
    }
    width, height = dimensions.get(aspect, dimensions["1:1"])
    url = ("https://image.pollinations.ai/prompt/" + quote(prompt, safe="")
           + f"?width={width}&height={height}")
    request = Request(url, headers={"User-Agent": "RyzenDesktop/1.0"})
    try:
        with urlopen(request, timeout=120) as response:
            mime = str(response.headers.get("Content-Type", "")).lower()
            extension = next((ext for kind, ext in (
                ("image/jpeg", "jpg"), ("image/png", "png"),
                ("image/webp", "webp"), ("image/gif", "gif"),
            ) if mime.startswith(kind)), None)
            if extension is None:
                return "Pollinations returned an unsupported image format. Please try again later."
            data = response.read(25 * 1024 * 1024 + 1)
    except HTTPError as exc:
        if exc.code == 429:
            return ("Pollinations is rate-limiting image requests. Its free endpoint "
                    "allows roughly one image every 45 seconds per IP; wait and try again.")
        return f"Pollinations returned HTTP {exc.code}. Please try again later."
    except (TimeoutError, URLError, OSError) as exc:
        return f"Pollinations could not be reached: {str(exc)[:160]}"
    except Exception as exc:
        return f"Pollinations image request failed: {str(exc)[:160]}"

    if len(data) > 25 * 1024 * 1024:
        return "Pollinations returned an image that is too large to save safely."
    if not data:
        return "Pollinations returned an empty image. Please try again."
    signatures = {
        "jpg": data.startswith(b"\xff\xd8\xff"),
        "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
        "webp": len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP",
        "gif": data.startswith((b"GIF87a", b"GIF89a")),
    }
    if not signatures.get(extension, False):
        return "Pollinations returned data that does not match its image type."
    return data, extension


def generate_image(parameters: dict, **kwargs: Any) -> str:
    prompt = str((parameters or {}).get("prompt") or "").strip()
    if not prompt:
        return "Please describe the image you want me to generate."

    aspect = str((parameters or {}).get("aspect_ratio") or "1:1").strip()
    if aspect not in {"1:1", "3:4", "4:3", "9:16", "16:9"}:
        aspect = "1:1"

    try:
        count = int((parameters or {}).get("count") or 1)
    except Exception:
        count = 1
    count = max(1, min(4, count))
    negative = str((parameters or {}).get("negative_prompt") or "").strip()
    provider = str((parameters or {}).get("provider") or "pollinations").strip().lower()
    if provider not in {"pollinations", "gemini"}:
        provider = "pollinations"

    try:
        target = _pictures_dir()
    except OSError as exc:
        return f"I could not create the image output folder: {str(exc)[:160]}"
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    prefix = _slug(prompt)

    if provider == "pollinations":
        remote_prompt = prompt
        if negative:
            remote_prompt += f". Avoid these details: {negative}"
        result = _pollinations_image(remote_prompt[:2000], aspect)
        if isinstance(result, str):
            return result
        image_bytes, extension = result
        path = target / f"{prefix}-{stamp}-1.{extension}"
        try:
            path.write_bytes(image_bytes)
            if path.stat().st_size != len(image_bytes):
                path.unlink(missing_ok=True)
                return "The generated image could not be saved completely. Please try again."
            opened = (_open_saved_image(path)
                      if bool((parameters or {}).get("open")) else "")
            extra = (" The no-key free endpoint returns one image per call, so "
                     "the requested count was not fully produced." if count > 1 else "")
            return ("Generated one image with Pollinations and saved it to "
                    f"{path}. The free endpoint may limit repeated requests."
                    f"{extra}{opened}")
        except OSError as exc:
            path.unlink(missing_ok=True)
            return f"The image was generated but could not be saved: {str(exc)[:160]}"

    try:
        from core.gemini import api_key, client
        if not api_key():
            return "Image generation needs a Gemini API key. Add it in Settings."

        from google.genai import types

        cl = client(timeout_ms=120_000)
        config = types.GenerateImagesConfig(
            number_of_images=count,
            aspect_ratio=aspect,
            negative_prompt=negative or None,
            enhance_prompt=True,
            output_mime_type="image/png",
            person_generation="ALLOW_ADULT",
        )

        response = None
        error = ""
        for model in (
            "imagen-4.0-fast-generate-001",
            "imagen-4.0-generate-001",
            "imagen-3.0-generate-002",
        ):
            try:
                response = cl.models.generate_images(
                    model=model,
                    prompt=prompt,
                    config=config,
                )
                if response.generated_images:
                    break
            except Exception as exc:
                error = str(exc)

        if response is None or not response.generated_images:
            return f"I could not generate the image. {error[:180]}".strip()

        saved = []

        for index, generated in enumerate(response.generated_images, start=1):
            image = getattr(generated, "image", None)
            data = getattr(image, "image_bytes", None) if image is not None else None
            if not data:
                continue
            path = target / f"{prefix}-{stamp}-{index}.png"
            path.write_bytes(data)
            saved.append(str(path))

        if not saved:
            return "The image service returned no downloadable image."

        open_first = bool((parameters or {}).get("open"))
        open_note = _open_saved_image(Path(saved[0])) if open_first else ""

        label = "\n".join(saved)
        return f"Generated {len(saved)} image(s) and saved them:\n{label}{open_note}"
    except Exception as exc:
        return f"I could not generate the image: {str(exc)[:240]}"


TOOL = {
    "name": "generate_image",
    "description": (
        "Generate an image from a text prompt. Use the free no-key Pollinations "
        "cloud endpoint by default, or choose provider='gemini' for Imagen. "
        "Pollinations receives the prompt over the internet, returns one image "
        "at up to 768x768-area resolution, and may rate-limit repeated requests. "
        "Images are saved in Pictures/JARVIS_Generated. Use for draw, generate, "
        "create, make, or illustrate an image."
    ),
    "brief": "Generate and save an image from a text prompt.",
    "tier": "core",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "prompt": {
                "type": "STRING",
                "description": "Detailed image description, including subject, style, lighting, and composition",
            },
            "provider": {
                "type": "STRING",
                "enum": ["pollinations", "gemini"],
                "description": "Image service; defaults to free no-key Pollinations. Use Gemini only when asked or when its controls are needed.",
            },
            "aspect_ratio": {
                "type": "STRING",
                "enum": ["1:1", "3:4", "4:3", "9:16", "16:9"],
                "description": "Image aspect ratio",
            },
            "negative_prompt": {
                "type": "STRING",
                "description": "Optional things the image should exclude",
            },
            "count": {
                "type": "INTEGER",
                "description": "Number of images to generate, from 1 to 4",
            },
            "open": {
                "type": "BOOLEAN",
                "description": "Open the first generated image immediately",
            },
        },
        "required": ["prompt"],
    },
    "handler": generate_image,
}
