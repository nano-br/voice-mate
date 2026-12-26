"""Brazilian Portuguese from letters to sounds, for a voice that reads sounds and not letters.

Portuguese is written almost as it is said: the rules here give the sounds of most of the words. Whether a strong
"e" or "o" is open is a matter of its ending (`openness`), and which of its sounds an "x" has, of the word. The
symbols, and habits such as the short vowel after an "r" that closes a syllable, are the ones the voice learned with.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from app.light.speaking.portuguese.openness import is_open

_VOWELS: Final = frozenset("aeiouáéíóúâêôãõàüy")
_MARKED: Final = frozenset("áéíóúâêô")  # the syllable with one of these is the strong one
_PLAIN: Final = str.maketrans("áâãàéêíóôõúü", "aaaaeeiooouu")
_FRONT: Final = frozenset("eiéêíy")
_VOICED: Final = frozenset("bdgjlmnrvz")
_CLUSTER: Final = frozenset("bcdfgkptv")  # an "r" after one of these is in the same syllable

_NASAL: Final = {"a": "ɐ̃", "e": "A", "i": "i", "o": "o", "u": "ũ"}
_FALLING: Final = {  # a vowel and the "i" or "u" (or a closing "l") that slides after it
    "ai": "I", "ei": "A", "oi": "oɪ", "ui": "uɪ", "au": "W", "eu": "eʊ", "iu": "iʊ", "ou": "ow",
    "uu": "uw", "ɛi": "ɛɪ", "ɔi": "Y", "ɛu": "ɛʊ", "ɔu": "ɔl",
}  # fmt: skip
_LIGHT_ENDINGS: Final = re.compile(r"(?:[aeo]s?|[ae]m|ens)$")
_ENDS_IN_TWO: Final = re.compile(r"(?<!qu)(?<![lmnrs][bcdfgpt]r)i[aeo]s?$")
_LONG: Final = re.compile(r"(?<=.{3})(?:z(?:inh|it)[ao]s?|mente)$")  # they take the stress of the word away
_SAID_U: Final = re.compile(  # the "u" of "qu" and "gu" that is heard before an "e" or an "i"
    r"l[ií]quid|liquef|tranquil|frequ[eê]n|cinqu|sequ[eê]n|delinqu|eloqu|equestr|sequestr|in[ií]qu|equino|equid[iâa]|equil[áa]t"
    r"|quinqu|aqu[ií]f|ub[ií]qu|obl[ií]qu|prop[ií]nqu|exequ|pingu|l[ií]ngu[eií]|amb[ií]gu|cont[ií]gu|ex[ií]gu|sangu[ií]"
    r"|aguent|unguent|argui|lingueta|enxagu|enxágu|desagu|deságu|averigu|apazigu|^águe|sagui|antigui"
)
_X_KS: Final = re.compile(  # "táxi", "fixo"
    r"fix|flex|flux|plex|sex|hex|tex|(?<!^i)nex|lex(?!an)|rexi|convex|^max|táxi|taxi|taxím|taxon|ataxi|sax|^fax(?:es)?$|wax|(?<!c)axi[aloó]"
    r"|galáx|galax|práxi|[tm][oó]xi|(?<![rc])[oó]xi|doxo|doxa|dóxi|boxe|mix|pixel|prolix|texa|lexus|duplex"
)
_X_S: Final = re.compile(r"m[áa]xim|pr[óo]xim|aux[ií]li|troux|sintax|f[êe]nix|c[áa]lix|f[ée]lix")
_X_Z: Final = re.compile(r"^(?:in|co|pre|re)?[eêé]x(?=[aeiouáéíóúâêôãõh])|hexág")


@dataclass
class _Vowel:
    """The heart of a syllable: letters [start, end) of the word."""

    start: int
    end: int
    glide: bool = False  # "ia" after the strong syllable is a single one: "família"


def vowels(word: str) -> list[_Vowel]:
    found: list[_Vowel] = []
    at, size = 0, len(word)
    while at < size:
        letter = word[at]
        following = word[at + 1 : at + 2]
        if letter in "qg" and following == "u" and word[at + 2 : at + 3] and word[at + 2] in _VOWELS:
            at += 2  # "que", "gui": silent; "qua", "guo": slides into the next one
            continue
        if letter not in _VOWELS or (letter == "y" and following and following in _VOWELS):
            at += 1
            continue
        end = at + 1
        if _slides(word, at):
            end += 1
        elif letter in "ãõ" and following and following in "eoi":
            end += 1
        found.append(_Vowel(at, end))
        at = end
    return found


def _slides(word: str, at: int) -> bool:
    """Whether the letter after the vowel at `at` is an "i" or "u" of the same syllable."""
    if at + 1 >= len(word) or word[at + 1] not in "iu" or word[at] in "ãõy" or word[at] == word[at + 1]:
        return False
    rest = word[at + 2 :]
    if word[at] in "íú":
        return False
    alone = r"[lmnrz](?![aeiouáéíóúâêôãõh])" if word[at + 1] == "i" else r"l(?![aeiouáéíóúâêôãõh])"
    if rest.startswith("nh") or re.match(alone, rest):
        return False  # "rainha", "ainda", "cair", "juiz", "Raul"
    if (at == 1 and word.startswith("reu")) or re.match(r"iu[rnm](?![aeiouáéíóúâêôãõ])", word[at:]):
        return False  # "reunião", "reutilizar", "diurno"
    return not (word[at + 1 :] == "iu" or (word[at + 1] == "i" and rest[:1] and rest[0] == "u"))  # "saiu"


def strong(word: str, hearts: list[_Vowel]) -> int:
    """Which of the vowels is said louder."""
    last = len(hearts) - 1
    if last <= 0:
        return 0
    if _LONG.search(word):
        return last - 1
    for index in range(last, -1, -1):  # from the end: a word from abroad may be written with two marks
        if any(letter in _MARKED for letter in word[hearts[index].start : hearts[index].end]):
            return index
    for index in range(last, -1, -1):
        if word[hearts[index].start] in "ãõ":
            return index
    if _LIGHT_ENDINGS.search(word) and hearts[last].end - hearts[last].start == 1:
        return last - 1
    return last


@dataclass(frozen=True)
class Sound:
    text: str
    heart: bool = False


@dataclass(frozen=True)
class Reading:
    sounds: tuple[Sound, ...]
    strong: int  # index of the strong one among the hearts

    @property
    def hearts(self) -> int:
        return sum(sound.heart for sound in self.sounds)

    def spoken(self) -> str:
        """With the marks: "ˈ" where it is strong, and "ˌ" on every other syllable before it."""
        out, heart = [], 0
        for sound in self.sounds:
            if sound.heart:
                if heart == self.strong:
                    out.append("ˈ")
                elif self.hearts > 2 and heart % 2 == 0 and (heart == 0 or heart < self.strong - 1):
                    out.append("ˌ")
                heart += 1
            out.append(sound.text)
        return "".join(out)


def read(word: str, *, first_person: bool = False) -> Reading:
    """`first_person`: "eu" came before it, which opens the vowel of "gosto" and "jogo"."""
    word = unicodedata.normalize("NFC", word.lower())
    hearts = vowels(word)
    if not hearts:
        return Reading((Sound(word),), -1)
    top = strong(word, hearts)
    if top < len(hearts) - 1 and any(letter in _MARKED for letter in word) and _ENDS_IN_TWO.search(word):
        last, before = hearts[-1], hearts[-2]
        if before.end == last.start and before.end - before.start == 1 and top < len(hearts) - 2:
            hearts[-2].glide = True  # "história", "série"; but "indústria"
    for this, following in pairwise(hearts):
        if this.end == following.start and word[this.start : following.end] in ("iê", "uá"):
            this.glide = True  # "ciência", "usuário"
    starts = {heart.start: index for index, heart in enumerate(hearts)}
    out: list[Sound] = []
    at, size = 0, len(word)
    while at < size:
        if at in starts:
            index = starts[at]
            heart = hearts[index]
            if heart.glide:
                out.append(Sound("j" if word[at] in "ie" else "w"))
                at = heart.end
                continue
            opened = index == top and word[at] in "eo" and is_open(word, first_person=first_person)
            text, at = _vowel(word, heart, index == top, index > top, opened)
            out.append(Sound(text, heart=True))
            continue
        text, at = _consonant(word, at)
        if text:
            out.append(Sound(text))
    return Reading(tuple(out), top - sum(heart.glide for heart in hearts[:top]))


def _vowel(word: str, heart: _Vowel, strong_one: bool, after: bool, opened: bool) -> tuple[str, int]:
    letters, end = word[heart.start : heart.end], heart.end
    letter, plain = letters[0], letters[0].translate(_PLAIN).replace("y", "i")
    rest = word[end:]
    if letters[:1] in "ãõ" and len(letters) == 2:
        return {"ãe": "ɐ̃y", "ãi": "ɐ̃ɪ", "õe": "õj"}.get(letters, "ɐ̃ʊ̃"), end
    if letter == "ã":
        return "ɐ̃", end + (1 if rest[:1] in ("m", "n") and not rest[1:2] else 0)
    if letter == "õ":
        return "õ", end
    wide = {"e": "ɛ", "o": "ɔ"}[plain] if letter in "éó" or opened else plain
    if len(letters) == 2:
        return _FALLING.get(wide + letters[1], wide + letters[1]), end
    closes = rest[:1] in ("m", "n") and (len(rest) == 1 or (rest[1] not in _VOWELS and rest[1] != "h"))
    if closes and not (rest[0] == "m" and rest[1:2] == "n"):
        if rest == "m" and plain == "a":
            return "ɐ̃ʊ̃", end + 1
        lips = rest[1:2] and rest[1] in "pbm"
        return _NASAL[plain] + ("m" if lips else "ŋ"), end + 1
    if rest[:1] == "l" and (len(rest) == 1 or (rest[1] not in _VOWELS and rest[1] not in "hl")):
        if letter == "e" and (rest[1:] or strong_one):
            wide = "ɛ"  # "papel", "selva"; but "possível"
        return _FALLING.get(wide + "u", wide + "ʊ"), end + 1
    if plain == "u" and (rest.startswith("nh") or (letter == "ú" and rest[:1] == "m")):
        return "ũ", end
    if plain == "a":
        return _a(word, end, strong_one, after), end
    if rest[:1] in ("m", "n"):
        wide = plain  # "nome", "senha": closed before them, whatever the ending says
    final = after and rest in ("", "s")
    if final and plain == "e":
        return "y", end
    if final and plain == "o":
        return "ʊ", end
    return wide, end


def _a(word: str, end: int, strong_one: bool, after: bool) -> str:
    rest = word[end:]
    if after and rest in ("", "s"):
        return "æ"
    if rest.startswith("nh"):
        return "ɐ̃"
    if rest[:1] in ("m", "n") and rest[1:2] and rest[1] in _VOWELS:
        return "ɐ̃" if strong_one or rest[1] == "ã" else "æ"
    return "æ" if after else "a"


def _consonant(word: str, at: int) -> tuple[str, int]:
    letter, before, rest = word[at], word[at - 1 : at], word[at + 1 :]
    then = rest[:1]
    two = letter + then
    vowel_then = bool(then) and then in _VOWELS
    if word.startswith("tch", at):
        return "ʧ", at + 3
    if two == "dj":
        return "ʤ", at + 2
    if two in ("ch", "sh"):
        return ("k" if rest[1:2] in ("r", "l") else "ʃ"), at + 2
    if two == "lh":
        return "lj", at + 2
    if two == "nh":
        return "ɲ", at + 2
    if two == "ph":
        return "f", at + 2
    if two == "rr":
        return "x", at + 2
    if two in ("ss", "sç"):
        return "s", at + 2
    if letter in "sx" and then == "c" and rest[1:2] and rest[1] in _FRONT:
        return "s", at + 2  # "nascer", "exceto"
    if letter == then and letter in "bcdfgklmnptvz" and not (letter == "c" and rest[1:2] and rest[1] in _FRONT):
        return "", at + 1
    match letter:
        case "h":
            return "", at + 1
        case "ç":
            return "s", at + 1
        case "c":
            return ("s" if vowel_then and then in _FRONT else "k"), at + (2 if two == "ck" else 1)
        case "q" | "g" if then == "u" and rest[1:2] and rest[1] in _VOWELS:
            hard = "k" if letter == "q" else "ɡ"
            said = rest[1] not in _FRONT or any(at in range(*m.span()) for m in _SAID_U.finditer(word))
            return (hard + "w" if said else hard), at + 2
        case "q":
            return "k", at + 1
        case "g":
            return ("ʒ" if vowel_then and then in _FRONT else "ɡ"), at + 1
        case "j":
            return "ʒ", at + 1
        case "t" | "d":
            soft = bool(re.match(r"[iíy]|es?$", rest)) and not re.match(r"y[aeiou]", rest)
            soft = soft or (letter == "t" and not rest)
            return ({"t": "ʧ", "d": "ʤ"}[letter] if soft else letter), at + 1
        case "r":
            return _r(before, then), at + 1
        case "s":
            return _s(word, at, before, then), at + 1
        case "z":
            return ("s" if not then else "z"), at + 1
        case "x":
            return _x(word, at, before, then), at + 1
        case "m" | "n":
            return ("ŋ" if letter == "n" and not then else letter), at + 1
        case "y":
            return "j", at + 1
    return letter, at + 1


def _r(before: str, then: str) -> str:
    if not before or before in "nls":
        return "x"
    if not then:
        return "r"
    if then in _VOWELS:
        return "r" if before in _CLUSTER else "ɾ"
    return "ɾə"


def _s(word: str, at: int, before: str, then: str) -> str:
    if not then or not before:
        return "s"
    if then in _VOWELS:
        between = before in _VOWELS or word[:at] == "tran"
        return "z" if between else "s"
    return "z" if then in _VOICED else "s"


def _x(word: str, at: int, before: str, then: str) -> str:
    def of(kind: re.Pattern[str]) -> bool:
        return any(at in range(*found.span()) for found in kind.finditer(word))

    if not before:
        return "ʃ"
    if of(_X_S) or (then and then not in _VOWELS and then != "h"):
        return "s"
    if of(_X_Z):
        return "z"
    return "ks" if not then or of(_X_KS) else "ʃ"
