"""A Brazilian sentence as sounds: little words lean on the next ones, and the end of a word meets what follows."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise
from typing import Final

from app.light.speaking.portuguese.figures import in_words
from app.light.speaking.portuguese.foreign import NAMES, SAID
from app.light.speaking.portuguese.words import read
from app.light.speaking.pronounce import names_said, one_of
from app.protocol.live import SpokenName

_LIGHT: Final[dict[str, str]] = {  # words that are said in passing
    "o": "ʊ", "a": "a", "os": "ʊs", "as": "as", "e": "i", "ou": "ow", "é": "ɛ",
    "de": "ʤy", "do": "dʊ", "da": "da", "dos": "dʊs", "das": "das", "em": "ˈAŋ",
    "no": "nʊ", "na": "na", "nos": "nʊs", "nas": "nas", "num": "nũŋ", "numa": "nˌumæ",
    "ao": "W", "aos": "Ws", "à": "ˌaː", "às": "aːs", "um": "ũŋ", "uma": "ˌumæ",
    "que": "ky", "se": "sy", "me": "my", "te": "ʧy", "lhe": "ljy", "por": "por", "com": "koŋ", "mas": "mas",
    "para": "pˌaɾæ", "pra": "pra", "não": "nˌɐ̃ʊ̃", "como": "kˌomʊ", "até": "atˌɛ",
    "sua": "sˌuæ", "suas": "sˌuæs", "minha": "mˌiɲæ", "minhas": "mˌiɲæs", "seu": "seʊ", "seus": "seʊs",
    "ele": "ˌely", "eles": "ˌelys", "ela": "ˌɛlæ", "elas": "ˌɛlæs", "você": "vosˌe", "vocês": "vosˌes", "eu": "eʊ",
    "este": "ˌesʧy", "esta": "ˌɛstæ", "esse": "ˌesi", "está": "estˌa", "estão": "estˌɐ̃ʊ̃", "são": "sɐ̃ʊ̃", "foi": "foɪ",
    "ser": "ser", "ter": "ter", "tem": "tAŋ", "têm": "tAŋ", "vai": "vI", "faz": "fas", "há": "a", "foram": "fˌoɾɐ̃ʊ̃",
    "pode": "pˌɔʤy", "onde": "ˌoŋʤy", "sempre": "sˌAmpry", "nunca": "nˌũŋkæ", "desde": "dˌezʤy", "qualquer": "kwWkˌɛr",
}  # fmt: skip
_ALONE: Final[dict[str, str]] = {"não": "nˈɐ̃ʊ̃", "sempre": "sˈAmpry", "nunca": "nˈũŋkæ", "você": "vosˈe"}
_ODD: Final[dict[str, str]] = {"muito": "mwˈiŋtʊ", "muita": "mwˈiŋtæ", "muitos": "mwˈiŋtʊs", "muitas": "mwˈiŋtæs"}
_LETTERS: Final[dict[str, str]] = dict(
    zip(
        "abcdefghijklmnopqrstuvwxyz",
        "a be se de e ˈɛfy ʒe aɡˈa i ʒˈɔtæ ka ˈɛly ˈemy ˈeny ɔ pe ke ˈɛxy ˈɛsy te u ve dˈabljʊ ʃis ˈipsiloŋ ze".split(),
        strict=True,
    )
)
_SPELLED: Final = frozenset(  # said letter by letter, even though somebody could read them
    "api ia eua ue cli ide id ip ui ux io ai ti gpu cpu usb aws sql url uti ios ceo iot oab cia apk utc uuid uri iso".split()
)
_WHOLE: Final[dict[str, str]] = {  # what is written short is said whole
    "dr": "doutor", "dra": "doutora", "sr": "senhor", "sra": "senhora", "prof": "professor", "profa": "professora",
    "av": "avenida", "pág": "página", "tel": "telefone", "obs": "observação", "vs": "versus", "p. ex": "por exemplo",
    "vc": "você", "vcs": "vocês", "pq": "porque", "hj": "hoje", "msg": "mensagem", "msgs": "mensagens",
}  # fmt: skip
_SHORT: Final = re.compile(rf"(?<!\w)({one_of(_WHOLE)})(?!\w)\.?", re.I)
_SIGNS: Final = {"&": " e ", "+": " mais ", "=": " igual a ", "@": " arroba ", "~": " cerca de ", "(": ", ", ")": ", "}
_SIGN: Final = re.compile(one_of(_SIGNS))
_WHOLE_TIME: Final = {"h": "hora", "min": "minuto", "s": "segundo", "mes": "mês"}
_EACH: Final = re.compile(  # "80 km/h", "100 MB/s", "R$ 20/mês", "3 vezes/semana"
    r"(?<=\d)(\s?(?:[^\W\d_]+|%))?/(h|s|min|hora|dia|semana|m[eê]s|ano|pessoa|unidade)(?!\w)", re.I
)
_MARKS: Final = {mark: strength for strength, mark in enumerate(",;:.!?", 1)}
_LETTER: Final = r"[^\W\d_]"
_TOKEN: Final = re.compile(rf"(?P<word>{_LETTER}+(?:['’]{_LETTER}+)?)|(?P<space>\s+)|(?P<other>.)", re.S)
_VOWELS: Final = frozenset("aeiouæɐɛɔʊAIWYyũõ")
_RINGING: Final = frozenset("bdɡvzʒʤmnlɲɾrxwj")
_BETWEEN: Final = frozenset("eu não me já só também sempre nunca te lhe se".split())  # "eu já não gosto"


def sounds(text: str, names: tuple[SpokenName, ...] = ()) -> str:
    """What the voice says, in the symbols it learned with."""
    text = in_words(_cleaned(_with_names(text, names)))
    words: list[str] = []
    marks: list[str] = []  # after each word
    first_person = False
    tokens = [found for found in _TOKEN.finditer(text) if found.lastgroup != "space"]
    for index, this in enumerate(tokens, 1):
        if this.lastgroup == "other":
            if marks:
                marks[-1] = _mark(marks[-1], this[0])
            first_person = False
            continue
        last = index == len(tokens) or tokens[index].lastgroup != "word"
        inside = bool(words) and not marks[-1]
        words.append(_word(this[0], first_person=first_person, last=last, inside=inside))
        marks.append("")
        small = this[0].lower()
        first_person = small == "eu" or (first_person and small in _BETWEEN)
    pairs = zip(pairwise([*words, ""]), marks, strict=True)
    said = [_met(word, "" if mark else after) + mark for (word, after), mark in pairs]
    return unicodedata.normalize("NFD", " ".join(said))


def _mark(before: str, sign: str) -> str:
    """Of several together, the one that says most: the period of ")." and the question of "?!"."""
    if sign == "." and before in (".", ".."):
        return before + sign
    return sign if _MARKS.get(sign, 0) > _MARKS.get(before[-1:], 0) else before


def _with_names(text: str, names: tuple[SpokenName, ...]) -> str:
    said = names_said(names, NAMES)
    if not said:
        return text
    return re.sub(rf"(?<!\w)(?:{one_of(said)})(?!\w)", lambda found: said[found[0]], text)


def _cleaned(text: str) -> str:
    """Without what is only seen: addresses, dashes, the bars and lines of a path."""
    text = unicodedata.normalize("NFC", text).replace("…", "...")
    text = _SHORT.sub(lambda found: found[0] if found[1].isupper() else _WHOLE[found[1].lower()], text)
    text = re.sub(r"\be-(?=mails?\b)", "e", text, flags=re.I)
    text = re.sub(r"https?://(?:www\.)?([\w.-]+)\S*?(?=[.,!?;:)]*(?:\s|$))", r"\1", text)
    text = re.sub(rf"(?<=\w)\.(?={_LETTER})", " ponto ", text)  # "github.com", "main.py"
    text = _EACH.sub(lambda found: f"{found[1] or ''} por {_WHOLE_TIME.get(found[2].lower(), found[2])}", text)
    text = re.sub(r"(?<=[^\W\d])[-_/\\](?=\w)|(?<=\d)[_\\](?=\w)", " ", text)
    text = re.sub(r"\s[-\u2013\u2014]\s|[\u2013\u2014]", ", ", text)
    text = _SIGN.sub(lambda found: _SIGNS[found[0]], text)
    return re.sub(rf"{_LETTER}+", _apart, text)


def _apart(found: re.Match[str]) -> str:
    """ "LiveService" is two words, but "GitHub" is known as it is."""
    word = found[0]
    return word if word.lower() in SAID else re.sub(r"(?<=[a-zà-ú])(?=[A-ZÀ-Ú])", " ", word)


def _word(word: str, *, first_person: bool, last: bool, inside: bool) -> str:
    small = re.sub("['’]", "", word.lower())
    if _is_spelled(word, small) or (inside and word in ("A", "E", "O")):  # "o plano E"
        return _letters(small)
    if len(word) > 2 and word[-1] == "s" and word[:-1].isupper() and _is_spelled(word[:-1], small[:-1]):
        return _letters(small[:-1]) + "s"  # "PRs"
    if last and small in _ALONE:
        return _ALONE[small]
    if small in _LIGHT:
        return _LIGHT[small]
    if small in _ODD:
        return _ODD[small]
    if small in SAID:
        return " ".join(part[1:] if part[0] == "/" else read(part).spoken() for part in SAID[small].split())
    return read(small, first_person=first_person).spoken()


def _is_spelled(word: str, small: str) -> bool:
    if small in SAID or small in _LIGHT:
        return word.isupper() and small in _SPELLED
    nobody_can_read_it = len(small) == 1 or not re.search(r"[aeiouyáéíóúâêôãõà]", small)
    return nobody_can_read_it or (word.isupper() and small in _SPELLED)


def _letters(word: str) -> str:
    """ "GPU": the last letter is the strong one."""
    said = [_LETTERS[letter] for letter in unicodedata.normalize("NFD", word) if letter in _LETTERS]
    out = []
    for index, letter in enumerate(said, 1):
        mark = "ˈ" if index == len(said) else "ˌ"
        if "ˈ" not in letter:
            heart = next(at for at, sound in enumerate(letter) if sound in _VOWELS)
            letter = f"{letter[:heart]}ˈ{letter[heart:]}"
        out.append(letter.replace("ˈ", mark))
    return "".join(out)


def _met(word: str, after: str) -> str:
    """The end of a word, as the beginning of the next one leaves it."""
    first = after.lstrip("ˈˌ")[:1]
    if not first:
        return word
    vowel = first in _VOWELS
    if word == "ʊ" and vowel and first != "ʊ":
        return "u"
    if vowel and len(word) > 1 and word != "ky":
        if word.endswith("ʊ") and word[-2] not in _VOWELS and word[-2] != "\u0303" and word not in ("dʊ", "nʊ"):
            return word[:-1] + "w"
        if word.endswith("y"):
            return word[:-1] + ("i" if word[-2] == "r" else "j")
        if word.endswith("r"):
            return word[:-1] + "ɾ"
    if word.endswith("s") and (vowel or first in _RINGING):
        return word[:-1] + "z"
    return word
