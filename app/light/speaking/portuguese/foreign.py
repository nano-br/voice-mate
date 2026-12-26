"""Words from abroad, written the way a Brazilian says them.

An entry that starts with "/" is already in sounds. So that nobody has to write "daunlôude", the light "i" of the end
is written as it is heard.
"""

from __future__ import annotations

import re
from typing import Final

_TABLE: Final = """
array arrêi|backend béquêndi|backends béquêndis|frontend frontêndi|branch brêntchi|branches brêntches|bug bágui|bugs bágs
cache quéchi|caches quéchis|claude clódi|anthropic antrópic|haiku raicú|sonnet sóneti|code côudi|commit comíti|commits comítis
review reviú|deploy diplói|deploys diplóis|feature fítcher|features fítchers|git guíti|github guitirrábi|gitlab guitilábi
json djêizon|lint línti|linux línuks|localhost lôucaurrôusti|login loguín|logins loguíns|log lógui|logs lógs|merge mérdji
openai ôupenêiái|prompt prômpti|prompts prômptis|pull púl|request ricwésti|requests ricwéstis|query cwéri|queries cwéris
readme ridmí|server sérver|staging istêidjin|string istríng|strings istríngs|voicemate vóicimêiti|windows wíndous
whatsapp wótizápi|wifi wáifái|wi wái|fi fái|feat fíti|email /ˌimˈAʊ|emails /ˌimˈAʊs|mail /mˈAʊ|software sóftwér|softwares sóftwérs
hardware rárdwér|download daunlôudi|downloads daunlôudis|upload aplôudi|uploads aplôudis|online onláini|offline ofláini
site sáiti|sites sáitis|website wébsáiti|web wébi|link línqui|links línks|chat tcháti|chats tchátis|chatbot tchatbóti
notebook noutibúqui|notebooks noutibúquis|mouse máuzi|smartphone ismartifôni|smartphones ismartifônis|tablet tábleti
tablets tábletis|shopping xópin|show xôu|shows xôus|design /ʤˌizˈIŋ|designer dizáiner|layout leiáuti|layouts leiáutis
marketing márquetin|feedback fidibéqui|feedbacks fidibéquis|framework freimiwórqui|frameworks freimiwórquis|script iscrípti
scripts iscríptis|token tôquen|tokens tôquens|thread trédi|threads trédis|timeout taimiáuti|update apidêiti|updates apidêitis
release rilízi|releases rilízis|pipeline paipiláini|pipelines paipilánis|docker dóquer|python páiton|javascript javaiscrípti
typescript taipiscrípti|node nôudi|react riécti|bot bóti|bots bótis|app ápi|apps ápis|apple épou|iphone aifôni|ipad aipédi
google gúgou|youtube yutúbi|facebook feicibúqui|instagram instagrã|twitter twíter|netflix nétiflíks|spotify ispótifái
uber úber|amazon amazôn|microsoft maicrossófti|office ófici|excel eccéu|word wórdi|outlook autilúqui|teams tíms|zoom zúm
slack isléqui|notion nôuxon|drive dráivi|meet míti|gmail /ʤˌimˈAʊ|chatgpt tcháti gê pê tê|gemini djêminai|desktop désquitópi
laptop lépitópi|laptops lépitópis|clipboard clípibórdi|streaming istrímin|stream istrími|player plêier|podcast pódiquésti
podcasts pódiquéstis|playlist plêilísti|blog blógui|blogs blógs|post pôusti|posts pôustis|story istóri|stories istóris
like láiqui|likes láiquis|home rôumi|check tchéqui|checklist tchéquilísti|help rélpi|hub rábi|hash réxi
kit quíti|kits quítis|kernel quérnel|library láibreri|launch lântchi|lead lídi|leads lídis|light láiti|live láivi
lives láivis|loop lúpi|loops lúpis|machine machíni|manager mênadjer|mobile /mˌobˈIʊ|mode môudi|model módel|monitor monitôr
news niús|offset ófisséti|open ôupen|source sórci|parser párser|path péfi|patch pétchi|performance perfórmanci|plugin plâguin
plugins plâguins|pop pópi|preview priviú|print prínti|prints príntis|proxy próksi|ranking rânquin|refactor rifáctor
render rénder|reset risséti|rock róqui|root rúti|router ráuter|run rân|runtime rantáimi|self sélfi|setup sétápi|shell xéu
short xórti|shorts xórtis|skill isquíl|skills isquíls|slide isláidi|slides isláidis|small ismóu|snapshot isnépixóti
sprint isprínti|stack istéqui|start istárti|startup istártápi|startups istártápis|status istátus|stop istópi|store istóri
sudo súdo|support supórti|swift swífti|switch swítchi|tag tégui|tags tégs|task tésqui|tasks tésquis|template têmpleiti
templates têmpleitis|test tésti|text téksti|time táimi|timer táimer|toast tôusti|toolkit tulquíti|top tópi|touch tâtchi
trailer trêiler|user yúzer|video vídeo|videos vídeos|view viú|wake wêiqui|watch wótchi|widget wídjeti|widgets wídjetis
workflow worquiflôu|workflows worquiflôus|workspace worquispêici|worktree worquitrí|yes yés|zip zípi|audio áudio|bluetooth blutúfi
browser bráuzer|browsers bráuzers|chrome crômi|cookie cúqui|cookies cúquis|cursor cursôr|dashboard deshibórdi|default defóu
delay dilêi|demo dêmo|driver dráiver|drivers dráivers|ebook ibúqui|engine êndjin|enter ênter|esc ésqui|firefox fáirifóks
flash fléxi|flow flôu|folder fôuder|font fônti|fork fórqui|full fúl|game guêimi|games guêimis|gigabyte gigabáiti
gigabytes gigabáitis|megabyte megabáiti|megabytes megabáitis|terabyte terabáiti|terabytes terabáitis|quilobyte quilobáiti
quilobytes quilobáitis|byte báiti|bytes báitis|headset rédiséti|headsets rédisétis|hertz rértis|input ímputi|output áutiputi
jazz djéz|job djóbi|jobs djóbis|keyboard quibórdi|pixel píksel|pixels píksels|pizza pítissa|pizzas pítissas|feed fídi
coach côutchi|crush crâxi|delivery delíveri|drink drínqui|drinks drínquis|fake fêiqui|fashion féxon|fast fésti
fitness fítines|hobby róbi|hot róti|internet internéti|jeans djíns|ketchup quétchúpi|personal personóu|pet péti|pets pétis
relax riléks|selfie sélfi|skate isquêiti|smart ismárti|spoiler ispóiler|stress istrés|surf súrfi
suspense suspénsi|thriller tríler|vip vípi|voucher váutcher|weekend wiquêndi|yoga yóga|ok oquêi|okay oquêi|bye bái|baby bêibi
mister míster|miss míss|lady lêidi|new niú|york yórqui|washington wóchinton|hollywood róliúdi|disney dísnei|star istár
wars wórs|harry réri|john djón|michael máicou|james djêimis|peter píter|mary méri|charles tchárles|william wíliam
steve istívi|bill bíl|gates guêitis|elon ílon|musk másqui|tesla tésla|spacex ispêiciéks|nasa nása|wall wóu
street istríti|times táimis|cep cépi|pix píks|pin pín|led lédi|gif guífi|gifs guífis|emoji emôji
antonio antônio|mario mário|flavio flávio|claudio cláudio|fabio fábio|marcio márcio|sergio sérgio|rogerio rogério|julio júlio
lucio lúcio|silvio sílvio|otavio otávio|vinicius vinícius|patricia patrícia|julia júlia|claudia cláudia|flavia flávia
marcia márcia|cecilia cecília|leticia letícia|livia lívia|silvia sílvia|natalia natália|valeria valéria|fabricio fabrício
mauricio maurício|aurelio aurélio|emilia emília|brasilia brasília|luiza luísa|monica mônica|veronica verônica|angela ângela
debora débora|barbara bárbara|jessica jéssica|erica érica|fatima fátima|andre andré|jose josé|cesar césar|vitoria vitória
elizabeth elizabéti|beth béti|ruth rúti|edith edíti|judith judíti|thiago tiágo|thais taís|sophia sofía|raphael rafaél
main mêin|py pái|macos méqui ô ésse|mac méqui|toml tômeu|yaml iâmeu|html agá tê eme éle|css cê ésse ésse
figma fígma|tiktok tiquitóqui|linkedin línquedin|powerpoint páuerpôinti|telegram telegrã|discord discórdi|trello trélo
kubernetes cubernétis|debug dibágui|screen iscrín|screenshot iscrinxóti|screenshots iscrinxótis|front frônti|end êndi
back béqui|insight insáiti|insights insáitis|call cóu|calls cóus|meeting mítin|deadline dédilaini|budget bâdjeti
freelancer frilâncer|happy répi|hour áuer|brunch brântchi|coffee cófi|break brêiqui|hello relôu|hi rái|wow uáu|cool cúu
nice náici|sorry sóri|please plís|good gúdi|morning mórnin|night náiti|day dêi|black bléqui|friday fráidei
hm hum|hmm hum|haha rá rá|hahaha rá rá rá|hehe rê rê|hehehe rê rê rê|kkk rá rá rá|kkkk rá rá rá
"""
# Only when it is the name of somebody: "mate" is also a tea.
NAMES: Final[dict[str, str]] = {"Mate": "mêite"}
SAID: Final[dict[str, str]] = {
    # The light "i" of the end is the one of "leite".
    word: re.sub(r"(?:(?<=[bcdfghjklmnprstvxz])|(?<=[gq]u))i(?=s?$)", "e", said)
    for word, _, said in (entry.partition(" ") for entry in _TABLE.replace("\n", "|").split("|"))
    if word
}
