"""
Mock image provider — generates placeholder SVG images for development.
No API key needed. Returns a base64-encoded SVG for any prompt.
"""

import base64


async def generate_image(
    prompt: str,
    width: int = 512,
    height: int = 512,
    seed: int | None = None,
    negative_prompt: str | None = None,
    steps: int | None = None,
    cfg_scale: float | None = None,
    sampler_name: str | None = None,
    model_checkpoint: str | None = None,
):

    svg = f"""
    <svg width="{width}" height="{height}" xmlns="http://www.w3.org/2000/svg">
        <rect width="100%" height="100%" fill="black"/>
        <text x="20" y="40" fill="white" font-size="16">
            MOCK IMAGE
        </text>
        <text x="20" y="70" fill="white" font-size="14">
            Prompt: {prompt}
        </text>
    </svg>
    """

    encoded = base64.b64encode(svg.encode()).decode()

    return {
        "image_data": f"data:image/svg+xml;base64,{encoded}",
        "format": "svg",
        "provider": "mock",
        "prompt_used": prompt,
        "seed": seed,
        "generation_time_sec": 0.01,
        "dimensions": f"{width}x{height}",
    }
