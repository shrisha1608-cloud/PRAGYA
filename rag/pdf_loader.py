"""
PRAGYA PDF Loader with per-span shifted-font (+29) recovery and text-quality accounting.

For PDFs with shifted CID/ArialNova glyph tables (such as the NTA High-Level
Committee Report), inspects each span in `page.get_text("dict")`:
  * Detects spans containing control characters (0x01-0x1F excl. \\n \\t \\r) or 'Þ'.
  * Decodes shifted glyphs (+29 for 1..97 excluding literal space 0x20, 'Þ' -> 'fi',
    and observed punctuation/bullet codepoints o/p/q/r/s/t/u/x).
  * Accepts a decoded span ONLY if its English-word dictionary hit rate is >= 0.80
    (against a built-in core English vocabulary + clean words from the same PDF).
  * Rejects unverified shifted spans (counting them as unreadable rather than
    emitting raw control characters).
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable, Optional, Set, Tuple

import pymupdf

PDF_DIR = Path("data/pdfs")

_CTRL_RE = re.compile(r"[\x01-\x08\x0b\x0c\x0e-\x1f\u00de]")
_WORD_RE = re.compile(r"[A-Za-z]{2,}")
_PAGE_NUM_RE = re.compile(r"^(?:\d{1,4}|[ivxlcdm]{1,10})$", re.IGNORECASE)

# Special non-shift code points observed in NTA shifted ArialNova/SymbolMT spans
_SPECIAL_SHIFT_MAP = {
    "\u00de": "fi",  # Þ ligature
    "o": "'",        # left single quote
    "p": "'",        # right single quote / apostrophe
    "q": '"',        # left double quote
    "r": '"',        # right double quote
    "s": "-",        # bullet
    "t": "-",        # en-dash
    "u": "-",        # em-dash / range dash
    "x": "-",        # SymbolMT bullet
}

# Core English vocabulary (zero external dependencies) used alongside clean doc words.
_CORE_ENGLISH_WORDS: Set[str] = {
    "a","about","above","access","according","account","across","act","action","active","actual","actually",
    "add","added","addition","additional","address","administration","administrative","admission","adopt","adopted",
    "advance","advice","affair","affairs","affect","after","again","against","age","agency","agencies","agenda",
    "agree","ahead","aid","aim","air","all","allow","allowed","almost","alone","along","already","also","alternative",
    "although","always","among","amount","an","analysis","and","annual","another","answer","any","anyone","anything",
    "apart","appeal","appear","application","apply","appoint","appointed","appointment","approach","appropriate",
    "approval","approve","approved","april","are","area","areas","around","arrange","arrangement","as","ask","aspect",
    "assess","assessment","assign","assist","assistance","associate","associated","at","attempt","attend","attention",
    "audit","august","authority","authorities","auto","automated","availability","available","average","avoid","award",
    "aware","awareness","away","back","background","balance","bank","base","based","basic","basis","be","became",
    "because","become","been","before","began","begin","beginning","behalf","behind","being","believe","below",
    "benchmark","benefit","best","better","between","beyond","big","bill","biometric","board","body","book","both",
    "bottom","box","branch","break","brief","bring","broad","budget","build","building","built","bureau","business",
    "but","by","calendar","call","called","came","campus","can","cancel","candidate","candidates","cannot","capability",
    "capacity","capital","card","care","career","carry","case","cases","category","cause","center","centers","central",
    "centre","centres","century","certain","certificate","chain","chair","chairman","chairperson","challenge","challenges",
    "chance","change","changes","channel","chapter","character","charge","charter","check","chief","child","children",
    "choice","choose","city","civil","claim","class","clear","clearly","close","closed","cloud","cluster","code",
    "collaboration","collect","collection","college","colleges","column","combination","combine","come","comes",
    "commission","commit","commitment","committee","common","communication","community","company","compare","comparison",
    "competency","competitive","complete","completed","completion","complex","compliance","component","comprehensive",
    "computer","concept","concern","concerned","conclude","conclusion","conduct","conducted","conducting","conference",
    "confidence","confidential","confirm","confirmed","conflict","connect","connection","consider","consideration",
    "considered","consist","consistent","constitution","consult","consultation","contact","contain","content","context",
    "continue","continued","continuous","contract","contribute","control","convenor","coordination","copy","core",
    "corporate","correct","cost","could","council","count","counter","country","course","court","cover","coverage",
    "create","created","creation","credit","criteria","critical","cross","current","currently","curriculum","custom",
    "cut","cyber","cycle","daily","data","database","date","day","days","deal","dealing","december","decide","decision",
    "declare","dedicate","dedicated","deep","default","define","defined","degree","delay","delegate","deliver","delivery",
    "demand","department","depend","deploy","deployment","deputy","describe","design","designed","desk","detail",
    "detailed","details","detect","detection","determine","develop","developed","development","device","did","differ",
    "difference","different","difficult","digital","direct","direction","director","directorate","disability","discipline",
    "discuss","discussion","display","dispute","distance","distinct","distribute","distribution","district","districts",
    "diverse","diversity","division","do","document","documentation","documents","does","doing","domain","domestic",
    "done","door","double","doubt","down","draft","draw","drive","drop","dual","due","duplicate","duration","during",
    "duty","each","early","earn","earth","ease","east","easy","economic","economy","edge","edit","educate","education",
    "educational","effect","effective","effectiveness","efficiency","efficient","effort","eight","either","elaborate",
    "elect","electronic","element","eligibility","eligible","eliminate","else","email","emerge","emergency","emphasis",
    "employ","employee","employees","employer","employment","empower","enable","enabled","enabling","encourage","end",
    "endeavour","endorse","energy","enforce","enforcement","engage","engagement","engine","engineer","engineering",
    "enhance","enhanced","enhancement","enrol","enrolment","enroll","enrollment","ensure","ensuring","enter","enterprise",
    "entire","entity","entrance","entry","environment","equal","equality","equipment","equity","equivalent","era","error",
    "especially","essential","establish","established","establishment","estimate","ethical","evaluate","evaluation",
    "even","event","events","ever","every","everyone","evidence","evolve","exact","exam","examination","examinations",
    "examine","example","exams","exceed","excellence","except","exception","exchange","exclude","exclusive","execute",
    "execution","executive","exempt","exercise","exist","existing","expand","expansion","expect","expected","expenditure",
    "expense","experience","expert","experts","explain","explicit","explore","export","expose","express","extend",
    "extended","extension","extensive","extent","external","extra","face","facilitate","facility","facilities","fact",
    "factor","factors","faculty","fail","failure","fair","fairness","fall","false","family","far","fast","fault",
    "favour","feature","february","federal","fee","feedback","feel","fees","fellow","female","few","field","fifth",
    "fifty","figure","file","fill","final","finance","financial","find","finding","findings","fine","finish","fire",
    "firm","first","fiscal","fit","five","fix","fixed","flag","flexibility","flexible","flow","focus","follow","followed",
    "following","food","foot","for","force","foreign","form","formal","format","formation","former","formula","forth",
    "forum","forward","found","foundation","four","fourth","frame","framework","fraud","free","freedom","frequent",
    "fresh","from","front","full","fully","function","functional","functions","fund","fundamental","funding","funds",
    "further","future","gain","gap","gaps","gate","gather","gender","general","generally","generate","generation",
    "genuine","geographic","get","girl","girls","give","given","global","go","goal","goals","goes","going","good",
    "goods","govern","governance","government","governments","grade","graduate","grant","graph","great","greater",
    "green","grievance","ground","group","groups","grow","growth","guarantee","guard","guidance","guide","guideline",
    "guidelines","had","half","hall","hand","handle","handling","happen","hard","hardware","harm","has","have","having",
    "he","head","health","hear","heart","heavy","held","help","hence","her","here","high","higher","highest","highlight",
    "highly","him","hindi","hire","his","history","hit","hold","holder","holding","home","honest","hope","host","hour",
    "hours","house","how","however","hub","human","hundred","hybrid","idea","ideal","identification","identify","identity",
    "if","illegal","image","immediate","immediately","impact","implement","implementation","implemented","implementing",
    "implication","import","importance","important","impose","improve","improved","improvement","in","incentive","incident",
    "include","included","includes","including","inclusion","inclusive","income","incorporate","increase","increased",
    "increasing","independent","index","india","indian","indicate","indicator","indicators","individual","industry",
    "inequality","inform","information","infrastructure","initial","initially","initiative","initiatives","input","inquiry",
    "inside","insight","inspect","inspection","install","instance","instant","instead","institute","institutes",
    "institution","institutional","institutions","instruction","instrument","insure","integrate","integrated","integration",
    "integrity","intelligence","intend","intended","intensive","interact","interaction","interest","interface","interim",
    "internal","international","internet","interpret","intervention","interview","into","introduce","introduced",
    "introduction","invigilator","invigilation","invest","investigate","investigation","investment","invite","involve",
    "involved","involvement","is","issue","issued","issues","it","item","items","its","itself","january","job","jobs",
    "join","joint","journal","journey","judge","judicial","july","june","junior","jurisdiction","just","justice","keep",
    "keeping","key","kind","know","knowledge","known","lab","label","labour","lack","land","language","languages","large",
    "largely","larger","largest","last","late","later","latest","launch","launched","law","laws","layer","lay","lead",
    "leader","leadership","leading","leak","leakage","learn","learner","learners","learning","least","leave","lecture",
    "led","left","legal","legislation","length","less","lesson","let","letter","level","levels","leverage","liability",
    "library","licence","license","life","light","like","likely","limit","limitation","limited","line","lines","link",
    "linkage","linked","list","listed","listen","literacy","little","live","load","local","locate","location","lock",
    "log","logic","logistics","long","longer","look","loop","loss","lot","low","lower","lowest","machine","made","mail",
    "main","mainly","maintain","maintained","maintenance","major","majority","make","making","male","malpractice",
    "manage","managed","management","manager","mandate","mandatory","manner","manual","many","map","mapping","march",
    "margin","mark","market","marking","marks","mass","master","match","material","materials","math","mathematics",
    "matter","max","maximum","may","maybe","me","mean","meaning","means","measure","measured","measurement","measures",
    "mechanism","mechanisms","media","medical","medium","meet","meeting","member","members","membership","memo","memory",
    "mention","mentioned","mentor","merit","message","meta","method","methodology","metric","metrics","micro","mid",
    "middle","might","migrate","million","min","mind","minimal","minimize","minimum","minister","ministry","minor",
    "minority","minute","minutes","mirror","miss","missing","mission","mistake","mitigate","mitigation","mix","mixed",
    "mobile","modal","modality","mode","model","models","moderate","modern","modify","module","modules","moment","money",
    "monitor","monitoring","month","monthly","months","moral","more","moreover","morning","most","mostly","mother",
    "motion","move","movement","much","multi","multiple","municipal","must","mutual","my","name","named","narrow",
    "nation","national","native","natural","nature","near","nearly","necessary","need","needed","needs","negative",
    "neither","net","network","neutral","never","new","newly","news","next","nine","no","nodal","node","noise","non",
    "none","nor","norm","normal","normalization","norms","north","not","note","noted","notes","nothing","notice",
    "notification","notify","notion","november","now","number","numbers","numeric","numerical","objective","objectives",
    "obligation","observation","observe","observed","obtain","obvious","occasion","occur","october","of","off","offer",
    "offered","office","officer","officers","official","officials","offline","often","old","on","once","one","ongoing",
    "online","only","onto","open","operate","operated","operating","operation","operational","operations","operator",
    "opinion","opportunity","opportunities","oppose","option","options","or","oral","order","ordinary","organisation",
    "organisational","organization","organizational","organize","organized","orientation","origin","original","other",
    "others","otherwise","ought","our","out","outcome","outcomes","outer","outline","output","outside","outsource",
    "outsourced","outsourcing","over","overall","overcome","oversee","oversight","overview","own","owned","owner",
    "ownership","pace","package","page","pages","paid","panel","paper","papers","para","paragraph","parallel","parameter",
    "parameters","parent","parents","parliament","part","partial","participant","participate","participation","particular",
    "particularly","parties","partner","partners","partnership","parts","party","pass","passage","passed","passing",
    "past","path","pattern","pay","payment","peak","pedagogy","peer","pen","penalty","pending","people","per","percent",
    "percentage","perception","perfect","perform","performance","performed","perhaps","period","periodic","permanent",
    "permission","permit","person","personal","personnel","perspective","phase","phases","phone","photo","physical",
    "pick","picture","piece","pilot","place","placed","placement","plan","planned","planning","plans","platform",
    "platforms","play","player","please","plus","point","points","police","policies","policy","political","pool","poor",
    "popular","population","portal","portion","position","positive","possibility","possible","post","postal","potential",
    "poverty","power","practical","practice","practices","pre","precede","precise","predict","prefer","preference",
    "preliminary","premise","preparation","prepare","prepared","prescribe","prescribed","presence","present","presentation",
    "presented","preserve","president","press","pressure","prevent","prevention","previous","previously","price","primary",
    "prime","principal","principle","principles","print","printed","printing","prior","priority","privacy","private",
    "proactive","probability","probable","problem","problems","procedural","procedure","procedures","proceed","process",
    "processed","processes","processing","procure","procurement","produce","product","production","profession","professional",
    "professor","profile","profit","program","programme","programmes","programs","progress","prohibit","project","projects",
    "prominent","promise","promote","promoted","promoting","promotion","prompt","proof","proper","properly","property",
    "proportion","proposal","propose","proposed","prospect","protect","protection","protocol","protocols","prove","provide",
    "provided","provider","providers","provides","providing","province","provision","provisions","public","publication",
    "publish","published","pupil","purchase","pure","purpose","pursue","push","put","qualification","qualified","qualify",
    "qualitative","quality","quantitative","quantity","quarter","query","question","questions","queue","quick","quickly",
    "quite","quota","quote","race","raise","raised","random","range","rank","ranking","rapid","rare","rate","rates",
    "rather","rating","ratio","rationale","raw","reach","reached","react","read","reader","readiness","reading","ready",
    "real","reality","realize","really","reason","reasonable","reasons","recall","receive","received","recent","recently",
    "recognition","recognize","recognized","recommend","recommendation","recommendations","recommended","record","recorded",
    "records","recover","recovery","recruit","recruitment","red","redress","redressal","reduce","reduced","reducing",
    "reduction","refer","reference","references","referred","reflect","reflection","reform","reforms","refresh","refuse",
    "regard","regarding","regardless","region","regional","register","registered","registration","regular","regularly",
    "regulate","regulation","regulations","regulatory","reinforce","reject","relate","related","relation","relations",
    "relationship","relative","relatively","release","released","relevance","relevant","reliability","reliable","reliance",
    "relief","rely","remain","remaining","remains","remark","remarks","remedial","remedy","remember","remote","removal",
    "remove","removed","render","renew","renewal","repair","repeat","repeated","replace","replacement","reply","report",
    "reported","reporting","reports","repository","represent","representation","representative","request","require",
    "required","requirement","requirements","requires","research","reserve","reserved","reside","resident","resilience",
    "resolution","resolve","resolved","resource","resources","respect","respective","respectively","respond","response",
    "responses","responsibility","responsibilities","responsible","rest","restore","restrict","restricted","restriction",
    "result","resulted","resulting","results","resume","retain","retention","retire","return","reveal","revenue","reverse",
    "review","reviewed","revise","revised","revision","reward","rich","right","rights","rigorous","rise","risk","risks",
    "road","roadmap","robust","role","roles","roll","rollout","room","root","roster","rotate","rotation","round","route",
    "routine","row","rule","rules","run","running","rural","safe","safeguard","safeguards","safety","said","salary",
    "sale","same","sample","sanction","sat","satisfaction","satisfactory","satisfy","save","saw","say","saying","says",
    "scale","scaling","scan","scenario","schedule","scheduled","schedules","scheme","schemes","scholar","scholarship",
    "school","schooling","schools","science","scientific","scope","score","scores","scoring","screen","screening","script",
    "scrutiny","seal","sealed","search","season","seat","seats","second","secondary","secret","secretariat","secretary",
    "section","sections","sector","sectors","secure","secured","security","see","seek","seeking","seem","seen","segment",
    "select","selected","selection","self","sell","semester","semi","senate","send","senior","sense","sensitive","sent",
    "separate","separated","september","sequence","serial","series","serious","serve","served","server","servers","service",
    "services","serving","session","sessions","set","sets","setting","settle","setup","seven","several","severe","sex",
    "shall","shape","share","shared","sharing","she","sheet","sheets","shift","shifts","short","shortage","shortfall",
    "should","show","showed","shown","shows","side","sign","signal","signature","significance","significant","significantly",
    "similar","similarly","simple","simply","simultaneous","since","single","sir","site","sites","situation","six","size",
    "skill","skilled","skills","slot","slots","slow","small","smaller","smart","smooth","so","social","society","socio",
    "software","sole","solid","solution","solutions","solve","some","someone","something","sometimes","soon","sort","sound",
    "source","sources","south","space","span","speak","special","specialist","specialized","specific","specifically",
    "specification","specify","speed","spend","spending","spent","sphere","split","sponsor","spot","spread","spring",
    "stability","stable","stack","staff","staffing","stage","stages","stakeholder","stakeholders","stand","standard",
    "standardization","standardized","standards","standing","start","started","starting","state","stated","statement",
    "states","static","station","statistical","statistics","status","statute","statutory","stay","steady","step","steps",
    "still","stock","stop","storage","store","stored","story","straight","strategic","strategies","strategy","stream",
    "streamline","street","strength","strengthen","strengthening","stress","strict","strictly","strike","string","strong",
    "strongly","structural","structure","structured","structures","struggle","student","students","studies","study",
    "sub","subject","subjects","submission","submit","submitted","subsequent","subsidy","substance","substantial",
    "substantive","substitute","succeed","success","successful","successfully","such","sudden","suffer","sufficient",
    "suggest","suggested","suggestion","suggestions","suit","suitable","sum","summarize","summary","summer","super",
    "supervise","supervision","supervisor","supplement","supplementary","supplier","supply","support","supported",
    "supporting","supports","supreme","sure","surface","surge","surplus","survey","survive","suspect","suspend",
    "sustainability","sustainable","sustain","switch","syllabus","symbol","sync","system","systematic","systemic","systems",
    "table","tables","tackle","tag","tailor","take","taken","takes","taking","talent","talk","tamper","target","targeted",
    "targets","task","tasks","tax","teach","teacher","teachers","teaching","team","teams","tech","technical","technique",
    "techniques","technological","technology","technologies","tell","temp","template","temporary","ten","tend","tender",
    "tenure","term","terminal","terminate","terms","test","tested","testing","tests","text","textbook","than","thank",
    "that","the","their","them","theme","themselves","then","theory","there","thereby","therefore","these","they","thick",
    "thin","thing","things","think","third","this","thorough","those","though","thought","thousand","threat","threats",
    "three","threshold","through","throughout","thus","ticket","tier","tight","time","timely","times","timeline","title",
    "to","today","together","token","told","tolerance","too","took","tool","tools","top","topic","total","totally","touch",
    "tough","toward","towards","town","track","tracking","trade","tradition","traditional","traffic","train","trained",
    "trainer","training","transaction","transcript","transfer","transform","transformation","transition","translate",
    "translation","transmission","transmit","transparency","transparent","transport","transportation","travel","treat",
    "treatment","tree","trend","trends","trial","tribal","trigger","trip","triple","true","truly","trust","trusted","try",
    "tuition","turn","turnover","twelve","twenty","twice","two","type","types","typical","ultimate","ultimately","unable",
    "unauthorized","unbiased","under","undergo","underline","underlying","understand","understanding","undertake",
    "undertaken","unfair","uniform","union","unique","unit","united","units","universal","university","universities",
    "unknown","unless","unlike","unlikely","unlimited","unnecessary","unprecedented","until","unusual","up","update",
    "updated","updates","upgrade","upgraded","upload","uploaded","upon","upper","urban","urge","urgent","us","usage",
    "use","used","useful","user","users","uses","using","usual","usually","utility","utilize","utilization","vacancy",
    "vacant","valid","validate","validated","validation","validity","valuable","value","values","variable","variables",
    "variance","variation","variety","various","vary","vast","vehicle","vendor","vendors","venue","venues","verbal",
    "verification","verified","verify","verifying","version","versus","vertical","very","via","viable","vice","victim",
    "video","view","views","vigilance","village","villages","violate","violation","virtual","vision","visit","visual",
    "vital","vocational","voice","void","volume","voluntary","volunteer","vote","vouch","vulnerability","vulnerabilities",
    "vulnerable","wage","wait","walk","wall","want","war","ward","warm","warn","warning","warrant","was","waste","watch",
    "water","way","ways","we","weak","weakness","wealth","web","website","week","weekly","weeks","weight","weightage",
    "welcome","welfare","well","went","were","west","what","whatever","when","whenever","where","whereas","whereby",
    "whether","which","while","white","who","whole","whom","whose","why","wide","widely","wider","widespread","width",
    "wife","will","willing","win","window","wing","winner","winter","wire","wise","wish","with","withdraw","within",
    "without","witness","woman","women","won","word","words","work","worked","worker","workers","workflow","working",
    "workload","works","workshop","world","worry","worse","worst","worth","would","wrap","write","writer","writing",
    "written","wrong","wrote","year","yearly","years","yes","yet","yield","you","young","your","youth","zero","zone",
    # Indian government / exam acronyms commonly appearing in shifted spans
    "nta","neet","cuet","jee","cbse","ugc","aicte","ncert","nep","niti","aayog","udise","iit","nit","iiit","aiims",
    "gate","net","cbt","omr","digilocker","aadhaar","swayam","diksha","parakh","pm","shri","goi","moe","dhe","nic",
    "mp","dr","hon","ble","adgp","dig","dg","sit","cbi","fir","sop","sops","sla","slas","iso","cert","api","ai","ml",
    "andhra","pradesh","bihar","gujarat","haryana","uttar","madhya","maharashtra","tamil","nadu","kerala","karnataka",
    "rajasthan","punjab","delhi","rohtak","patna","kolkata","mumbai","chennai","bengaluru","hyderabad",
}


def has_shifted_control_chars(text: str) -> bool:
    """Return True if the span contains control chars (0x01-0x1F excl. \\n\\t\\r) or 'Þ'."""
    if not text:
        return False
    return bool(_CTRL_RE.search(text))


def _decode_shift29_raw(text: str) -> str:
    """Apply the +29 glyph shift while preserving literal whitespace and known ligatures."""
    out: list[str] = []
    for ch in text:
        if ch in _SPECIAL_SHIFT_MAP:
            out.append(_SPECIAL_SHIFT_MAP[ch])
        elif ch in (" ", "\n", "\t", "\r"):
            out.append(ch)
        elif 1 <= ord(ch) <= 97:
            out.append(chr(ord(ch) + 29))
        else:
            out.append(ch)
    return "".join(out)


def _is_known_english_word(word: str, vocab: Set[str]) -> bool:
    wl = word.lower()
    if wl in vocab:
        return True
    # Common inflections and derivational suffixes
    for suf in (
        "s", "es", "ed", "ing", "ly", "al", "er", "est",
        "ment", "tion", "ation", "ity", "ness", "able", "ible", "ous", "ive",
    ):
        if len(wl) > len(suf) + 2 and wl.endswith(suf):
            stem = wl[:-len(suf)]
            if stem in vocab or (stem + "e") in vocab:
                return True
    if wl.endswith("ies") and len(wl) > 4 and (wl[:-3] + "y") in vocab:
        return True
    if wl.endswith("ied") and len(wl) > 4 and (wl[:-3] + "y") in vocab:
        return True
    return False


def try_decode_shifted_span(
    text: str,
    *,
    extra_vocab: Optional[Iterable[str]] = None,
    min_hit_rate: float = 0.80,
) -> Tuple[str, bool]:
    """
    Decode a shifted (+29) span and verify it against an English dictionary.

    Returns (decoded_text, accepted). If accepted is False, callers must NOT
    index the raw or decoded text (treat the span as unreadable).
    """
    if not text:
        return "", True

    decoded = _decode_shift29_raw(text)

    # Reject if any control characters remain after decoding
    if any(1 <= ord(c) <= 31 and c not in "\n\t\r" for c in decoded):
        return "", False

    words = _WORD_RE.findall(decoded)
    if not words:
        # Pure whitespace / numbers / punctuation (e.g. "\x03" -> " " or "\x15\x13\x15\x17" -> "2024")
        if all(32 <= ord(c) <= 126 or c in "\n\t\r" for c in decoded):
            return decoded, True
        return "", False

    vocab = _CORE_ENGLISH_WORDS if extra_vocab is None else (_CORE_ENGLISH_WORDS | set(extra_vocab))
    hits = sum(1 for w in words if _is_known_english_word(w, vocab))
    hit_rate = hits / len(words)
    if hit_rate >= min_hit_rate:
        return decoded, True
    return "", False


def _detect_printed_page(lines: list[str]) -> Optional[str]:
    """Detect a standalone printed page number at the top or bottom of a page."""
    non_empty = [ln.strip() for ln in lines if ln.strip()]
    if not non_empty:
        return None
    for candidate in (non_empty[-1], non_empty[0]):
        if _PAGE_NUM_RE.fullmatch(candidate):
            return candidate
    return None


def load_pdf(pdf_path):
    """
    Load a PDF page by page with per-span shifted-font recovery and quality metrics.
    """
    pdf_path = Path(pdf_path)
    doc = pymupdf.open(pdf_path)

    # Pass 1: collect clean English vocabulary from non-shifted spans in this PDF
    doc_vocab: Set[str] = set()
    page_raw_texts: list[str] = []
    page_dicts: list[Optional[dict]] = []
    for page in doc:
        raw_text = page.get_text("text") or ""
        page_raw_texts.append(raw_text)
        if has_shifted_control_chars(raw_text):
            pdict = page.get_text("dict")
            page_dicts.append(pdict)
            for block in pdict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    for span in line.get("spans", []):
                        stext = span.get("text", "")
                        if stext and not has_shifted_control_chars(stext):
                            for w in _WORD_RE.findall(stext):
                                doc_vocab.add(w.lower())
        else:
            page_dicts.append(None)
            for w in _WORD_RE.findall(raw_text):
                doc_vocab.add(w.lower())

    pages = []
    for page_number, (raw_text, pdict) in enumerate(zip(page_raw_texts, page_dicts), start=1):
        if pdict is None:
            clean_text = raw_text.replace("\x00", "").replace("\x08", " ").strip()
            out_lines = clean_text.splitlines()
            printed_page = _detect_printed_page(out_lines)
            pages.append({
                "source": pdf_path.name,
                "page": page_number,
                "printed_page": printed_page,
                "text": clean_text,
                "unreadable_chars": 0,
                "total_chars": len(clean_text),
                "unreadable_ratio": 0.0,
            })
            continue

        out_lines: list[str] = []
        total_chars = 0
        unreadable_chars = 0

        for block in pdict.get("blocks", []):
            if block.get("type") != 0:
                continue
            block_lines: list[str] = []
            for line in block.get("lines", []):
                line_parts: list[str] = []
                for span in line.get("spans", []):
                    raw = span.get("text", "")
                    if not raw:
                        continue
                    total_chars += len(raw)
                    if has_shifted_control_chars(raw):
                        decoded, ok = try_decode_shifted_span(raw, extra_vocab=doc_vocab)
                        if ok:
                            line_parts.append(decoded)
                        else:
                            unreadable_chars += len(raw)
                    else:
                        # Strip stray null/backspace bytes even in clean spans
                        clean = raw.replace("\x00", "").replace("\x08", " ")
                        line_parts.append(clean)
                joined_line = "".join(line_parts)
                if joined_line.strip():
                    block_lines.append(joined_line.rstrip())
            if block_lines:
                if out_lines:
                    out_lines.append("")
                out_lines.extend(block_lines)

        text = "\n".join(out_lines).strip()
        printed_page = _detect_printed_page(out_lines)
        unreadable_ratio = round(unreadable_chars / total_chars, 4) if total_chars > 0 else 0.0

        pages.append({
            "source": pdf_path.name,
            "page": page_number,
            "printed_page": printed_page,
            "text": text,
            "unreadable_chars": unreadable_chars,
            "total_chars": total_chars,
            "unreadable_ratio": unreadable_ratio,
        })

    doc.close()
    return pages


def main():
    print("=" * 60)
    print("PRAGYA PDF LOADER")
    print("=" * 60)

    pdf_files = list(PDF_DIR.glob("*.pdf"))
    if not pdf_files:
        print("\nNo PDF files found.")
        print(f"Put a PDF inside: {PDF_DIR}")
        return

    for pdf_path in pdf_files:
        print(f"\nSOURCE: {pdf_path.name}")
        print("=" * 60)
        pages = load_pdf(pdf_path)
        for item in pages[:5]:
            print(f"\nPAGE {item['page']} (printed={item['printed_page']}, unreadable={item['unreadable_ratio']:.1%})")
            print("-" * 40)
            print(item["text"][:500] if item["text"] else "[No extractable text]")
        print(f"\nTotal pages: {len(pages)}")


if __name__ == "__main__":
    main()
