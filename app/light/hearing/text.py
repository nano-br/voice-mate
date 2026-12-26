"""What the words say about the turn: sentences, unfinished endings, backchannels, stop words.

The acoustic end-of-turn model misses most unfinished sentences, and only words tell a "right,
right" from an interruption. Short lists per language, no model: a language without a list just
gets no cue.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

_TERMINAL: Final = ".!?…。！？"
_SENTENCE = re.compile(rf"[^{_TERMINAL}]*(?:[{_TERMINAL}]+[\"'”’»)\]]*|$)")
_WORD = re.compile(r"[\w'’-]+", re.UNICODE)
_HAN = re.compile(r"[\u4e00-\u9fff]")
# "3.5", "Sr. Silva", "9 a.m.": a period that does not end a sentence.
_ABBREVIATIONS: Final = frozenset(
    "sr sra srta dr dra prof profa exmo ex etc av tel nº no vs mr mrs ms st jr ud uds ee eg ie am pm".split()
)


@dataclass(frozen=True)
class Cues:
    """Word lists of one language, already folded (see `fold`)."""

    connectors: frozenset[str]  # nobody ends a turn on these
    fillers: frozenset[str]  # thinking aloud
    backchannels: frozenset[str]  # "I am listening", not "my turn"
    stops: frozenset[str]  # stop talking, now: also a plain no


def _cues(connectors: str, fillers: str, backchannels: str, stops: str) -> Cues:
    def split(text: str) -> frozenset[str]:
        return frozenset(fold(item) for item in text.split(","))

    return Cues(split(connectors), split(fillers), split(backchannels), split(stops))


def fold(text: str) -> str:
    """Lower case without accents or punctuation, single spaces: how words are compared."""
    plain = unicodedata.normalize("NFD", text.lower().strip())
    plain = "".join(char for char in plain if not unicodedata.combining(char) or char == "\u0306")
    return " ".join(_WORD.findall(unicodedata.normalize("NFC", plain)))


CUES: Final[dict[str, Cues]] = {
    "pt": _cues(
        "e,ou,mas,porque,pois,que,de,do,da,dos,das,em,no,na,nos,nas,com,sem,para,pra,pro,por,pelo,pela,se,quando,"
        "onde,como,então,aí,tipo,um,uma,uns,umas,o,os,as,meu,minha,seu,sua,eu,num,numa,até,entre,sobre,cada,quer,"
        "vou,vai,são,está,tá,porém,também,ao,à,às,é que,por exemplo",
        "é,éé,hum,hã,ah,ahn,eh,hmm,uh,tipo assim,deixa eu ver,como é que é,sei lá",
        "uhum,aham,hum,hã,ahã,sim,tá,tá bom,tá certo,ok,okay,certo,isso,isso aí,entendi,legal,beleza,ah,ah tá,é,"
        "pois é,claro,perfeito,ótimo,boa,show,verdade,hum hum,aham aham,sim sim,mhm",
        "para,pare,pára,espera,espere,peraí,espera aí,pera,calma,chega,silêncio,quieto,quieta,para para,cala,não,nada disso",
    ),
    "en": _cues(
        "and,or,but,because,so,that,the,a,an,of,to,in,on,at,with,without,for,from,if,when,where,like,my,your,his,her,"
        "their,our,is,are,was,were,i,we,they,by,about,into,than,then,which,who,also,just,really,very,for example",
        "um,uh,er,erm,hmm,ah,let me see,you know,i mean,well",
        "yeah,yes,yep,uh-huh,uh huh,mhm,mm-hmm,mm hmm,right,okay,ok,sure,got it,i see,cool,hmm,ah,oh,great,nice,true,"
        "yeah yeah,right right,exactly,of course",
        "stop,wait,hold on,quiet,enough,shush,pause,hang on,stop stop,wait wait,no,nope",
    ),
    "es": _cues(
        "y,o,pero,porque,que,de,del,la,el,los,las,un,una,unos,unas,en,con,sin,para,por,si,cuando,donde,como,entonces,"
        "mi,tu,su,es,al,a,entre,sobre,cada,también,yo,son,está,por ejemplo",
        "eh,este,pues,em,ah,mmm,o sea,a ver,déjame ver",
        "sí,ajá,vale,claro,ok,okay,bien,ya,entiendo,ah,exacto,perfecto,genial,mhm,sí sí,de acuerdo,bueno",
        "para,pare,espera,espere,basta,silencio,alto,un momento,calla,para para,no",
    ),
    "ru": _cues(
        "и,или,но,потому,что,в,на,с,для,по,к,от,из,если,когда,где,как,это,мой,моя,а,то,у,о,об,же,чтобы,я,мы,за,до,"
        "также,ещё,например",
        "э,эм,ну,мм,а,так,как бы,в общем",
        "да,угу,ага,ок,окей,хорошо,понятно,ясно,точно,верно,отлично,да да,а,м,конечно",
        "стоп,подожди,подождите,хватит,тихо,погоди,стой,минутку,замолчи,нет",
    ),
    "zh": _cues(
        "和,或者,但是,因为,所以,如果,的,把,在,跟,然后,还有,就是,比如,而且,或,与",
        "嗯,呃,那个,这个,额",
        "嗯,对,好,是,好的,哦,明白,行,可以,嗯嗯,对对,没错,是的",
        "停,等等,等一下,别说了,停下,安静,够了,不是,不对,不要",
    ),
}
_NONE: Final = Cues(frozenset(), frozenset(), frozenset(), frozenset())
# Sounds people make while listening, whatever the language and however the model spells them.
_NOISES: Final = frozenset("uhum aham uhm mhm mm mmm hm hmm hum huh uh um ah ahn oh eh er".split())


def cues_for(language: str) -> Cues:
    return CUES.get(language.split("-")[0].lower(), _NONE)


def words(text: str) -> list[str]:
    """Folded words; in Chinese, characters."""
    folded = fold(text)
    if _HAN.search(folded):
        return [part for chunk in folded.split() for part in (list(chunk) if _HAN.search(chunk) else [chunk])]
    return folded.split()


def sentences(text: str) -> list[str]:
    """`text` cut after each final punctuation; the last item may be unfinished."""
    found: list[str] = []
    pending = ""
    for match in _SENTENCE.finditer(text):
        piece = match.group()
        if not piece:
            continue
        pending += piece
        rest = text[match.end() :]
        if piece.rstrip("\"'”’»)]").endswith(".") and _continues(pending, rest):
            continue
        if pending.strip():
            found.append(pending.strip())
        pending = ""
    if pending.strip():
        found.append(pending.strip())
    return found


def _continues(before: str, after: str) -> bool:
    """The period belongs to a number or an abbreviation."""
    if before[-2:-1].isdigit() and after[:1].isdigit():
        return True
    last = fold(before).split()[-1:] or [""]
    return last[0] in _ABBREVIATIONS and bool(after.strip())


def is_finished(sentence: str) -> bool:
    return sentence.rstrip("\"'”’»)] ")[-1:] in tuple(_TERMINAL)


def sounds_unfinished(text: str, language: str) -> bool:
    """The person is likely to go on: a connector, a comma, an ellipsis or a filler at the end."""
    stripped = text.rstrip()
    if not stripped:
        return False
    if stripped.endswith((",", "...", "…", ":", ";", "，", "、", "-")):
        return True
    cues = cues_for(language)
    spoken = words(stripped)
    if stripped[-1] in "?!？！":
        return False
    for size in (3, 2, 1):
        tail = " ".join(spoken[-size:])
        if len(spoken) >= size and (tail in cues.connectors or tail in cues.fillers):
            return not (size == 1 and len(spoken) == 1 and tail in cues.backchannels)
    joined = "".join(spoken)
    return bool(_HAN.search(joined)) and any(joined.endswith(item) for item in cues.connectors)


def is_backchannel(text: str, language: str) -> bool:
    """ "Uhum", "right, right": listening noises, alone or together."""
    cues = cues_for(language)
    spoken = words(text)
    if not spoken or len(spoken) > 5:
        return False
    joined = " ".join(spoken)
    if joined in cues.backchannels or joined.replace(" ", "") in cues.backchannels:
        return True
    return all(word in cues.backchannels or word in cues.fillers or word in _NOISES for word in spoken)


def letters(text: str) -> int:
    """How much was said. A Chinese character says as much as three letters."""
    return sum(3 if _HAN.match(char) else char.isalnum() for char in text)


def is_stop(text: str, language: str) -> bool:
    """It begins with a request to stop talking, or with a no."""
    cues = cues_for(language)
    spoken = words(text)
    if any(" ".join(spoken[:size]) in cues.stops for size in (1, 2, 3) if len(spoken) >= size):
        return True
    return any("".join(spoken).startswith(stop) for stop in cues.stops if _HAN.search(stop))


def echoes(text: str, spoken: str) -> bool:
    """Most of what was heard is what the assistant was just saying: its own echo."""
    heard = words(text)
    if len(heard) < 2:
        return False
    said = set(words(spoken))
    return sum(word in said for word in heard) / len(heard) >= 0.75


def begins_inside(text: str, spoken: str) -> bool:
    """Its first two words are in a row in what the assistant was just saying: "no, the" of a reply
    that says "no, the budget is closed", but not a "no, no" of the person."""
    heard, said = words(text)[:2], words(spoken)
    return len(heard) == 2 and any(said[at : at + 2] == heard for at in range(len(said)))


def common_words(first: str, second: str) -> int:
    """How many characters of `second` are the same words at the start of `first`: what will not
    change any more in a rolling transcript."""
    a, b = list(_WORD.finditer(first)), list(_WORD.finditer(second))
    end = 0
    for left, right in zip(a, b, strict=False):
        if fold(left.group()) != fold(right.group()):
            break
        end = right.end()
    return end


def resemblance(phrase: str, text: str) -> float:
    """How well `phrase` is found somewhere inside `text`, letter by letter: 1 is exact, and
    unrelated speech stays below about 0.5. For names that a recognizer spells as it can."""
    wanted, given = fold(phrase).replace(" ", ""), fold(text).replace(" ", "")
    if not wanted or not given:
        return 0.0
    row = [0] * (len(given) + 1)  # it may begin anywhere
    for index, letter in enumerate(wanted, 1):
        before, row = row, [index]
        for at, other in enumerate(given, 1):
            row.append(min(before[at - 1] + (letter != other), before[at] + 1, row[at - 1] + 1))
    return 1.0 - min(row) / len(wanted)


def phrase_words(phrase: str, spoken: Sequence[str]) -> int:
    """How many of the first words are `phrase`, however they were spelled: "Hey Mate, what time
    is it?" begins with two words of a wake phrase. 0 when it is not there."""
    wanted = fold(phrase).replace(" ", "")
    row = list(range(len(wanted) + 1))
    best, cost = 0, 0.35 * len(wanted)
    for count, word in enumerate(spoken, 1):
        for letter in fold(word).replace(" ", ""):
            before, row = row, [0]  # it may begin after a stray sound
            for index, other in enumerate(wanted, 1):
                row.append(min(before[index - 1] + (letter != other), before[index] + 1, row[index - 1] + 1))
        if row[-1] < cost:
            best, cost = count, row[-1]
    return best
