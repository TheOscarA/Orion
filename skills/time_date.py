"""Time and date."""
from datetime import datetime

from orion import skill, say, play_sound, remember_exchange
from helpers.weather_control import find_place


@skill(group="time", description="""
    Tell the current time — here, or in another city/country if one is named.
    e.g. "what time is it" -> {}, "what time is it in Tokyo" -> {"city": "Tokyo"}
    """, fast=[r"what(?:'s| is) the time(?: now| right now)?|what time is it(?: now| right now)?|time"])
def cmd_time(city: str = ""):
    if city and city.strip().lower() not in ("here", "uk", "birmingham", "local"):
        try:
            from zoneinfo import ZoneInfo
            place = find_place(city)
            now   = datetime.now(ZoneInfo(place["timezone"]))
            msg   = f"It's {now.strftime('%I:%M %p').lstrip('0')} in {place['display']}, sir."
        except Exception as e:
            print(f"[Time] {city!r}: {e}")
            play_sound("error")
            msg = f"I couldn't work out the time in {city}, sir."
    else:
        msg = f"The time is {datetime.now().strftime('%I:%M %p').lstrip('0')}."
    say(msg)
    remember_exchange(f"What time is it{' in ' + city if city else ''}?", msg)


@skill(group="time", description="Tell the user today's date.",
       fast=[r"what(?:'s| is) (?:the date|today's date)(?: today)?|what day is it(?: today)?|what(?:'s| is) today"])
def cmd_date():
    msg = f"Today is {datetime.now().strftime('%A, %B %d, %Y')}."
    say(msg)
    remember_exchange("What is today's date?", msg)
