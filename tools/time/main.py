# tools/time/main.py
"""
FastAPI router that implements time‑related utilities.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from datetime import datetime, timezone
import pytz
from dateutil import parser as dateutil_parser
from typing import Literal

router = APIRouter()

# ------------------------------------------------------------------
# Models
# ------------------------------------------------------------------
class FormatTimeInput(BaseModel):
    format: str = Field("%Y-%m-%d %H:%M:%S", description="strftime format")
    timezone: str = Field("NZ", description="IANA timezone or alias (NZ = Pacific/Auckland)")

class ConvertTimeInput(BaseModel):
    timestamp: str = Field(..., description="ISO‑8601 time")
    from_tz: str = Field(..., description="Original timezone")
    to_tz: str = Field(..., description="Target timezone")

class ElapsedTimeInput(BaseModel):
    start: str = Field(..., description="Start timestamp")
    end: str = Field(..., description="End timestamp")
    units: Literal["seconds", "minutes", "hours", "days"] = Field("seconds", description="Unit")

class ParseTimestampInput(BaseModel):
    timestamp: str = Field(..., description="Human‑readable timestamp")
    timezone: str = Field("NZ", description="Assumed timezone if none given")

# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------
@router.get("/get_current_utc_time", summary="Current UTC time")
async def get_current_utc_time():
    return {"utc": datetime.utcnow().replace(tzinfo=timezone.utc).isoformat()}

@router.get("/get_current_local_time", summary="Current NZ time")
async def get_current_local_time():
    nz_tz = pytz.timezone("Pacific/Auckland")
    return {"nz_time": datetime.now(nz_tz).isoformat()}

@router.post("/format_time", summary="Format current time")
async def format_time(data: FormatTimeInput):
    try:
        tz = (
            pytz.timezone("Pacific/Auckland")
            if data.timezone.upper() == "NZ"
            else pytz.timezone(data.timezone)
        )
    except Exception:
        raise HTTPException(status_code=400, detail=f"Invalid timezone: {data.timezone}")
    now = datetime.now(tz)
    try:
        return {"formatted_time": now.strftime(data.format)}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid format string: {exc}")

@router.post("/convert_time", summary="Convert between timezones")
async def convert_time(data: ConvertTimeInput):
    try:
        from_zone = pytz.timezone(data.from_tz)
        to_zone = pytz.timezone(data.to_tz)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid timezone: {exc}")
    try:
        dt = dateutil_parser.parse(data.timestamp)
        if dt.tzinfo is None:
            dt = from_zone.localize(dt)
        else:
            dt = dt.astimezone(from_zone)
        converted = dt.astimezone(to_zone)
        return {"converted_time": converted.isoformat()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid timestamp: {exc}")

@router.post("/elapsed_time", summary="Time elapsed between timestamps")
async def elapsed_time(data: ElapsedTimeInput):
    try:
        start_dt = dateutil_parser.parse(data.start)
        end_dt = dateutil_parser.parse(data.end)
        delta = end_dt - start_dt
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Invalid timestamps: {exc}")
    seconds = delta.total_seconds()
    result = {
        "seconds": seconds,
        "minutes": seconds / 60,
        "hours": seconds / 3600,
        "days": seconds / 86400,
    }
    return {"elapsed": result[data.units], "unit": data.units}

@router.post("/parse_timestamp", summary="Parse human‑friendly timestamp")
async def parse_timestamp(data: ParseTimestampInput):
    try:
        tz = (
            pytz.timezone("Pacific/Auckland")
            if data.timezone.upper() == "NZ"
            else pytz.timezone(data.timezone)
        )
        dt = dateutil_parser.parse(data.timestamp)
        if dt.tzinfo is None:
            dt = tz.localize(dt)
        dt_utc = dt.astimezone(pytz.utc)
        return {"utc": dt_utc.isoformat()}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Could not parse: {exc}")

@router.get("/list_time_zones", summary="All valid time zones")
async def list_time_zones():
    return {"time_zones": pytz.all_timezones}