# tools/weather/main.py
"""
FastAPI router for weather forecasts.
"""

from fastapi import APIRouter, HTTPException, Body
from pydantic import BaseModel, Field
import urllib.parse
import requests
import datetime

router = APIRouter()

class WeatherCityInput(BaseModel):
    city: str = Field(..., description="Name of the city")

def get_city_info(city: str):
    url = f"https://geocoding-api.open-meteo.com/v1/search?name={urllib.parse.quote(city)}&count=1&language=en&format=json"
    response = requests.get(url)
    if response.status_code == 200:
        try:
            data = response.json()["results"][0]
            return data["latitude"], data["longitude"], data["timezone"]
        except (KeyError, IndexError):
            print(f"City '{city}' not found")
            return None
    else:
        print(f"Failed to retrieve data for city '{city}': {response.status_code}")
        return None

wmo_weather_codes = {
    "0": "Clear sky",
    "1": "Mainly clear, partly cloudy, and overcast",
    "2": "Mainly clear, partly cloudy, and overcast",
    "3": "Mainly clear, partly cloudy, and overcast",
    "45": "Fog and depositing rime fog",
    "48": "Fog and depositing rime fog",
    "51": "Drizzle: Light, moderate, and dense intensity",
    "53": "Drizzle: Light, moderate, and dense intensity",
    "55": "Drizzle: Light, moderate, and dense intensity",
    "56": "Freezing Drizzle: Light and dense intensity",
    "57": "Freezing Drizzle: Light and dense intensity",
    "61": "Rain: Slight, moderate and heavy intensity",
    "63": "Rain: Slight, moderate, and heavy intensity",
    "65": "Rain: Slight, moderate, and heavy intensity",
    "66": "Freezing Rain: Light and heavy intensity",
    "67": "Freezing Rain: Light and heavy intensity",
    "71": "Snow fall: Slight, moderate, and heavy intensity",
    "73": "Snow fall: Slight, moderate, and heavy intensity",
    "75": "Snow fall: Slight, moderate, and heavy intensity",
    "77": "Snow grains",
    "80": "Rain showers: Slight, moderate, and violent",
    "81": "Rain showers: Slight, moderate, and violent",
    "82": "Rain showers: Slight, moderate, and violent",
    "85": "Snow showers slight and heavy",
    "86": "Snow showers slight and heavy",
    "95": "Thunderstorm: Slight or moderate",
    "96": "Thunderstorm with slight and heavy hail",
    "99": "Thunderstorm with slight and heavy hail",
}

def fetch_weather_data(base_url, params):
    try:
        response = requests.get(base_url, params=params)
        response.raise_for_status()
        data = response.json()
        if "error" in data:
            return f"Error fetching weather data: {data['message']}"
        return data
    except requests.RequestException as e:
        return f"Error fetching weather data: {str(e)}"

def format_date(date_str, date_format="%Y-%m-%dT%H:%M", output_format="%I:%M %p"):
    dt = datetime.datetime.strptime(date_str, date_format)
    return dt.strftime(output_format)

class Tools:
    def __init__(self):
        self.citation = True

    def get_future_weather_week(self, city: str) -> str:
        """
        Get the weather for the next week for a given city.
        """
        if not city:
            return """The location has not been defined by the user, so weather cannot be determined."""
        city_info = get_city_info(city)
        if not city_info:
            return """Error fetching weather data"""
        lat, lng, tmzone = city_info
        base_url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lng,
            "daily": [
                "weather_code",
                "temperature_2m_max",
                "temperature_2m_min",
                "uv_index_max",
                "precipitation_probability_max",
                "wind_speed_10m_max",
            ],
            "current": "temperature_2m",
            "timezone": tmzone,
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
            "precipitation_unit": "mm",
        }
        data = fetch_weather_data(base_url, params)
        if isinstance(data, str):  # error message
            return data
        formatted = []
        for i in range(len(data["daily"]["weather_code"])):
            code = str(data["daily"]["weather_code"][i])
            description = wmo_weather_codes.get(code, "Unknown")
            max_temp = data["daily"]["temperature_2m_max"][i]
            min_temp = data["daily"]["temperature_2m_min"][i]
            uv = data["daily"]["uv_index_max"][i]
            precip = data["daily"]["precipitation_probability_max"][i]
            wind = data["daily"]["wind_speed_10m_max"][i]
            formatted.append(
                f"Day {i+1}: {description}, {max_temp}/{min_temp}°F, "
                f"UV {uv}, {precip}% precip, {wind} mph wind."
            )
        return "\n".join(formatted)

    def get_current_weather(self, city: str) -> str:
        """
        Get the current weather for a given city.
        """
        if not city:
            return """The location has not been defined by the user, so weather cannot be determined."""
        city_info = get_city_info(city)
        if not city_info:
            return """Error fetching weather data"""
        lat, lng, tmzone = city_info
        base_url = "https://api.open-meteo.com/v1/forecast"
        params = {
            "latitude": lat,
            "longitude": lng,
            "current_weather": True,
            "timezone": tmzone,
            "temperature_unit": "fahrenheit",
            "wind_speed_unit": "mph",
        }
        data = fetch_weather_data(base_url, params)
        if isinstance(data, str):  # error message
            return data
        weather_code = str(data["current_weather"]["weather_code"])
        description = wmo_weather_codes.get(weather_code, "Unknown")
        temp = data["current_weather"]["temperature"]
        wind = data["current_weather"]["windspeed"]
        return f"{description}, {temp}°F, {wind} mph wind."

# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------
@router.post("/get_future_weather_week", summary="Weekly weather")
async def future_weather(data: WeatherCityInput):
    tools = Tools()
    try:
        forecast = tools.get_future_weather_week(data.city)
        return {"forecast": forecast}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))

@router.post("/get_current_weather", summary="Current weather")
async def current_weather(data: WeatherCityInput):
    tools = Tools()
    try:
        weather = tools.get_current_weather(data.city)
        return {"weather": weather}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))