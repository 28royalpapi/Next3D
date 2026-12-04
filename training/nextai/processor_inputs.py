"""Safe keyword-based input helper for Qwen3.5 multimodal processors."""
from __future__ import annotations

from typing import Any, Sequence


def encode_processor_prompt(
    processor: Any,
    text: str,
    *,
    images: Sequence[Any] | None = None,
    device: str = "cuda",
) -> Any:
    """Encode a rendered chat prompt without confusing text with an image.

    Transformers v5 multimodal processors expose separate images and text
    parameters. A positional string can bind to images and be sent to the
    image loader, which then reports a misleading invalid-base64 error.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("The rendered chat prompt must be a non-empty string.")

    kwargs: dict[str, Any] = {
        "text": text,
        "add_special_tokens": False,
        "return_tensors": "pt",
    }
    if images:
        kwargs["images"] = list(images)

    encoded = processor(**kwargs)
    if not hasattr(encoded, "to"):
        raise TypeError("The multimodal processor result must support .to(device).")
    return encoded.to(device)
