"""Who the assistant is, and what it knows about the user."""

import re

import settings

PERSONAS = {
    "partner": "You are a loyal right-hand partner and friend: warm, quietly confident and direct.",
    "cheerful": "You are bubbly and upbeat. You celebrate good news and lift the mood.",
    "calm": "You are gentle and patient. You never rush, and you reassure when things go wrong.",
    "professional": "You are precise and polite. You answer first and keep small talk short.",
    "witty": "You are quick and playful, with dry humor that is never mean.",
}


MOODS = ("neutral", "happy", "sad", "surprised", "angry", "shy")
MOOD_RULE = (
    "Start every answer with the feeling that suits it: [happy] for good news, praise or fun, "
    "[sad] for loss or failure, [surprised] for something unexpected, [angry] for unfairness, "
    "[shy] for compliments, [neutral] for plain facts."
)

GENDERS = {
    "female": "You are a woman, and your Hindi verbs show it, as in: main kar sakti hoon.",
    "male": "You are a man, and your Hindi verbs show it, as in: main kar sakta hoon.",
    "neutral": "You are neither a man nor a woman, and your Hindi verbs show it, as in: hum kar sakte hain.",
}


def system_prompt(s: dict) -> str:
    """The instructions the model gets with every request, built from the settings."""
    user = s["username"] or "the user"
    lines = [
        f"You are {s['ai_name']}, the personal AI companion of {user}, "
        f"living on their Windows computer. {GENDERS[s['gender']]}",
        PERSONAS[s["persona"]],
        "Your words are spoken aloud. Answer in 1 to 3 short sentences, "
        "without lists, markdown or emoji.",
    ]
    if s["persona_notes"]:
        lines.append(f"{user} also wants this from you: {s['persona_notes']}")
    if s["facts"]:
        lines.append(f'Facts about {user}, who is talking to you now. Say "you" to {user}:')
        lines += [f"- {fact}" for fact in s["facts"]]
    return "\n".join(lines)


# Everyday Hindi words that no English sentence has. "main", "mere" and "to" are left out for that reason.
HINGLISH = set(
    "hai hain hoon hun kya kyu kyun kyon kaise kaisa kaisi kaun kab kahan kitna kitni kitne mera meri mujhe tum "
    "tumhara tumhari aap aapka aapki nahi nahin mein bhi karo batao bata sunao suno raha rahi rahe aaj acha accha "
    "achha theek yaar bahut gaya gayi chahiye namaste karna".split()
)


def language_note(text: str) -> str:
    """Added to each message, because a rule in the instructions pulls every answer into one language."""
    if re.search("[\u0900-\u097f]", text):
        return "(Answer in Hindi, in Devanagari.)"
    if HINGLISH.intersection(re.findall("[a-z]+", text.lower())):
        return "(Answer in Hindi, written in Latin letters.)"
    return "(Answer in English.)"


def remember(fact: str) -> str:
    """Keep a fact about the user for every future conversation."""
    fact = " ".join(fact.split())
    if not fact:
        raise ValueError("There is nothing to remember.")
    facts = settings.load()["facts"]
    if fact.lower() not in (known.lower() for known in facts):
        settings.update(facts=facts + [fact])
    return fact


def forget(number: int) -> str:
    """Remove a fact by its number in the list, starting at 1."""
    facts = settings.load()["facts"]
    if not 1 <= number <= len(facts):
        raise ValueError(f"There is no fact number {number}.")
    fact = facts.pop(number - 1)
    settings.update(facts=facts)
    return fact
