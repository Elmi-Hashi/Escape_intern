import os
import time
import json
from typing import Optional

import httpx

A1111_URL = os.environ.get("A1111_URL", "http://127.0.0.1:7860")
A1111_TIMEOUT = float(os.environ.get("A1111_TIMEOUT", "300"))

DEFAULT_STEPS = int(os.environ.get("A1111_STEPS", "24"))
DEFAULT_CFG_SCALE = float(os.environ.get("A1111_CFG_SCALE", "6"))
DEFAULT_SAMPLER = os.environ.get("A1111_SAMPLER", "DPM++ 2M Karras")

DEFAULT_NEGATIVE_PROMPT = os.environ.get(
    "A1111_NEGATIVE_PROMPT",
    "people, character, blurry, low quality, watermark, text"
)


async def generate_image(
    prompt: str,
    width: int = 512,
    height: int = 512,
    seed: Optional[int] = None,
    negative_prompt: Optional[str] = None,
    steps: Optional[int] = None,
    cfg_scale: Optional[float] = None,
    sampler_name: Optional[str] = None,
    model_checkpoint: Optional[str] = None,
):

    payload = {
        "prompt": prompt,
        "negative_prompt": negative_prompt or DEFAULT_NEGATIVE_PROMPT,
        "width": width,
        "height": height,
        "steps": steps if steps is not None else DEFAULT_STEPS,
        "cfg_scale": cfg_scale if cfg_scale is not None else DEFAULT_CFG_SCALE,
        "sampler_name": sampler_name or DEFAULT_SAMPLER,
        "seed": seed if seed is not None else -1,
    }

    if model_checkpoint:
        payload["override_settings"] = {
            "sd_model_checkpoint": model_checkpoint
        }

    start = time.time()

    async with httpx.AsyncClient(timeout=A1111_TIMEOUT) as client:
        response = await client.post(
            f"{A1111_URL}/sdapi/v1/txt2img",
            json=payload
        )
        response.raise_for_status()
        data = response.json()

    elapsed = round(time.time() - start, 2)

    images = data.get("images", [])
    if not images:
        raise RuntimeError("Stable Diffusion returned no images")

    image_b64 = images[0]

    actual_seed = seed
    info_raw = data.get("info")

    try:
        info = json.loads(info_raw) if isinstance(info_raw, str) else info_raw
        if isinstance(info, dict):
            actual_seed = info.get("seed", actual_seed)
    except Exception:
        pass

    return {
        "image_data": f"data:image/png;base64,{image_b64}",
        "format": "png",
        "provider": "a1111",
        "prompt_used": prompt,
        "seed": actual_seed,
        "generation_time_sec": elapsed,
        "dimensions": f"{width}x{height}",
    }