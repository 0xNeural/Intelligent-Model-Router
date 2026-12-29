"""Task Classifier: deterministic rules (IT + EN), no model call, no tokens."""
import re

# (regex, reason). The highest matching level wins, then modifiers apply.
SIGNALS = {
    4: [
        (r"race condition|deadlock|heisenbug|memory leak|perdita di memoria", "elusive bug"),
        (r"(?:ogni tanto|a volte|occasional\w*|random\w*|casualmente|saltuariamente|sometimes|once in a while)\b.{0,80}(?:fail\w*|fall\w+|crash\w*|perd\w+|lose\w*|sbagliat\w+|wrong|stess\w+|same|duplic\w+|blocc\w+|hang\w*|non |capire|why)|fail\w* (?:random|sporadic|occasional)\w*|fallisc\w+ (?:ogni tanto|a volte|a caso)", "hard to reproduce"),
        (r"intermitten\w*|flaky|non (?:si )?riproduc\w+|(?:can'?t|cannot|hard to|difficil\w+ da) r[ei]produ\w+|solo in produzione|only in production|sporadic\w*|a volte fallisce", "hard to reproduce"),
        (r"multi[- ]?agent\w*|(?:several|multiple|autonomous|più|autonomi) (?:\w+ )?agent\w*|agent\w* autonom\w+|sistem\w+ distribuit\w+|distributed system|consensus|event sourcing", "distributed / multi-agent"),
        (r"(?:critical|critic\w+)\W+(?:\w+\W+){0,2}archite\w+|archite\w+\W+(?:\w+\W+){0,2}critic\w+|trade-?offs?\b.*archite\w+|archite\w+.*trade-?offs?", "critical architecture"),
    ],
    3: [
        (r"archite(?:ct|tt)ur\w*|system design|microserv\w+", "architecture"),
        (r"\bdebug\w*|stack ?trace|traceback|segfault|root cause|causa (?:del|principale)|(?:capi\w+|scopri\w*|trova\w*|find out|figure out|understand)\W+(?:\w+\W+){0,3}(?:perché|why|motivo|causa|cause|reason)|(?:app|server|build|deploy|processo|process|service|servizio)\W+(?:\w+\W+){0,2}(?:crash\w*|fallisc\w+|fails?|si blocca|hangs?)|indaga\w*|investigat\w+|perché (?:fallisc\w+|non funziona)|why (?:does|is|do) .*(?:fail|crash|break)\w*", "debugging"),
        (r"oauth|webhook|integr\w+\W+(?:\w+\W+){0,4}(?:api|sdk|stripe|paypal)|(?:api|third[- ]party|terze parti) integr\w+|(?:sync\w*|sincronizz\w+|connect\w*|colleg\w+|connett\w+|import\w*)\W+(?:\w+\W+){0,6}api", "API integration"),
        (r"database|\bschema\b|\bsql\b|postgres\w*|mysql|mongo\w*|migrazion\w+|\bmigrat\w+|query (?:lent\w+|optimi\w+)|\btransa(?:ction|zion)\w*", "database"),
        (r"securit\w+|sicurezza|vulnerab\w+|injection|\bxss\b|\bcsrf\b|autenticazion\w+|authenticat\w+|authoriz\w+|autorizzazion\w+|\bpermess\w+|permissions?\b|\bruoli\b|access control|row level security|\brls\b|crittograf\w+|encrypt\w+|\bjwt\b", "security"),
        (r"concurren\w+|concorren\w+|thread[- ]?safe\w*|performance|prestazion\w+|ottimizz\w+|optimi[sz]\w+|scalab\w+|\blent\w+|\bslow\w*|timeout", "structural optimisation"),
        (r"(?:refactor\w*|riscriv\w+|rewrite|ristruttur\w+|convert\w*|port|migra\w+)\W+(?:\w+\W+){0,4}(?:entire|whole|intero|tutt\w+|complet\w+|esteso|progetto|codebase|modul\w+)", "extensive refactor"),
    ],
    2: [
        (r"\b(?:crea\w*|aggiung\w+|implement\w*|svilupp\w+|create|add|build|write|scrivi)\b", "new code"),
        (r"\b(?:component\w*|funzion\w+|function\w*|method\w*|metodo|class\w*|endpoint|hook|form|pagina|page|test\w*|ui|ux|layout|responsive)\b", "component / function"),
        (r"\b(?:refactor\w*|modific\w+|aggiorn\w+|updat\w+|chang\w+|fix\w*|corregg\w+|correct\w*|sistem\w+|bug)\b", "change existing code"),
    ],
    1: [
        (r"\b(?:typo|refus\w+|errore di battitura|ortografi\w+|spelling|grammat?ic\w+)\b", "typo"),
        (r"\b(?:colou?r\w*|colore|padding|margin\w*|font(?:-size)?|border(?:-radius)?|bordo|spaziatura)\b", "small CSS"),
        (r"(?:aggiung\w+|add) (?:un |a )?comment\w*|\b(?:sostitui\w+|replace)\b.{0,60}['\"«“].+['\"»”]|\b(?:traduc\w+|translate)\b|numero di telefono|phone number|\bemail address\b|indirizzo|orari\w*|sottotitolo|subtitle|frase|sentence|paragra\w+|\bparola\b|\bword\b", "content edit"),
        (r"\b(?:testo|text|wording|label|etichett\w+|titolo|title|copy|copyright|readme|changelog|comment\w*|placeholder|link)\b", "text / content"),
        (r"\b(?:rinomin\w+|rename|bump|version(?:e)?|one[- ]line\w*|single line|(?:una|singola) riga|costante|constant|import)\b", "one-line edit"),
        (r"\b(?:spiega\w*|explain|cos'?è|what is|what (?:does|do)\b|cosa fa|elenca|list|mostra|show)\b", "short explanation"),
    ],
}
SMALL = {"typo", "small CSS", "text / content", "content edit", "one-line edit"}
HARD_VERB = re.compile(r"\b(?:debug\w*|migra\w+|implement\w*|svilupp\w+|integra\w+|refactor\w*|crash\w*|progett\w+|design|vulnerab\w+|ottimizz\w+|optimi[sz]\w+)\b", re.I)
STILL_BROKEN = re.compile(r"(?:still|ancora|continua\w* a|keeps?) (?:\w+ ){0,2}(?:fail\w*|broken|fall\w+|non funziona|crash\w*|dà errore)|non funziona ancora", re.I)
PRECISION = re.compile(r"\b(?:payments?|pagament\w+|billing|fattur\w+|produzione|production|gdpr|critical|critic[oai])\b", re.I)
FILES = re.compile(r"(?<![\w/])[\w./-]*\w\.(?:[jt]sx?|py|go|rs|java|kt|rb|php|cs?|cpp|h|css|scss|html|vue|svelte|sql|json|ya?ml|toml|md|sh)\b")
CHAT = re.compile(r"^\s*(?:ok(?:ay)?|s[iì]|yes|no|grazie|thanks?|thank you|perfetto|bene|procedi|continua|vai|go(?: ahead)?|continue|proceed|fatto|done)\b[\s\W]*(?:\w+[\s\W]*){0,3}$", re.I)
QUESTION = re.compile(r"^\s*(?:cosa|cos'?è|come|perché|quale?|quali|quando|dove|chi|spiega\w*|what|how|why|which|when|where|who|explain|is|are|does|do|can|should)\b", re.I)
FORCE = re.compile(r"(?<!\w)imr:([1-4]|off)\b", re.I)


def classify(text, extra=None):
    """Return {level, reasons, question, confidence}, or None when there is nothing to route."""
    text = (text or "").strip()
    forced = FORCE.search(text)
    if forced:
        if forced.group(1).lower() == "off":
            return None
        return _result(int(forced.group(1)), ["forced by user"], False, "high")
    if len(text) < 8 or CHAT.match(text):
        return None

    hits = {lvl: [r for rx, r in rules if re.search(rx, text, re.I)] for lvl, rules in SIGNALS.items()}
    for lvl, words in (extra or {}).items():
        hits[int(lvl)] += [f"keyword {w}" for w in words if w.lower() in text.lower()]

    files = len(set(FILES.findall(text)))
    level = next((l for l in (4, 3, 2, 1) if hits[l]), 2)
    reasons = list(hits[level]) or ["no clear signal"]

    # "Fix a typo in the database docs" is about a typo, not about a database.
    small = [r for r in hits[1] if r in SMALL]
    if small and level in (2, 3) and len(text) < 200 and files <= 2 and not HARD_VERB.search(text):
        structural = {"component / function", "new code"} <= set(hits[2])
        if not structural or "content edit" in small:
            level, reasons = 1, small
    if STILL_BROKEN.search(text) and level < 3:
        level, reasons = 3, ["repeated failure"]
    if level == 2 and PRECISION.search(text):
        level, reasons = 3, reasons + ["high precision"]
    if files >= 4 and level < 3:
        level, reasons = level + 1, reasons + [f"{files} files"]
    if len(text) > 1500 and level == 1:
        level, reasons = 2, reasons + ["long request"]

    if level == 2 and QUESTION.match(text) and hits[1] and len(text) < 120 and not PRECISION.search(text):
        level, reasons = 1, hits[1]
    # Generic verbs such as "add" or "fix" prove little: level 2 is where the rules are weak.
    confidence = "low" if level == 2 else "high"
    question = bool(QUESTION.match(text)) or text.endswith("?")
    return _result(level, reasons, question and files == 0, confidence)


def _result(level, reasons, question, confidence):
    return {"level": level, "reasons": reasons[:3], "question": question, "confidence": confidence}
