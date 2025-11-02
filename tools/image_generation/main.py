# tools/image_generation/main.py
"""
FastAPI router for image generation.
"""

from fastapi import APIRouter, HTTPException, Body
from pydantic import BaseModel, Field
from typing import Callable, Any
import os
import requests
from datetime import datetime

# Safe fallback / check for Open WebUI internals
try:
    from open_webui.routers.images import image_generations, GenerateImageForm
    from open_webui.models.users import Users
    OPEN_WEBUI_AVAILABLE = True
except ImportError:
    OPEN_WEBUI_AVAILABLE = False

router = APIRouter()

class GenerateImageInput(BaseModel):
    prompt: str = Field(..., description="Prompt for image generation")

class Tools:
    def __init__(self):
        pass

    async def generate_image(
        self,
        prompt: str,
        __request__: Any = None,
        __user__: dict = None,
        __event_emitter__: Callable[[dict], Any] = None
    ) -> str:
        """
        Generate an image given a prompt.
        Falls back to KoboldCpp A1111-compatible API if Open WebUI internals not present.
        """
        if not OPEN_WEBUI_AVAILABLE:
            api_url = "http://localhost:5001/sdapi/v1/txt2img"
            try:
                payload = {
                    "prompt": prompt,
                    "steps": 20,
                    "width": 512,
                    "height": 512,
                }
                r = requests.post(api_url, json=payload, timeout=120)
                r.raise_for_status()
                data = r.json()
                if "images" in data and len(data["images"]) > 0:
                    img_b64 = data["images"][0]
                    return f"![Generated Image](data:image/png;base64,{img_b64})"
                else:
                    return f"Image generation failed: {data}"
            except Exception as e:
                return f"Error generating image via KoboldCpp API: {e}"

        # Otherwise use original Open WebUI method
        await __event_emitter__(
            {
                "type": "status",
                "data": {"description": "Generating an image", "done": False},
            }
        )
        try:
            images = await image_generations(
                request=__request__,
                form_data=GenerateImageForm(**{"prompt": prompt}),
                user=Users.get_user_by_id(__user__["id"]),
            )
            await __event_emitter__({
                "type": "status",
                "data": {"description": "Generated an image", "done": True},
            })
            for image in images:
                await __event_emitter__({
                    "type": "message",
                    "data": {"content": f"![Generated Image]({image['url']})"},
                })
            return "Notify the user that the image has been successfully generated"
        except Exception as e:
            await __event_emitter__({
                "type": "status",
                "data": {
                    "description": f"An error occurred: {e}",
                    "done": True,
                },
            })
            return f"Tell the user: {e}"

@router.post("/generate_image", summary="Generate an image")
async def generate_image(data: GenerateImageInput):
    """
    Generates an image from the supplied prompt.
    """
    tools = Tools()
    try:
        result = await tools.generate_image(data.prompt)
        return {"image": result}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))