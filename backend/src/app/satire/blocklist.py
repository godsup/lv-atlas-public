"""Animals the satire section never uses (SPEC §7), checked in code.

Rats, pigs, apes and monkeys, vermin, insects and cockroaches, and other animals with a history
in dehumanising propaganda (lice, parasites, snakes, hyenas and the like). The check runs on a
cast member's animal and on every scene description, in English, Latvian and Russian.

A term ending in "*" matches any word that starts with it (Latvian and Russian endings vary:
žurka, žurkas, žurkām). Other terms match the whole word, or with an English plural "s"/"es".

When in doubt, an animal belongs here: leaving out a harmless animal costs little; echoing
propaganda imagery doesn't.
"""

import re
import unicodedata

BLOCKED: dict[str, tuple[str, ...]] = {
    "rats and mice": (
        "rat", "rodent", "mouse", "mice", "žurk*", "pele", "peles", "pelei", "peli", "pelē",
        "peļu", "pelēm", "grauzēj*", "крыс*", "мыш*", "грызун*",
    ),
    "pigs": (
        "pig", "piglet", "swine", "hog", "boar", "warthog", "sow", "cūk*", "mežacūk*",
        "sivēn*", "kuil*", "kārpcūk*",
        "свин*", "кабан*", "хряк*", "поросён*", "поросен*",
    ),
    "apes and monkeys": (
        "ape", "monkey", "gorilla", "chimp", "chimpanzee", "orangutan", "baboon", "primate",
        "pērtiķ*", "mērkaķ*", "gorill*", "šimpanz*", "orangutān*", "paviān*",
        "обезьян*", "горилл*", "шимпанз*", "орангутан*", "павиан*", "мартышк*",
    ),
    "vermin and parasites": (
        "vermin", "parasite", "parasitic", "leech", "tick", "louse", "lice", "flea", "bedbug",
        "maggot", "worm", "kaitēk*", "parazīt*", "dēle", "dēles", "dēlēm", "ērce", "ērces",
        "ērču", "uts", "utis", "utu", "blusa", "blusas", "blusu", "blakts", "blaktis", "blakšu",
        "kāpur*", "tārp*", "паразит*", "клещ*", "вошь", "вши", "вшей", "блох*", "клоп*",
        "пиявк*", "червь", "черви", "червей", "личинк*",
    ),
    "insects": (
        "insect", "cockroach", "roach", "bug", "locust", "termite", "kukai*", "prusak*",
        "tarakān*", "siseņ*", "sisen*", "termīt*", "насеком*", "таракан*", "саранч*", "термит*",
    ),
    "snakes, hyenas and jackals": (
        "snake", "viper", "serpent", "hyena", "jackal", "čūsk*", "odze", "odzes", "odžu",
        "hiēn*", "šakāl*", "змея", "змеи", "змей", "змеё*", "гадюк*", "гиен*", "шакал*",
    ),
    "spiders": ("spider", "zirnek*", "паук*"),
}  # fmt: skip

_WORD = re.compile(r"[^\W_]+", re.UNICODE)


def _matches(word: str, term: str) -> bool:
    if term.endswith("*"):
        return word.startswith(term[:-1])
    return word in (term, term + "s", term + "es")


def blocked_animals(text: str) -> list[str]:
    """Which blocked groups the text mentions, e.g. ["pigs"]. Empty means it's allowed."""
    words = _WORD.findall(unicodedata.normalize("NFC", text).casefold())
    return [
        group
        for group, terms in BLOCKED.items()
        if any(_matches(word, term) for word in words for term in terms)
    ]
