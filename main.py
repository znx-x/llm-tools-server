# main.py
"""
Root FastAPI application that mounts all of the individual tool routers.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Import routers from the tool sub‑packages
from tools.web_search.main import router as web_search_router
from tools.filesystem.main import router as filesystem_router
from tools.image_generation.main import router as image_generation_router
from tools.weather.main import router as weather_router
from tools.time.main import router as time_router

app = FastAPI(
    title="Unified Tools Server",
    version="1.0.0",
    description="Aggregated web‑search, file‑system, image‑generation, weather, and time utilities."
)

# Allow all origins (adjust for production)
origins = ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount each tool under its own prefix
app.include_router(web_search_router, prefix="/web_search", tags=["Web Search"])
app.include_router(filesystem_router, prefix="/filesystem", tags=["Filesystem"])
app.include_router(image_generation_router, prefix="/image_generation", tags=["Image Generation"])
app.include_router(weather_router, prefix="/weather", tags=["Weather"])
app.include_router(time_router, prefix="/time", tags=["Time"])

# Optional root endpoint
@app.get("/", tags=["Root"])
async def root():
    return {"message": "Welcome to the Unified Tools Server"}