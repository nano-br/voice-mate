"""How a Brazilian sentence becomes sounds, in the symbols the voice learned with."""

from __future__ import annotations

import unicodedata

import pytest

from app.light.speaking.portuguese import sounds
from app.light.speaking.portuguese.figures import in_words
from app.light.speaking.portuguese.foreign import SAID
from app.light.speaking.portuguese.openness import _CLOSED, _OPEN, is_open
from app.light.speaking.portuguese.words import read
from app.protocol.live import SpokenName

# What the model knows how to say (`vocab.json` of its pack).
SYMBOLS = frozenset(";:,.!? abdefijklmnoprstuvwxyzæɐɛɔʊɪɡʃʒʧʤɲŋɾəAIOWYˈˌː\u0303")


def said(text: str, *names: SpokenName) -> str:
    return unicodedata.normalize("NFC", sounds(text, names))


# --- a word ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("word", "sound"),
    [
        ("testes", "tˈɛsʧys"),  # the "te" of the end is the one of Brazil, and the "s" is not a "sh"
        ("noite", "nˈoɪʧy"),
        ("gente", "ʒˈAŋʧy"),
        ("dia", "ʤˈiæ"),
        ("brasil", "brazˈiʊ"),
        ("carro", "kˈaxʊ"),
        ("caro", "kˈaɾʊ"),
        ("honra", "ˈoŋxæ"),
        ("quente", "kˈAŋʧy"),
        ("cinquenta", "sˌiŋkwˈAŋtæ"),
        ("aguentar", "ˌaɡwAŋtˈar"),
        ("guitarra", "ɡˌitˈaxæ"),
        ("coração", "kˌoɾasˈɐ̃ʊ̃"),
        ("mãe", "mˈɐ̃y"),
        ("senha", "sˈeɲæ"),
        ("filho", "fˈiljʊ"),
        ("nascer", "nasˈer"),
        ("mesmo", "mˈezmʊ"),
        ("falam", "fˈalɐ̃ʊ̃"),
        ("rapidamente", "xˌapidæmˈAŋʧy"),
    ],
)
def test_a_word_is_said_as_in_brazil(word: str, sound: str) -> None:
    assert read(word).spoken() == sound


@pytest.mark.parametrize(
    ("word", "sound"),
    [("táxi", "ks"), ("fixo", "ks"), ("exame", "z"), ("próximo", "s"), ("texto", "s"), ("caixa", "ʃ"), ("xícara", "ʃ")],
)
def test_an_x_has_four_sounds(word: str, sound: str) -> None:
    letters = read(word).spoken()
    assert sound in letters
    assert not any(other in letters for other in {"ks", "z", "s", "ʃ"} - {sound} if other not in sound)


@pytest.mark.parametrize(
    ("word", "apart"),
    [("saúde", 3), ("país", 2), ("rainha", 3), ("juiz", 2), ("caixa", 2), ("história", 3), ("ciência", 2), ("saiu", 2)],
)
def test_two_vowels_are_one_syllable_or_two(word: str, apart: int) -> None:
    assert read(word).hearts == apart


@pytest.mark.parametrize(
    ("opened", "closed"),
    [("nova", "novo"), ("novos", "novo"), ("ela", "ele"), ("essa", "esse"), ("olhos", "olho"), ("quer", "ler")],
)
def test_the_ending_tells_how_open_the_vowel_is(opened: str, closed: str) -> None:
    assert is_open(opened)
    assert not is_open(closed)


def test_no_ending_is_open_and_closed_at_once() -> None:
    assert not set(_OPEN.split()) & set(_CLOSED.split())


def test_the_past_of_an_irregular_verb_is_open() -> None:
    assert is_open("tiveram") and is_open("soubesse") and is_open("esperam")
    assert not is_open("venderam") and not is_open("vendesse")


# --- figures and signs --------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("written", "words"),
    [
        ("2 janelas e 2 arquivos", "duas janelas e dois arquivos"),
        ("21 pessoas em 101 dias", "vinte e uma pessoas em cento e um dias"),
        ("1.234 vezes", "mil duzentas e trinta e quatro vezes"),
        ("1500, 1100 e 0", "mil e quinhentos, mil e cem e zero"),
        ("2.000.000 pessoas", "dois milhões de pessoas"),
        ("às 15:30 ou 1h30, em 10 h", "às quinze e trinta ou uma hora e trinta, em dez horas"),
        ("R$ 10,50 e R$ 1", "dez reais e cinquenta centavos e um real"),
        ("US$ 3,5 milhões", "três vírgula cinco milhões de dólares"),
        ("23/12/2026 e 2026-01-01", "vinte e três de dezembro de dois mil e vinte e seis e primeiro de janeiro de dois mil e vinte e seis"),
        ("1º lugar, 2ª vez", "primeiro lugar, segunda vez"),
        ("3,5 GB, 1 GB e 10%", "três vírgula cinco gigabytes, um gigabyte e dez por cento"),
        ("-5 graus", "menos cinco graus"),
        ("versão 3.14.2 e v2", "versão três ponto quatorze ponto dois e versão dois"),
        ("3/4 da tela, 10-15 minutos", "três quartos da tela, dez a quinze minutos"),
        ("1920x1080", "mil novecentos e vinte por mil e oitenta"),
        ("007 e 11987654321", "zero zero sete e um um nove oito sete meia cinco quatro três dois um"),
        ("O século XXI, Luís XIV e o capítulo IV", "O século vinte e um, Luís quatorze e o capítulo quatro"),
        ("João Paulo II, Pedro I e Elizabeth II", "João Paulo segundo, Pedro primeiro e Elizabeth segunda"),
        ("a vitamina X", "a vitamina X"),
        ("de 1 a 10", "de um a dez"),
        ("a opção 1 funciona e a opção 2 falha", "a opção um funciona e a opção dois falha"),
        ("1 janela e 1 arquivo", "uma janela e um arquivo"),
        ("das 2 às 4, ou 1 da tarde", "das duas às quatro, ou uma da tarde"),
        ("as 2 primeiras, essas 2 e os 2 últimos", "as duas primeiras, essas duas e os dois últimos"),
        ("são 2 mas faltam 2 para acabar", "são dois mas faltam dois para acabar"),
        ("98765-4321", "nove oito sete meia cinco, quatro três dois um"),
        ("3333-4444", "três três três três, quatro quatro quatro quatro"),
        ("1990-1995", "mil novecentos e noventa a mil novecentos e noventa e cinco"),
        ("1200-1350 palavras", "mil e duzentas a mil trezentas e cinquenta palavras"),
        ("CPF 123.456.789-09", "CPF um dois três, quatro cinco meia, sete oito nove, zero nove"),
        ("CNPJ 12.345.678/0001-90", "CNPJ um dois, três quatro cinco, meia sete oito, zero zero zero um, nove zero"),
        ("CEP 01310-100", "CEP zero um três um zero, um zero zero"),
        ("rede 5G, 4K, 60 W e 5 g", "rede cinco G, quatro K, sessenta watts e cinco gramas"),
        ("-R$ 500 e R$ -2", "menos quinhentos reais e menos dois reais"),
        ("R$ 0,00 e R$ 0,50", "zero reais e cinquenta centavos"),
        ("15/03/85", "quinze de março de mil novecentos e oitenta e cinco"),
        ("15/03/26", "quinze de março de dois mil e vinte e seis"),
        ("R$ 2 mi, R$ 1,5 bi e R$ 10k", "dois milhões de reais, um vírgula cinco bilhão de reais e dez mil reais"),
        ("200k tokens, 1M de linhas e 2M linhas", "duzentos mil tokens, um milhão de linhas e dois milhões de linhas"),
        ("R$ 1000000000000000", f"um{' zero' * 15} reais"),
        ("US$ 0,003 e US$ 2,125", "zero vírgula zero zero três dólar e dois vírgula um dois cinco dólares"),
        ("R$ 1.000.000, 2.000.000 km e R$ 1.500.000", "um milhão de reais, dois milhões de quilômetros e um milhão e quinhentos mil reais"),
        ("rodei o teste 2 vezes e a tarefa 1 vez", "rodei o teste duas vezes e a tarefa uma vez"),
        ("apareceram na tela 2 mensagens", "apareceram na tela duas mensagens"),
        ("na etapa 2 todas abrem", "na etapa dois todas abrem"),
        ("nas linhas 1-2 das tabelas", "nas linhas um a dois das tabelas"),
        ("2 das 5 janelas", "duas das cinco janelas"),
        ("a opção 1B ou o passo 2B", "a opção um B ou o passo dois B"),
        ("um modelo de 8B", "um modelo de oito bilhões"),
        ("com 1M os testes passam, mas 2M está no limite", "com um milhão os testes passam, mas dois milhões está no limite"),
        ("1.000.000 está bom", "um milhão está bom"),
        ("as linhas 1210-1245", "as linhas mil duzentos e dez a mil duzentos e quarenta e cinco"),
        ("o número 3221-4567", "o número três dois dois um, quatro cinco meia sete"),
        ("2x mais rápido, 1x e 3 x 4", "duas vezes mais rápido, uma vez e três por quatro"),
        ("1.5x mais rápido e 2,5x", "uma vírgula cinco vezes mais rápido e duas vírgula cinco vezes"),
        ("a opção 1A ou 1B", "a opção um A ou um B"),
        ("os itens 1A/1B e 2A a 2B", "os itens um A/um B e dois A a dois B"),
        ("escolha entre o 1A e o 1B", "escolha entre o um A e o um B"),
        ("veja do 1A até o 1B", "veja do um A até o um B"),
        ("os itens 1A, 2B e 3B", "os itens um A, dois B e três B"),
        ("tanto o 1A quanto o 1B", "tanto o um A quanto o um B"),
        ("o 1B vem antes do 1A", "o um B vem antes do um A"),
        ("um cabo de 1A e um modelo de 1B de parâmetros", "um cabo de um A e um modelo de um bilhão de parâmetros"),
        ("são 2.5B de parâmetros", "são dois vírgula cinco bilhões de parâmetros"),
        ("US$ 1.5M e 3.2k", "um vírgula cinco milhão de dólares e três vírgula dois mil"),
        ("custa US$ 2.50 ou $ 20.5.", "custa dois dólares e cinquenta centavos ou vinte dólares e cinquenta centavos."),
        ("R$ 2.500 e 1.2 milhão", "dois mil e quinhentos reais e um vírgula dois milhão"),
        ("uma fonte de 2A e um modelo de 8B", "uma fonte de dois A e um modelo de oito bilhões"),
        ("2.5X maior numa folha 3X4", "duas vírgula cinco vezes maior numa folha três por quatro"),
        ("o commit 2 das correções", "o commit dois das correções"),
        ("o erro 2 nas linhas novas", "o erro dois nas linhas novas"),
    ],
)  # fmt: skip
def test_what_is_in_figures_is_said_in_words(written: str, words: str) -> None:
    assert in_words(written) == words


# --- a sentence ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("text", "sound"),
    [
        ("Hoje de noite a gente vai testar tudo de novo.", "ˈoʒy ʤy nˈoɪʧj a ʒˈAŋʧy vI testˈar tˈudʊ ʤy nˈovʊ."),
        ("Os amigos de ontem.", "ʊz ˌæmˈiɡʊz ʤj ˈoŋtAŋ."),
        ("Eu gosto do jogo.", "eʊ ɡˈɔstʊ dʊ ʒˈoɡʊ."),
        ("O gosto do café.", "ʊ ɡˈostʊ dʊ kafˈɛ."),
        ("Eu já não jogo.", "eʊ ʒˈa nˌɐ̃ʊ̃ ʒˈɔɡʊ."),
        ("Não sei. Não.", "nˌɐ̃ʊ̃ sˈA. nˈɐ̃ʊ̃."),
        ("Ele disse (baixinho) que sim.", "ˌely ʤˈisy, bˌIʃˈiɲʊ, ky sˈiŋ."),
        ("Está pronto (quase).", "estˌa prˈoŋtʊ, kwˈazy."),
        ("Sim... O que é isso?!", "sˈiŋ... ʊ ky ɛ ˈisʊ?"),
    ],
)
def test_the_words_of_a_sentence_meet(text: str, sound: str) -> None:
    assert said(text) == sound


@pytest.mark.parametrize(
    ("text", "same"),
    [
        ("O PR da API.", "O pê érre da á pê í."),
        ("O plano E.", "O plano é."),
        ("Vi no GitHub.", "Vi no guitirrábe."),
        ("Abra https://www.site.com.br/pagina?x=1. Pronto.", "Abra site ponto com ponto br. Pronto."),
        ("O Dr. João e a Sra. Ana.", "O doutor João e a senhora Ana."),
        ("um e-mail", "um email"),
        ("o arquivo config_local", "o arquivo config local"),
        ("O LiveService – novo", "O live service, novo"),
        ("a 80 km/h", "a oitenta quilômetros por hora"),
        ("100 MB/s", "cem megabytes por segundo"),
        ("R$ 20/mês, ou R$ 2 mi/ano", "vinte reais por mês, ou dois milhões de reais por ano"),
        ("R$ 2 milhões/ano", "dois milhões de reais por ano"),
        ("3 vezes/semana ou 5x/semana", "três vezes por semana ou cinco vezes por semana"),
    ],
)
def test_what_is_written_in_another_way_sounds_the_same(text: str, same: str) -> None:
    def plain(sound: str) -> str:
        return sound.translate(str.maketrans("", "", "ˈˌ ")).replace("ɔ", "o").replace("ɛ", "e")

    assert plain(said(text)) == plain(said(same))


def test_a_name_is_said_as_the_person_chose() -> None:
    mate = SpokenName("Mate")
    assert "mˈAʧy" in said("Eu sou o Mate.", mate)
    assert said("Bebo mate.", mate) == said("Bebo mate.")  # the tea
    assert said("Oi, Zoë.", SpokenName("Zoë", "Zôi")) == said("Oi, Zôi.")
    assert said("Oi, Ana Lu.", SpokenName("Ana Lu", "Analú")) == said("Oi, Analú.")


@pytest.mark.parametrize("text", ["", "...", "😀", "()", "\n", "— –", "\u0131"])
def test_what_has_nothing_to_say_is_silent_or_harmless(text: str) -> None:
    assert set(sounds(text)) <= SYMBOLS


def test_only_sounds_that_the_voice_knows_come_out() -> None:
    text = " ".join([*SAID, *"ABCDEFGHIJKLMNOPQRSTUVWXYZ", "às vocês têm 1.234,56 R$ 7 ª"])
    unknown = set(sounds(text)) - SYMBOLS
    assert not unknown
