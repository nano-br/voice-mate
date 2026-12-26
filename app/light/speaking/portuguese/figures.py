"""What is written with figures and signs, in the words a Brazilian says: "2 janelas" is "duas janelas"."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final

from app.light.speaking.pronounce import roman

_UNITS: Final = (
    "zero um dois três quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito "
    "dezenove"
).split()
_TENS: Final = "_ _ vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split()
_HUNDREDS: Final = (
    "_ cento duzentos trezentos quatrocentos quinhentos seiscentos setecentos oitocentos novecentos"
).split()
_SCALES: Final = (("", ""), ("mil", "mil"), ("milhão", "milhões"), ("bilhão", "bilhões"), ("trilhão", "trilhões"))
_FIRST: Final = "_ primeiro segundo terceiro quarto quinto sexto sétimo oitavo nono".split()
_TENTH: Final = (
    "_ décimo vigésimo trigésimo quadragésimo quinquagésimo sexagésimo septuagésimo octogésimo nonagésimo"
).split()
_MONTHS: Final = ("_ janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro").split()
# Sign after a number: what one and what many are called.
_MEASURES: Final[dict[str, tuple[str, str]]] = {
    "km/h": ("quilômetro por hora", "quilômetros por hora"),
    "km": ("quilômetro", "quilômetros"),
    "cm": ("centímetro", "centímetros"),
    "mm": ("milímetro", "milímetros"),
    "m²": ("metro quadrado", "metros quadrados"),
    "m": ("metro", "metros"),
    "kg": ("quilo", "quilos"),
    "mg": ("miligrama", "miligramas"),
    "g": ("grama", "gramas"),
    "ml": ("mililitro", "mililitros"),
    "l": ("litro", "litros"),
    "kb": ("quilobyte", "quilobytes"),
    "mb": ("megabyte", "megabytes"),
    "gb": ("gigabyte", "gigabytes"),
    "tb": ("terabyte", "terabytes"),
    "ghz": ("giga-hertz", "giga-hertz"),
    "mhz": ("mega-hertz", "mega-hertz"),
    "khz": ("quilo-hertz", "quilo-hertz"),
    "hz": ("hertz", "hertz"),
    "ms": ("milissegundo", "milissegundos"),
    "min": ("minuto", "minutos"),
    "seg": ("segundo", "segundos"),
    "s": ("segundo", "segundos"),
    "°c": ("grau", "graus"),
    "ºc": ("grau", "graus"),
    "°": ("grau", "graus"),
    "fps": ("quadro por segundo", "quadros por segundo"),
    "px": ("pixel", "pixels"),
    "w": ("watt", "watts"),
    "%": ("por cento", "por cento"),
}
# What comes after the amount for thousands and millions, and the word of one of them.
_TIMES: Final[dict[str, str]] = {
    "mil": "mil", "k": "mil", "K": "mil",
    "milhão": "milhão", "milhões": "milhão", "mi": "milhão", "M": "milhão",
    "bilhão": "bilhão", "bilhões": "bilhão", "bi": "bilhão", "B": "bilhão",
    "trilhão": "trilhão", "trilhões": "trilhão", "tri": "trilhão",
}  # fmt: skip
_MONEY: Final[dict[str, tuple[str, str]]] = {
    "R$": ("real", "reais"),
    "US$": ("dólar", "dólares"),
    "$": ("dólar", "dólares"),
    "€": ("euro", "euros"),
    "£": ("libra", "libras"),
}
_MEN_IN_A: Final = frozenset(  # masculine, in spite of the "a"
    "dia programa problema sistema mapa tema idioma planeta grama quilograma miligrama telegrama diagrama esquema "
    "clima cinema drama poema teorema trauma fantasma formato megabyte panorama dilema lema emblema".split()
)
_WOMEN: Final = re.compile(
    r"(?:a|ção|ções|são|sões|dade|dades|gem|gens|tude|tudes|vez|vezes|noite|noites|parte|partes|frase|frases|classe"
    r"|classes|mulher|mulheres|chave|chaves|base|bases|fonte|fontes|rede|redes|branch|branches|issue|issues|tag|tags"
    r"|voz|vozes|cor|cores|mão|mãos|lei|leis|fase|fases|sede|sedes|paredes?|imagens?|mães?|flor|flores|luz|luzes"
    r"|apis?|urls?)$"
)
# After a number these are not what is counted: "de 1 a 10", "faltam 2 para acabar".
_LITTLE: Final = frozenset(
    "a as da na para pra mas apenas ainda agora nunca ela essa esta sua minha cada era fora".split()
)
# Before a number: what follows is a woman, or the hour. "as 2 primeiras", "das 2 às 4".
_HERS: Final = frozenset("às à as das nas pelas essas estas aquelas".split())
# Before a number: it is a name, and counts nothing. "a opção 1 funciona".
_NAMED: Final = frozenset(
    "opção etapa item versão página passo teste número fase capítulo parte linha coluna nível grupo bloco tarefa aula "
    "episódio temporada sala mesa porta pergunta questão resposta regra tabela figura camada semana rodada unidade "
    "prioridade tela aba fila sprint issue plano cenário modelo turma anexo exercício apartamento erro bug commit "
    "ajuste ponto pr".split()
)
# The same for several at once, as in "as linhas 1210-1245". Not "números": what follows may be a telephone.
_SEVERAL: Final = frozenset(
    "opções etapas itens versões páginas passos testes fases capítulos partes linhas colunas níveis grupos blocos "
    "tarefas aulas episódios temporadas salas mesas portas perguntas questões respostas regras tabelas figuras camadas "
    "rodadas prioridades telas abas filas sprints issues erros bugs commits ajustes pontos prs".split()
)
_JOINS: Final = _LITTLE | frozenset("de do dos das e ou em no nos nas por com que".split())
# These end in "s" and are not what is counted: "na etapa 2 todas abrem", "com 1M os testes passam".
_GOES_ON: Final = _JOINS | frozenset(
    "os às aos mas mais menos antes depois após pois todos todas eles elas esses essas estes estas aqueles aquelas "
    "alguns algumas meus minhas seus suas nossos nossas".split()
)

# After one of these a number up to ten is the first, the second: "João Paulo segundo", "século quinto".
_KINGS: Final = frozenset(
    "século séc joão paulo pedro bento pio henrique luís luiz luis carlos felipe filipe afonso ricardo leão gregório "
    "clemente inocêncio napoleão guilherme jorge eduardo francisco sisto júlio urbano alexandre nicolau".split()
)
_QUEENS: Final = frozenset("elizabeth elisabeth isabel maria catarina margarida mary".split())

_PARTS: Final = {
    "1/2": "meio",
    "1/3": "um terço",
    "2/3": "dois terços",
    "1/4": "um quarto",
    "3/4": "três quartos",
    "24/7": "vinte e quatro por sete",
}

_NUMBER: Final = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_NEXT: Final = r"(?=(?:\s+(?P<next>da\s+(?:manhã|tarde|noite|madrugada)(?!\w)|[^\W\d_]+))?)"
_BEFORE: Final = re.compile(r"([^\W\d_]+)\s+$")
# A sign of one letter is what it is only as it is written: "5g" is a weight, "5G" a network.
_EITHER: Final = {"l": "[lL]", "w": "[wW]"}
_SIGNS: Final = "|".join(
    _EITHER.get(sign, re.escape(sign)) if len(sign) == 1 else f"(?i:{re.escape(sign)})"
    for sign in sorted(_MEASURES, key=len, reverse=True)
)


def cardinal(value: int, *, feminine: bool = False) -> str:
    if value == 0:
        return "zero"
    groups: list[tuple[int, int]] = []
    scale = 0
    while value and scale < len(_SCALES):
        value, group = divmod(value, 1000)
        if group:
            groups.append((group, scale))
        scale += 1
    said: list[str] = []
    for group, scale in reversed(groups):
        words = _below_a_thousand(group, feminine=feminine and scale < 2)
        if scale == 1 and group == 1:
            words = "mil"
        elif scale:
            words += " " + _SCALES[scale][group > 1]
        said.append(words)
    last = groups[0][0]
    if len(said) > 1 and (last < 100 or last % 100 == 0):  # "mil e vinte", "mil e cem"; but "mil duzentos e dez"
        return " ".join(said[:-1]) + " e " + said[-1]
    return " ".join(said)


def _below_a_thousand(value: int, *, feminine: bool) -> str:
    if value == 100:
        return "cem"
    hundreds, rest = divmod(value, 100)
    said = []
    if hundreds:
        word = _HUNDREDS[hundreds]
        said.append(word[:-2] + "as" if feminine and hundreds > 1 else word)
    if rest >= 20:
        said.append(_TENS[rest // 10])
        rest %= 10
    if rest:
        said.append({1: "uma", 2: "duas"}.get(rest, _UNITS[rest]) if feminine else _UNITS[rest])
    return " e ".join(said)


def ordinal(value: int, *, feminine: bool = False) -> str:
    if not 0 < value < 100:
        return cardinal(value, feminine=feminine)
    said = [word for word in (_TENTH[value // 10], _FIRST[value % 10]) if word != "_"]
    return " ".join(word[:-1] + "a" if feminine else word for word in said)


def one_by_one(digits: str) -> str:
    return " ".join("meia" if digit == "6" else _UNITS[int(digit)] for digit in digits)


def _amount(written: str, *, feminine: bool = False) -> str:
    whole, _, decimals = written.replace(".", "").partition(",")
    if len(whole) > 1 and whole[0] == "0":
        return one_by_one(whole)
    said = cardinal(int(whole), feminine=feminine) if len(whole) < 13 else one_by_one(whole)
    return f"{said} vírgula {_decimals(decimals)}" if decimals else said


def _decimals(digits: str) -> str:
    if digits[0] == "0" or len(digits) > 2:
        return " ".join(_UNITS[int(digit)] for digit in digits)
    return cardinal(int(digits))


def _word_before(found: re.Match[str]) -> str:
    before = _BEFORE.search(found.string, max(0, found.start() - 30), found.start())
    return before[1].lower() if before else ""


def _are_counted(word: str | None) -> bool:
    """Is this what a number above one counts? What is many ends in "s"; the rest is a verb, a preposition..."""
    word = (word or "").lower()
    return word.endswith("s") and word not in _GOES_ON


def _counts_women(found: re.Match[str], written: str) -> bool:
    """Is what this number counts feminine? The words around it say so: "2 janelas", "às 2", "2 da tarde"."""
    said = _word_before(found)
    word = (found["next"] or "").lower()
    if said in _HERS or word.startswith("da "):
        return True
    if not word or word in _LITTLE or (written != "1" and not word.endswith("s")):
        return False
    if said in _NAMED | _SEVERAL and not (word == "vez" if written == "1" else _are_counted(word)):
        return False  # "a etapa 2 mostra", but "rodei o teste 2 vezes"
    singular = word[:-1] if word.endswith("s") else word
    return singular not in _MEN_IN_A and _WOMEN.search(singular if singular.endswith("a") else word) is not None


def _is_one(written: str) -> bool:
    return written in ("1", "0") or written.startswith(("0,", "1,"))


def _are_round_millions(written: str) -> bool:
    """ "dois milhões DE reais", but "dois mil reais"."""
    whole = written.replace(".", "")
    return len(whole) > 6 and whole.endswith("000000")


def _times(written: str, scale: str) -> str:
    """ "2" and "milhão": "dois milhões"."""
    if scale == "mil":
        return "mil" if written == "1" else f"{_amount(written)} mil"
    return f"{_amount(written)} {scale if _is_one(written) else scale.replace('ão', 'ões')}"


def _roman(found: re.Match[str]) -> str:
    before = (found["before"] or "").rstrip(" .").lower()
    named, value = before in _KINGS or before in _QUEENS, roman(found["roman"])
    if len(found["roman"]) == 1 and not named:
        return found[0]  # a letter
    said = ordinal(value, feminine=before in _QUEENS) if named and value < 11 else cardinal(value)
    return (found["before"] or "") + said


def _date(found: re.Match[str]) -> str:
    day, month, year = (int(found[name]) if found[name] else 0 for name in ("day", "month", "year"))
    if not (0 < day < 32 and 0 < month < 13):
        return found[0]
    said = f"{'primeiro' if day == 1 else cardinal(day)} de {_MONTHS[month]}"
    if len(found["year"] or "") == 2:
        year += 2000 if year < 50 else 1900
    return f"{said} de {cardinal(year)}" if year else said


def _clock(found: re.Match[str]) -> str:
    hour, minute = int(found["hour"]), int(found["minute"] or 0)
    if hour > 24 or minute > 59:
        return found[0]
    said = cardinal(hour, feminine=True)
    if minute and found["colon"]:
        return f"{said} e {cardinal(minute)}"
    said += " hora" if hour < 2 else " horas"
    return f"{said} e {cardinal(minute)}" if minute else said


def _money(found: re.Match[str]) -> str:
    whole, _, cents = found["amount"].replace(".", "").partition(",")
    one, many = _MONEY[found["coin"]]
    minus = "menos " if found["minus"] else ""
    if found["scale"]:
        scale = _TIMES[found["scale"]]
        return f"{minus}{_times(found['amount'], scale)} {many if scale == 'mil' else f'de {many}'}"
    if len(whole) > 15:  # there is no name for so much
        return f"{minus}{one_by_one(whole)} {many}"
    feminine = one.endswith("a")
    if cents[2:].strip("0"):  # finer than cents: "US$ 0,003"
        return f"{minus}{_amount(found['amount'], feminine=feminine)} {one if _is_one(found['amount']) else many}"
    said = []
    if int(whole) or not int(cents or 0):
        of = "de " if _are_round_millions(whole) else ""
        said.append(f"{cardinal(int(whole), feminine=feminine)} {of}{one if int(whole) == 1 else many}")
    if cents and int(cents[:2].ljust(2, "0")):
        value = int(cents[:2].ljust(2, "0"))
        said.append(f"{cardinal(value)} {'centavo' if value == 1 else 'centavos'}")
    return minus + " e ".join(said)


# "1A ou 1B", "entre o 1A e o 1B", "1A, 2B e 3B": a sign and two little words may lie between two labels.
_LINK: Final = r"\s*[,;/-]?\s*(?:(?:e|ou|nem|com|para|pra|ao|até|do|da|o|a|os|as)\s+){0,2}"
_AFTER_AN_A: Final = re.compile(rf"(?<!\w)\d+A(?:{_LINK}\d+[B-E])*{_LINK}$")


def _is_a_label(found: re.Match[str]) -> bool:
    """Is this "B" the letter that comes after an "A", and no billion? It is right behind such labels, and also
    wherever the same number has an "A" in the sentence: "o 1B vem antes do 1A"."""
    if _AFTER_AN_A.search(found.string, 0, found.start()):
        return True
    counts = (found["next"] or "").lower() == "de" or _are_counted(found["next"])
    return not counts and re.search(rf"(?<![\w.,]){re.escape(found['amount'])}A(?!\w)", found.string) is not None


def _scaled(found: re.Match[str]) -> str:
    written, scale = found["amount"], found["scale"].strip()
    if (scale == "K" and len(written) == 1) or (scale in "KMB" and _word_before(found) in _NAMED):
        return found[0]  # "4K" is a size of picture, and "a opção 1B" a name
    if scale == "B" and _is_a_label(found):
        return found[0]
    said = _times(written, _TIMES[scale])
    return f"{said} de" if _TIMES[scale] != "mil" and _are_counted(found["next"]) else said


def _times_over(found: re.Match[str]) -> str:
    """ "2x mais rápido"."""
    return f"{_amount(found['amount'], feminine=True)} {'vez' if found['amount'] == '1' else 'vezes'}"


def _measure(found: re.Match[str]) -> str:
    one, many = _MEASURES[found["sign"].lower()]
    of = "de " if _are_round_millions(found["amount"]) and found["sign"] != "%" else ""
    return f"{_amount(found['amount'])} {of}{one if _is_one(found['amount']) else many}"


def _hours(found: re.Match[str]) -> str:
    return f"{_amount(found['amount'], feminine=True)} {'hora' if _is_one(found['amount']) else 'horas'}"


def _ordinal(found: re.Match[str]) -> str:
    return ordinal(int(found["value"]), feminine=found["mark"] == "ª")


def _version(found: re.Match[str]) -> str:
    return " ponto ".join(cardinal(int(part)) if len(part) < 5 else one_by_one(part) for part in found[0].split("."))


def _fraction(found: re.Match[str]) -> str:
    part, whole = found["part"], found["whole"]
    return _PARTS.get(f"{part}/{whole}") or f"{cardinal(int(part))} de {cardinal(int(whole))}"


def _code(found: re.Match[str]) -> str:
    """The number of a document, a postal code or a telephone: figure by figure, with its pauses."""
    return ", ".join(one_by_one(part) for part in re.split(r"[./-]", found[0]))


def _telephone(found: re.Match[str]) -> str:
    low, high = found["low"], found["high"]
    years = {low[:2], high[:2]} <= {"19", "20"}
    rounded = low[-1] == high[-1] == "0"
    listed = _word_before(found) in _SEVERAL  # "as linhas 1210-1245"
    return found[0] if (years or rounded or listed) and low < high else _code(found)


def _range(found: re.Match[str]) -> str:
    feminine = _counts_women(found, found["high"])
    return f"{_amount(found['low'], feminine=feminine)} a {_amount(found['high'], feminine=feminine)}"


def _plain(found: re.Match[str]) -> str:
    written = found["amount"]
    if len(written) > 6 and written.isdigit():
        return one_by_one(written)
    said = _amount(written, feminine=_counts_women(found, written))
    return f"{said} de" if _are_round_millions(written) and _are_counted(found["next"]) else said


_RULES: Final[tuple[tuple[re.Pattern[str], Callable[[re.Match[str]], str]], ...]] = tuple(
    (re.compile(pattern), said)
    for pattern, said in (
        (  # "1.5x", "2.5B", "1.2 milhão", "US$ 2.50": a decimal point, as it is written in English
            r"(?<![\w.,])(\d+)\.(\d{1,2})(?=(?:\s?(?:[xX×]|mil|(?:mi|bi|tri)(?:lhão|lhões)?)|[kKMB])(?!\w))"
            r"|((?:R\$|US\$|[$€£])\s?\d+)\.(\d{1,2})(?!\w|[.,]\d)",
            lambda found: f"{found[1] or found[3]},{found[2] or found[4]}",
        ),
        (r"(?P<before>[^\W\d_]+\.?\s+)?(?<!\w)(?P<roman>(?=[XVI])X{0,3}(?:IX|IV|V?I{0,3}))(?!\w)", _roman),
        (r"(?<!\w)[vV]\.?(?=\d)", lambda _: "versão "),
        (r"(?<!\w)[nN][º°]\s?(?=\d)", lambda _: "número "),
        (r"(?<![\w.,)])[-−](?=(?:(?:R\$|US\$|[$€£])\s?)?\d)", lambda _: "menos "),
        (
            r"(?<![\w.,/-])(?:\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}|\d{5}-\d{3,4})(?![\w-])",
            _code,
        ),
        (r"(?<![\w.,/-])(?P<low>\d{4})-(?P<high>\d{4})(?![\w-])", _telephone),
        (r"(?<![\w/.-])(?P<day>\d{1,2})/(?P<month>\d{1,2})/(?P<year>\d{4}|\d{2})(?![\w/])", _date),
        (r"(?<![\w/.-])(?P<year>\d{4})-(?P<month>\d{2})-(?P<day>\d{2})(?!\w)", _date),
        (r"(?<![\w/.-])(?P<day>\d{1,2})/(?P<month>\d{2})(?P<year>)(?![\w/])", _date),
        (r"(?<![\w:.,])(?P<hour>\d{1,2})(?:(?P<colon>:)|h)(?P<minute>\d{2})(?:min)?(?![\w:])", _clock),
        (
            rf"(?P<coin>R\$|US\$|\$|€|£)\s?(?P<minus>menos\s)?(?P<amount>{_NUMBER})(?:\s?(?P<scale>{'|'.join(_TIMES)})(?!\w))?",
            _money,
        ),
        (rf"(?<![\w.,])(?P<amount>{_NUMBER})(?P<scale>\s?(?:mi|bi)|[kKMB])(?!\w){_NEXT}", _scaled),
        (rf"(?<![\w.,])(?P<amount>{_NUMBER})\s?h(?:oras?)?(?!\w)", _hours),
        (rf"(?<![\w.,])(?P<amount>{_NUMBER})\s?(?P<sign>{_SIGNS})(?!\w)", _measure),
        (r"(?<![\w.,])(?P<value>\d{1,2})(?P<mark>[ºª])(?!\w)", _ordinal),
        (
            r"(?<![\w.,])(?!\d{1,3}(?:\.\d{3})+(?!\.?\d))\d+(?:\.\d+){2,}(?![\w,])|(?<![\w.,])\d+\.\d{1,2}(?![\w,]|\.\d)|(?<![\w.,])0\.\d+(?!\w)",
            _version,
        ),
        (rf"(?<![\w.,-])(?P<low>{_NUMBER})\s?[-–]\s?(?P<high>{_NUMBER})(?![\w-]){_NEXT}", _range),
        (r"(?<![\w/.,-])(?P<part>\d{1,3})/(?P<whole>\d{1,3})(?![\w/])", _fraction),
        (r"(?<=\d)\s?[xX×]\s?(?=\d)", lambda _: " por "),
        (rf"(?<![\w.,])(?P<amount>{_NUMBER})\s?[xX×](?!\w)", _times_over),
        (r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", lambda _: " "),  # "WSL2", "3D"
        (rf"(?P<amount>{_NUMBER}){_NEXT}", _plain),
    )
)


def in_words(text: str) -> str:
    for pattern, said in _RULES:
        text = pattern.sub(said, text)
    return text
