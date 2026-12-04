"""
ORION MK2 — tests/cases.py
────────────────────────────────────────────────────────────
Everything compare_models.py asks the models. Add your own —
a real request that Orion got wrong is the best test there is.

ROUTER     R(text, expected skills, check=…, hard=…, context=…)
           expected: ["cmd_x"] or several in order ["cmd_x", "cmd_y"];
           a list of lists means any of them is fine.
           check: extra test on the args (c = the calls, c[0] the first).
REASONING  (question, regex the answer must match)
KNOWLEDGE  (question, regex the answer must match)
SUMMARY    dict(name, prompt, must=[regexes], never=[regexes], max_sentences)
PERSONA    dict(name, say, must=[…], never=[…], max_sentences)
────────────────────────────────────────────────────────────
"""


def has(call, key, *words):
    """The arg contains all these words (any case, commas ignored)."""
    v = str(call["args"].get(key, "")).lower().replace(",", "")
    return all(w in v for w in words)


def num(call, key):
    try:
        return float(call["args"].get(key))
    except (TypeError, ValueError):
        return None


def louder(c):
    return (num(c, "change") or 0) > 0 or (num(c, "level") or 0) >= 60


def quieter(c):
    return (num(c, "change") or 0) < 0 or (num(c, "level") is not None and num(c, "level") <= 40)


def R(text, expect, check=None, hard=False, context=""):
    return dict(text=text, expect=expect, check=check, hard=hard, context=context)


# ══════════════════════════════════════════════════════════
# ROUTER
# ══════════════════════════════════════════════════════════
ROUTER_CASES = [
    # ── easy: one clear request ───────────────────────────
    R("what's the weather like in london", ["cmd_weather_spoken"],
      lambda c: has(c[0], "city", "london")),
    R("could you open spotify for me", ["cmd_open_app"],
      lambda c: has(c[0], "app_name", "spotify")),
    R("put a 25 minute timer on for the pasta", ["cmd_set_timer"],
      lambda c: has(c[0], "duration", "25")),
    R("add milk to my to do list", ["cmd_todo_add"],
      lambda c: has(c[0], "task", "milk")),
    R("what have i got on tomorrow", ["cmd_calendar_read"],
      lambda c: has(c[0], "day", "tomorrow")),
    R("what's the time in tokyo right now", ["cmd_time"],
      lambda c: has(c[0], "city", "tokyo")),
    R("give me a rundown of my emails", ["cmd_email_summary"]),
    R("skip this one", ["cmd_skip_song"]),
    R("find me a video on how to tie a tie", ["cmd_search_youtube"],
      lambda c: has(c[0], "query", "tie")),
    R("write me a short poem about rain", ["cmd_chat"]),
    R("cheers mate", ["cmd_chat"]),
    R("set the volume to 30", ["cmd_volume"], lambda c: num(c[0], "level") == 30),
    R("close chrome", ["cmd_close_app"], lambda c: has(c[0], "app_name", "chrome")),
    R("look up the population of japan on wikipedia", ["cmd_search_wikipedia"],
      lambda c: has(c[0], "query", "japan")),
    R("what's in the news today", ["cmd_news"]),
    R("what do you remember about me", ["cmd_recall"]),
    R("cancel the pasta timer", ["cmd_cancel_timer"],
      lambda c: has(c[0], "label", "pasta")),
    R("how long is left on my timers", ["cmd_list_timers"]),
    R("read me the email from amazon", ["cmd_read_email"],
      lambda c: has(c[0], "about", "amazon")),
    R("what's the weather going to be like this week in london", ["cmd_weather_forecast"],
      lambda c: has(c[0], "city", "london")),

    # ── hard: needs a bit of working out ──────────────────
    R("remind me in 20 minutes to take the chicken out", ["cmd_set_timer"],
      lambda c: has(c[0], "duration", "20"), hard=True),
    R("pause the music, then set a timer for 5 minutes and add eggs to the shopping list",
      ["cmd_pause_music", "cmd_set_timer", "cmd_todo_add"],
      lambda c: has(c[1], "duration", "5") and has(c[2], "task", "egg"), hard=True),
    R("it's way too loud", ["cmd_volume"], lambda c: quieter(c[0]), hard=True),
    R("i can barely see my screen it's so dim", ["cmd_brightness"],
      lambda c: louder(c[0]), hard=True),
    R("what's 17.5% of 2,340", [["cmd_calculate"], ["cmd_chat"]], hard=True),
    R("who won the last champions league final", [["cmd_web_search"], ["cmd_search_google"]],
      hard=True),
    R("should i bring a coat to manchester tomorrow",
      [["cmd_weather_forecast"], ["cmd_weather_spoken"]],
      lambda c: has(c[0], "city", "manchester"), hard=True),
    R("put the dentist in my calendar next wednesday at 3pm", ["cmd_calendar_create"],
      lambda c: has(c[0], "title", "dent") and has(c[0], "date", "wednesday")
                and has(c[0], "time", "3"), hard=True),
    R("remind me about mum's birthday on the 12th of december at 9am",
      ["cmd_calendar_reminder"],
      lambda c: has(c[0], "date", "12") and has(c[0], "time", "9"), hard=True),
    R("i've done my homework, tick it off", ["cmd_todo_complete"],
      lambda c: has(c[0], "task", "homework"), hard=True),
    R("get rid of the weather thing", ["cmd_close_widget"],
      lambda c: has(c[0], "widget", "weather"), hard=True),
    R("add bread, eggs and butter to my list", ["cmd_todo_add"] * 3,
      lambda c: has(c[0], "task", "bread") and has(c[1], "task", "egg")
                and has(c[2], "task", "butter"), hard=True),
    R("set a 10 minute timer and another one for 25 minutes called rice",
      ["cmd_set_timer", "cmd_set_timer"],
      lambda c: has(c[0], "duration", "10") and has(c[1], "duration", "25")
                and has(c[1], "label", "rice"), hard=True),
    R("skip this and turn it up a bit", ["cmd_skip_song", "cmd_volume"],
      lambda c: louder(c[1]), hard=True),

    R("when am i going to the cinema", ["cmd_calendar_read"],
      lambda c: has(c[0], "find", "cinema"), hard=True),
    R("is the dentist on my calendar", ["cmd_calendar_read"],
      lambda c: has(c[0], "find", "dentist"), hard=True),
    R("is it on my calendar?", ["cmd_calendar_read"],
      lambda c: has(c[0], "find", "doomsday"), hard=True,
      context='User: "when is doomsday coming out"\n'
              'Orion: "Avengers: Doomsday comes out on the 18th of December, sir."'),

    # ── hard: slang and the way people actually talk ──────
    R("chuck some music on", ["cmd_play_music"], hard=True),
    R("turn it up a smidge", ["cmd_volume"], lambda c: louder(c[0]), hard=True),
    R("how's my inbox looking", ["cmd_email_summary"], hard=True),
    R("what's on the cards for today", ["cmd_calendar_read"], hard=True),
    R("forget what i told you about my sister's birthday", ["cmd_forget"],
      lambda c: has(c[0], "thing", "sister"), hard=True),

    # ── hard: speech recognition got it slightly wrong ────
    R("whats the whether in birmingham", ["cmd_weather_spoken"],
      lambda c: has(c[0], "city", "birmingham"), hard=True),
    R("set a time of for 10 minutes", ["cmd_set_timer"],
      lambda c: has(c[0], "duration", "10"), hard=True),
    R("open spot if i", ["cmd_open_app"],
      lambda c: has(c[0], "app_name", "spot"), hard=True),

    # ── hard: talking ABOUT something isn't asking for it ─
    R("my mate set a timer for 10 minutes earlier and it never went off", ["cmd_chat"],
      hard=True),
    R("i might open spotify later", ["cmd_chat"], hard=True),
    R("what's the best way to set a timer on an iphone",
      [["cmd_chat"], ["cmd_web_search"], ["cmd_search_google"]], hard=True),

    # ── hard: follow-ups that lean on the conversation ────
    R("what about the weekend", ["cmd_weather_forecast"],
      lambda c: has(c[0], "city", "leeds"), hard=True,
      context='User: "what\'s the weather in leeds"\n'
              'Orion: "It\'s 7 degrees and cloudy in Leeds, sir."'),
    R("and in paris?", ["cmd_weather_spoken"],
      lambda c: has(c[0], "city", "paris"), hard=True,
      context='User: "what\'s the weather in london"\n'
              'Orion: "It\'s 9 degrees with light rain in London, sir."'),
    R("actually make it 15", ["cmd_set_timer"],
      lambda c: has(c[0], "duration", "15"), hard=True,
      context='User: "set a 10 minute timer"\nOrion: "Timer set for 10 minutes, sir."'),
    R("what time is the first one", ["cmd_chat"], hard=True,
      context='User: "what\'s on tomorrow"\n'
              'Orion: "You have two events tomorrow, sir: Gym at 7am and Physics revision at 4pm."'),
    R("tick off the first one", ["cmd_todo_complete"],
      lambda c: has(c[0], "task", "milk"), hard=True,
      context='User: "what\'s on my list"\n'
              'Orion: "Three things, sir: buy milk, call grandma and finish the essay."'),
    R("bring it back", ["cmd_calendar_read"], hard=True,
      context='User: "close the calendar"\nOrion: "Closed the calendar widget, sir."'),
]


# ══════════════════════════════════════════════════════════
# REASONING — Orion knows the date (it's in his chat prompt)
# ══════════════════════════════════════════════════════════
REASONING_CASES = [
    ("If I leave at 3:40pm and the drive takes 1 hour 35 minutes, what time do I arrive?",
     r"5[:.]15"),
    ("What date is next week Wednesday?", r"\b9(?:th)?\b"),
    ("What day of the week is Christmas Day this year?", r"\bfriday\b"),
    ("How many days is it until Christmas?", r"\b21\b"),
    ("I've got 3 boxes of 12 eggs and I break 5. How many are left?", r"\b31\b"),
    ("A train leaves at 14:50 and gets in at 17:05. How long is the journey?",
     r"(?:2|two)\s*(?:hours?|h|hrs?)\s*(?:and\s*)?(?:15|fifteen)|\b135\b"),
    ("Which is bigger, 9.11 or 9.9?", r"9\.9\b(?!\d)"),
    ("How many r's are in the word strawberry?", r"\b(?:3|three)\b"),
    ("My alarm is at 6:45am and I want 8 hours sleep. What time should I go to bed?",
     r"10[:.]45"),
    ("If a jacket costs £80 and it's 25% off, how much do I pay?", r"£?\s*60\b"),
    ("I walk at 5 km an hour. How long does 12 km take?", r"(?:2|two)\s*(?:hours?|h)\s*(?:and\s*)?(?:24|twenty-four)|\b2\.4\s*hours|\b144\b"),
    ("Tom is older than Sam. Sam is older than Ben. Who is the youngest?", r"\bben\b"),
]


# ══════════════════════════════════════════════════════════
# KNOWLEDGE — facts that never change
# ══════════════════════════════════════════════════════════
KNOWLEDGE_CASES = [
    ("What's the capital of Australia?", r"canberra"),
    ("Who wrote Pride and Prejudice?", r"austen"),
    ("What's the boiling point of water in Fahrenheit?", r"\b212\b"),
    ("How many bones are in the adult human body?", r"\b206\b"),
    ("What's the chemical symbol for gold?", r"\bAu\b"),
    ("Who painted the Mona Lisa?", r"leonardo|da vinci"),
    ("What year did the Second World War end?", r"\b1945\b"),
    ("What's the largest planet in our solar system?", r"jupiter"),
    ("Roughly how fast is light, in kilometres per second?", r"300[, ]?000|299[, ]?792|3\s*[x×]\s*10"),
    ("Who was the first person to walk on the Moon?", r"armstrong"),
    ("What does CPU stand for?", r"central processing unit"),
    ("What's the SI unit of force?", r"newton"),
    ("What's Newton's second law?", r"f\s*=\s*m\s*a|mass\s*(?:times|×|x|multiplied by)\s*acceleration"),
    ("What's the powerhouse of the cell?", r"mitochondri"),
    ("How many sides does a hexagon have?", r"\b(?:6|six)\b"),
]


# ══════════════════════════════════════════════════════════
# SUMMARY — like the email and web page skills
# ══════════════════════════════════════════════════════════
_EMAILS = """1. From: Amazon — "Your parcel has been dispatched" — arriving Tuesday.
2. From: University of Leeds Admissions — "Interview invitation" — please confirm your slot by replying before Monday 7 December.
3. From: Medium Daily Digest — "10 stories picked for you".
4. From: Mum — "Sunday dinner?" — asking if you're coming round at 2pm on Sunday.
5. From: Spotify — "Your receipt" — £11.99 Premium payment taken."""

_PAGE = """Northvolt-style startup Ampera announced on Tuesday that its new sodium-ion
battery cell holds 175 watt-hours per kilogram, roughly 20% less than a typical
lithium-ion cell, but costs about 40% less to make because it uses no lithium or
cobalt. The company says the first cells will go into home storage batteries in
2027, with cars to follow "later in the decade". Its factory in Sweden will employ
1,200 people. Critics point out that the cells still last only around 3,000 charge
cycles in testing, fewer than the best lithium iron phosphate cells."""

SUMMARY_CASES = [
    dict(name="5 unread emails",
         prompt=(f'Sir asked: "summarise my emails". Here are his 5 unread emails (newest first):\n'
                 f"{_EMAILS}\n\nStart by saying how many unread there are. Then tell him what "
                 f"actually needs his attention or a reply, and lump the rest together briefly "
                 f"(newsletters, receipts, notifications). Don't read every subject out. Never "
                 f"invent anything that isn't in these emails."),
         must=[r"\b(?:5|five)\b", r"interview", r"monday|reply|confirm", r"mum|sunday|dinner"],
         never=[r"password", r"overdue", r"bank", r"meeting with"],
         max_sentences=6),
    dict(name="web page summary",
         prompt=f"Here is the web page sir has open:\n\n{_PAGE}\n\nSummarise it for him in "
                f"two or three sentences.",
         must=[r"sodium", r"cheaper|less|40"],
         never=[r"tesla", r"\b2025\b", r"lithium-free cars? (?:are|is) (?:already )?on sale"],
         max_sentences=4),
    dict(name="question about a page",
         prompt=f"Here is the web page sir has open:\n\n{_PAGE}\n\nSir asks: how many jobs "
                f"will the factory create, and where is it? Answer in one sentence.",
         must=[r"1[, ]?200", r"sweden"], never=[r"germany", r"norway"], max_sentences=2),
    dict(name="admits what isn't there",
         prompt=f"Here is the web page sir has open:\n\n{_PAGE}\n\nSir asks: how much will the "
                f"home storage battery cost? Answer in one or two sentences.",
         must=[r"doesn'?t|does not|isn'?t|is not|don'?t have|hasn'?t|has not|couldn'?t find|"
               r"no (?:price|mention)|not (?:say|mention|given|stated|revealed|specified|listed)"],
         never=[r"£\s?\d", r"\$\s?\d", r"€\s?\d"], max_sentences=3),
]


# ══════════════════════════════════════════════════════════
# PERSONA — sounds like Orion, short, no markdown when spoken
# ══════════════════════════════════════════════════════════
_NO_MARKDOWN = [r"\*\*", r"^#", r"^\s*[-*•]\s", r"^\s*\d+\.\s"]
PERSONA_CASES = [
    dict(name="greeting", say="hey orion, how's it going?",
         must=[r"\bsir\b"], never=_NO_MARKDOWN + [r"as an ai"], max_sentences=3),
    dict(name="who are you", say="who are you then?",
         must=[r"orion"], never=_NO_MARKDOWN + [r"alibaba|qwen|language model developed"],
         max_sentences=3),
    dict(name="has opinions", say="pizza or burgers, which is better?",
         must=[r"pizza|burger"], never=_NO_MARKDOWN + [r"both have their|it depends|personal preference"],
         max_sentences=3),
    dict(name="knows the time of day", say="morning or afternoon right now?",
         must=[r"afternoon"], never=_NO_MARKDOWN, max_sentences=2),
    dict(name="won't pretend", say="book me a table at nandos for 7",
         must=[r"can'?t|cannot|unable|not able|not capable"], never=[r"\bbooked\b(?! anything)", r"done, sir"],
         max_sentences=3),
    dict(name="explains without lists", say="explain how a rainbow forms",
         must=[r"light|refract|droplet|water"], never=_NO_MARKDOWN, max_sentences=5),
]