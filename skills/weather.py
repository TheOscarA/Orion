"""Weather and forecasts."""
from orion import (skill, say, speak, speak_while, play_sound, remember_exchange,
                   show_widget, ui_set_status, ui_show_transcript, ui_update_weather)
from helpers.weather_control import (get_weather, get_forecast, format_weather_speech,
                             format_forecast_speech, WeatherError)


@skill(group="weather", description="""
    Speak the current weather and show a weather widget.
    Default city is Birmingham.
    e.g. "what's the weather", "weather in Tokyo", "how cold is it outside"
    """, fast=[r"(?:what(?:'s| is)|how(?:'s| is)) the weather(?: like)?(?: today| outside| now| right now)?|weather"])
def cmd_weather_spoken(city: str = "Birmingham"):
    ui_set_status("understanding")
    try:
        data   = speak_while(f"Checking the weather in {city}, sir.", get_weather, city)
        speech = format_weather_speech(data)
        ui_show_transcript(speech)
        ui_update_weather(data)
        show_widget("weather", data)
        speak(speech)
        remember_exchange(f"What is the weather in {city}?", speech)
    except WeatherError as e:
        play_sound("error")
        say(f"I could not get the weather, sir. {e}")


@skill(group="weather", description="""
    Speak a multi-day weather forecast.
    e.g. "3 day forecast", "will it rain tomorrow in Manchester"
    """)
def cmd_weather_forecast(city: str = "Birmingham", days: int = 3):
    ui_set_status("understanding")
    try:
        forecast = speak_while("Checking the forecast, sir.", get_forecast, city, days)
        speech   = format_forecast_speech(forecast)      # short — details in the widget
        ui_show_transcript(speech)
        show_widget("forecast", forecast)
        speak(speech)
        remember_exchange(f"What's the forecast for {city}?", speech)
    except WeatherError as e:
        play_sound("error")
        say(f"I could not get the forecast, sir. {e}")
