"""Whether the strong "e" or "o" of a Portuguese word is open ("nova", "pega") or closed ("novo", "chega").

The spelling does not tell, but the ending almost does: "-ola" is open, and only "cebola" and "tola" are not. So each
ending has its usual sound and the words that leave the rule. Endings are compared without the "s" of the plural or
the "m" of "eles levam", which do not change the vowel; the few words that do change ("jogo", "jogos") are apart.
"""

from __future__ import annotations

import re
from typing import Final

# Endings and whole words ("^" is where the word starts). The longest one that fits decides.
_OPEN: Final = """
obra obre obe oca oque oce ocha oche oça ^troço ^foco ^bloco enfoco oloco voco ^loco ^broco ^toco oda ode ^modo
^incomodo ofa ofe ofre oga ^logo ogue ogra oge oja ola ole ^solo subsolo ^colo ^polo protocolo ^dolo isolo olha ^olhe
^molhe olhe olta olte ^volto olda olde olpe olve opa ope ^copo opra ora ore oro orça ^orca ^porca orda orde ^bordo
cordo ^abordo ^transbordo orge orja orma orme ormo orna orne orre ^jorra ^forra orsa orse ^remorso orta orte ^corto
orve osa ose oza ozo oz oze osca osque ossa ^nosso ^vosso ^posso osse ^tosse osta oste ostra ostre ^mostro ota ote
^foto ^moto ^voto remoto ^devoto ^noto ^anoto ^ignoto ova ove aprovo provo renovo inovo oxe doxo doxa ^maior ^menor
^melhor ^pior ^suor ^redor arredor ^major ^mor ^iorque ^york ebe ebra ebre ^quebro ^celebro eca eco ece ^peço ^meço
peço ^peça omeça peça ropeça endereça ecta ecto ecte epta epto epte ^flecha ^brecha ^mecha eche ^mexe ^remexe ^moeda
queda ^veda ^hospeda epreda ede ^credo ^hospedo edra ^cedro efa efe efo ega egue ^pego ^nego ntrego ^carrego
^descarrego ^navego ^prego ^cego ^ego ^lego ^alego ^delego ^esfrego ^agrego egra egre ^alegro integro ege ^inveja
^brejo ela elo ^velha ^velho evangelho epe epa eque epra era ere ero ^dera ^fizera erba erbo erce erse erça ^herda
^merda ^perde ^herde ^lerdo erga ergue ergo erme ^palerma ^esperma erna erne erno erra erre erro ersa erso erta erte
erto erva erve ervo ^pesa ^preza ^despreza ^reza ^lesa ^ileso ^ilesa ese ^reze ^preze ^dez ^pesca ^pesco efresca esce
esque ^quaresma essa esso esta este esto estra estre estro ^meta ^neta ^neto bisneta bisneto ^reta ^reto ^seta ^atleta
^poeta ^profeta cicleta ^coleta ^ereta ^ereto soleta soleto pleta pleto creta creto ^discreta ireta ireto ileta ileto
^seleta ^seleto lfabeta lfabeto ^beta jeto feta feto ^interpreta ^deleta ^veta ^veto quiteta quiteto ^teto ^aleto
^dialeto ^exceto seto ^espeta eva eve ^levo ^elevo ^nexo exo exa ^chefe ^mulher ^quer qualquer ^sequer ^talher ^colher
^fizer ^tiver ^estiver ^puder ^quiser ^vier ^disser ^souber ^trouxer ^houver ^puser ^couber ^der ^mantiver ^obtiver
^refizer ^propuser ^compuser ^impuser ^dispuser ^contiver eica eico oico oica oide ^ideia mbleia lateia ^coreia ropeia
eleia olmeia disseia ^estreia lcateia topeia hebreia naceia raqueia arreia ^ateia ompeia alileia ^joia ^boia iboia
anoia ramoia araboia ^apoia ^troia ^suporto ^importo ^exporto ^transporto ^reporto ^meça ^desmeça ^dieta quieta quieto
orreta orreto ojeta injeta bjeta ele ecla ecle ol op og oc ox et ex el ^arredor ^pormenor pele ^adora ^dora ^isadora
^teodora evapora ^tora ^acesse ^atravesse ^processe ^expresse ^confesse ^regresse ^apresse ^ingresse ^estresse ^cesse
^constroem ^destroem ^moem ^roem ^corroem ^doem orce osmo osme ospe erge ogma olga olgue ^esteta ^asceta ^exegeta ete
^interpreto ^groselha ^marroco orla orle etra etro etre opse opre ^secam ^soltam ^vodca ^cervo ^cobro ^manobro ^fecha
^feche ^andrea ^apoie
"""
_CLOSED: Final = """
arroba ^loba ^boba ^sobre obro ^boca ^doce oco ^moça ^poça oço ^toda odo ^fofa ofo ofro ofra ogo ogro ojo ^hoje cebola
^tola controle olo ^bolha ^rolha escolha ^recolha ^encolha ^acolha ^colha olho ^solto ^solta envolta envolto oldo olsa
olso olvo olva olpa olfo olfe ^sopa opo opro ^choro ^coro ^soro namoro ^foro ^decoro ^força orço orco ^forca ^gorda
ordo orno orpo orra orro ^torre orso orto orva orvo raposa esposa mariposa oso ^doze ^arroz ^mosca ^rosca ^tosca osco
^fosca osso ^fosse lagosta ^crosta osto ^ostra ^gota garota marota canhota oto ovo ^mova promova remova comova chova
oxo oxa oa oe oo or eba ebo ebro ^zebra ^seca ^seco ^beco eço eça echa echo ^mexa ^mexo eda ^rede ^parede ^verde edo
^pedro ^chega ^grega aconchega ^chegue ego ^negra ^negro eja eje ejo ^estrela ^pela ^modelo cabelo ^gelo ^degelo ^pelo
^selo ^zelo ^camelo ^apelo tropelo ^novelo tornozelo cotovelo ^pesadelo ^desvelo elha elho elhe ^cepa ^cepo ^cera
^pera tempero esespero xagero ^esmero ^terça erço ^cerca erco ^perca ^perda ^esquerda ^esquerdo ermo ^enferma governo
^erro ^enterro ^desterro ^bezerro ^bezerra ^cerro ^aterro ^concerto ^conserto ^acerto ^aperto ^desacerto ^nervo
^acervo esa eso eza eze ^treze esca esco esça esço esma esmo espa espo ^condessa ^abadessa ^gesso ^avesso ^avessa
^travesso ^espesso ^espessa ^arremesso esse ^cesta ^sexta issexta ^besta ^este ^neste ^deste ^esse ^desse ^nesse
^cesto texto ^sexto ^extra ^destro ^destra eta eto ^letra ^escreva screva ^deva ^atreva ^teve steve anteve bteve
onteve eteve evo ^trevo ez er eia eio oio folha dora tora sora acordo aforo ^fore ^andressa ^boda ^converta ^inverta
^converto ^inverto enxofre ^pacheco ^morda ^torça ^contorça ^distorça ^gol ^ele ^dele ^nele aquele ^interesse
^desinteresse ^relevo ^contorno gabinete banquete sorvete foguete bilhete tapete ^cacete ^macete joguete capacete
colchete lembrete sabonete alfinete clarinete bracelete ramalhete ^piquete tamborete filete estilete falsete molinete
palacete topete ginete ^colete verbete porrete diabrete cavalete mosquete florete minarete balancete rolete corpete
torniquete ^barreto
"""
_BOTH: Final = frozenset(  # in the plural the closed "o" opens
    """jogo fogo olho ovo novo povo corpo porto aeroporto posto imposto composto disposto oposto suposto exposto
    proposto osso esforço reforço socorro tijolo miolo caroço destroço poço grosso morto torto porco forno
    renovo corvo""".split()
)
_PAST: Final = tuple(  # "tiveram", "soubesse": the past of the irregular verbs is open, "venderam" is not
    "^der fizer tiver puder quiser vier disser souber trouxer houver puser couber".split()
)
_ERAR: Final = tuple(  # "-eram" of the verbs in "-erar" is the present: "esperam", "consideram"
    """sper sider oper ^ger liber uper lter oler celer ^imper temper lider moder ^ponder rosper vener umer ener uner iner iter ifer
    ager quer glomer ^er""".split()
)
_ERIR: Final = tuple("fer inser ader suger diger inger ^ger quer".split())  # "preferem", "querem"
_FIRST_PERSON: Final = frozenset(  # "o gosto" and "o jogo" are closed, "eu gosto" and "eu jogo" are open
    """gosto jogo choro olho começo troco acordo almoço erro acerto aperto conserto esforço reforço governo namoro retorno
    torno contorno sopro dobro toco soco sufoco peso selo gelo apelo zelo desespero tempero exagero emprego apego rego
    sossego enterro interesso endereço tropeço suborno adorno encosto desgosto aposto molho rolo consolo controlo
    porto conforto aborto fecho seco refresco arremesso desprezo""".split()
)


_ENDINGS: Final = dict.fromkeys(_OPEN.split(), True) | dict.fromkeys(_CLOSED.split(), False)
_VERB: Final = re.compile(r"(?:eram|erem|ermos|essem?)$")
_MANY: Final = re.compile(r"(?:[eo]r|[eo]z)es$")


def is_open(word: str, *, first_person: bool = False) -> bool:
    """For a word whose strong vowel is an "e" or "o" with no mark, that no "m", "n" or "nh" follows."""
    word = word.replace("ll", "l").replace("tt", "t")
    if first_person and word in _FIRST_PERSON:
        return True
    known = _ENDINGS.get("^" + word)
    if known is not None:
        return known
    verb = _VERB.search(word)
    if verb:
        stem = "^" + word[: verb.start()] + "er"
        if stem.endswith(_PAST):
            return True
        if verb[0] != "esse" or not stem.endswith("sser"):
            return stem.endswith(_ERAR if verb[0] == "eram" else (*_ERAR, *_ERIR)) and verb[0] in ("eram", "erem")
    if _MANY.search(word):
        return _by_ending(word[:-2])  # "maiores" as "maior", "vezes" as "vez"
    base = word
    if word.endswith("ens"):
        base = word[:-2]  # "jovens"
    elif word.endswith(("am", "em")):
        base = word[:-1]
    elif word.endswith(("as", "es", "os")):
        base = word[:-1]
        if base in _BOTH or (base.endswith("oso") and len(base) > 3):
            return True
        if base.endswith("ese") and base != "tese":
            return False  # "franceses"
    return _by_ending(base)


def _by_ending(word: str) -> bool:
    whole = "^" + word
    return next((_ENDINGS[whole[start:]] for start in range(len(whole)) if whole[start:] in _ENDINGS), False)
