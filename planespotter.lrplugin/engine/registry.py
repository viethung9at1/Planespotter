"""The aircraft database, and which registration the texts read on an aircraft mean.

usage: registry.py AIRCRAFT.csv.gz OUT.sqlite

Builds the database that identify.py reads, from tar1090-db's aircraft.csv.gz (no header,
";" separated: hex, registration, type, flags, description, ...).

A wrong registration is much worse than none, so match() accepts only what is in the
database or found online, and leaves everything doubtful to review. A registration that is
read surely but is in neither is given with the review, without a type.
"""
import gzip
import os
import re
import sqlite3
import sys
from collections import Counter
from dataclasses import dataclass
from itertools import product

DATABASE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "models", "aircraft.sqlite")
MINIMUM_ROWS = 400_000  # fewer usable rows means a broken or cut-off download

# Thresholds, tuned on about 15 real photos shrunk to several sizes. A score (0..1) is
# that of the weakest character of the best of the readings that agree (see ocr.py).
MIN_SCORE = 0.65        # to accept a reading
LOOKALIKE_SCORE = 0.90  # to accept a reading that has look-alikes in the database
ONLINE_SCORE = 0.90     # to search online for a text that is not in the database
OTHER_SCORE = 0.50      # a registration read better than this counts at all
MIN_LENGTH = 4          # characters without dashes; shorter is never accepted
# A weak reading counts if the end of the registration is also read, as on a nose gear door.
WEAK_AGREE = 3          # variants that must agree on the weak reading
END_SCORE = 0.90        # to believe the ending
END_LENGTH = 3          # characters; a shorter ending says too little
MODEL_NUMBERS = {"800", "900", "1000"}  # painted endings that are models, besides MODEL_NAME
# A line that stays weak is read many times (see ocr.py); these readings have to agree.
CONSENSUS_COUNT = 10    # of them must be exactly the registration
CONSENSUS_SCORE = 0.70  # the best of those must score this
CONSENSUS_LEAD = 5      # times as often as any other database registration
# A registration that is not in the database is given only if its form is a usual one.
FORM_COUNT = 20         # database registrations that must share the form

# The review reasons. The summary in Lightroom counts them; HOW-TO-USE.md explains them.
NOT_FOUND = "no registration found"
UNCLEAR = "registration unclear"
SEVERAL = "several registrations"
SEVERAL_TYPES = "several types for the registration"
NOT_LISTED = "registration not in the database"
KEYWORD_UNKNOWN = "type of the keyword's registration not found"

LOOKALIKES = str.maketrans("OQIZSBG", "0012586")
JUNK = {"GND", "TWR", "SERV", "EMER"}  # ground stations listed as registrations
TYPE_CODE = re.compile(r"[A-Z0-9]{2,4}")
# Model names painted on aircraft ("A350", "787-9"), without their dashes.
MODEL_NAME = re.compile(
    r"A[23]\d0(NEO|CEO|XWB)?(\d{3,4}[A-Z]{0,2})?|A3(18|19|21)(NEO|CEO|LR|XLR)?"
    r"|B?7[0-8]7(MAX\d{0,2})?|B?7[0-8]7(\d00|8|9|10)(ER|LR|F)?"
    r"|(ERJ|EMB|CRJ|ATR|DHC|DASH|MD|DC)\d+[A-Z]{0,3}|G[4-7][05]0(ER|NEO)?")
# Texts that are worth an online search: with a dash, or one of the national forms without.
DASHED = re.compile(r"[A-Z0-9]{1,3}-[A-Z0-9]{1,5}")
UNDASHED = re.compile(r"N[1-9]\d{0,4}[A-Z]{0,2}|JA\d{3}[0-9A-Z]|HL\d{4}")
DASHES = str.maketrans({c: "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2212_"})


def normalise(registration):
    """Capitals and digits only: how registrations are compared."""
    return re.sub(r"[^A-Z0-9]", "", registration.upper())


def fold(norm):
    """The same for texts that look alike: O/Q/0, I/1, Z/2, S/5, B/8, G/6."""
    return norm.translate(LOOKALIKES)


def dash_at(text):
    """Number of characters before the dash; None without a dash."""
    return len(normalise(text.split("-")[0])) if "-" in text else None


def tidy_name(description):
    """"AIRBUS A-350-900" -> "Airbus A350-900"."""
    name = " ".join(description.split())
    name = re.sub(r"\bA-(?=\d{3})", "A", name)

    def word(match):
        text = match.group().capitalize()
        return "Mc" + text[2:].capitalize() if text.startswith("Mc") else text

    name = re.sub(r"(?<![A-Za-z0-9])[A-Z]{4,}(?![A-Za-z0-9])", word, name)
    return re.sub(r"\bDE (?=Havilland)", "De ", name)


def build(source, target, minimum=MINIMUM_ROWS):
    """Writes the database from the gzipped CSV; returns the number of usable rows."""
    rows, names = [], {}
    with gzip.open(source, "rt", encoding="utf-8", errors="replace", newline="\n") as lines:
        for line in lines:
            fields = line.rstrip("\r\n").split(";")
            if len(fields) < 5:
                continue
            registration, code = fields[1].strip().upper(), fields[2].strip().upper()
            if not TYPE_CODE.fullmatch(code):
                continue
            names.setdefault(code, Counter())[" ".join(fields[4].split())] += 1
            norm = normalise(registration)
            if norm and registration.isprintable() and registration not in JUNK:
                rows.append((norm, fold(norm), registration, code))
    if len(rows) < minimum:
        raise ValueError(f"only {len(rows)} usable rows in {source}; expected {minimum}")

    part = target + ".part"
    if os.path.exists(part):
        os.remove(part)
    database = sqlite3.connect(part)
    try:
        database.execute("CREATE TABLE aircraft (norm TEXT, fold TEXT, registration TEXT, "
                         "type TEXT, UNIQUE (registration, type))")
        database.executemany("INSERT OR IGNORE INTO aircraft VALUES (?, ?, ?, ?)", rows)
        database.execute("CREATE INDEX by_norm ON aircraft (norm)")
        database.execute("CREATE INDEX by_fold ON aircraft (fold)")
        database.execute("CREATE TABLE types (type TEXT PRIMARY KEY, name TEXT)")
        for code, counts in names.items():
            described = [name for name, _ in counts.most_common() if name]
            database.execute("INSERT INTO types VALUES (?, ?)",
                             (code, tidy_name(described[0]) if described else ""))
        database.commit()
    finally:
        database.close()
    os.replace(part, target)
    return len(rows)


class Registry:
    def __init__(self, path=DATABASE):
        if not os.path.exists(path):
            raise FileNotFoundError(f"{path} is missing; run setup.ps1")
        self.database = sqlite3.connect(path)
        self.forms = {}  # pattern: whether it is a usual form

    def close(self):
        self.database.close()

    def _rows(self, column, value):
        """{registration: set of types}"""
        found = {}
        query = f"SELECT registration, type FROM aircraft WHERE {column} = ?"
        for registration, code in self.database.execute(query, (value,)):
            found.setdefault(registration, set()).add(code)
        return found

    def exact(self, norm):
        return self._rows("norm", norm)

    def alike(self, norm):
        """Registrations that differ from `norm` only in look-alike characters."""
        return {r: t for r, t in self._rows("fold", fold(norm)).items() if normalise(r) != norm}

    def blurred(self, text):
        """Registrations with a dash that are `text`, a result of blur()."""
        folds = ["".join(p) for p in product(*(("0", "D") if c == "0" else c for c in text))]
        marks = ", ".join("?" * len(folds))
        query = f"SELECT registration FROM aircraft WHERE fold IN ({marks})"
        return {r for r, in self.database.execute(query, folds) if "-" in r}

    def usual_form(self, registration):
        """Whether FORM_COUNT registrations have the form of this one, which has a dash: the
        same text before the dash, then digits where it has digits, and its letters, or any
        letters if no digit follows the dash."""
        prefix, rest = registration.split("-", 1)
        keep = re.search(r"\d", rest)
        pattern = f"{prefix}-" + "".join("[0-9]" if c.isdigit() else c if keep else "[A-Z]"
                                         for c in rest)
        if pattern not in self.forms:  # the fixed start lets the index find them
            query = ("SELECT COUNT(*) FROM (SELECT DISTINCT registration FROM aircraft "
                     "WHERE registration GLOB ? LIMIT ?)")
            count, = self.database.execute(query, (pattern, FORM_COUNT)).fetchone()
            self.forms[pattern] = count >= FORM_COUNT
        return self.forms[pattern]

    def is_type(self, code):
        return bool(self.database.execute("SELECT 1 FROM types WHERE type = ?",
                                          (code,)).fetchone())

    def name(self, code):
        row = self.database.execute("SELECT name FROM types WHERE type = ?", (code,)).fetchone()
        return row[0] if row else ""


@dataclass(frozen=True)
class Candidate:
    text: str           # capitals, with its dash if one was read
    score: float

    @property
    def norm(self):
        return normalise(self.text)

    @property
    def dash(self):
        return dash_at(self.text)


@dataclass
class Match:
    status: str         # "found" or "review"
    registration: str = ""
    type: str = ""
    name: str = ""
    reason: str = ""


def candidate(registry, text, score):
    """The Candidate for a text that could be a registration, else None."""
    text = text.upper().translate(DASHES).strip(" .,:;'\"`*()[]{}|/\\-")
    text = re.sub(r"\s+", "", text)
    # a dash is often read as "." or "="; between digits alone it is a decimal number
    mark = re.fullmatch(r"([A-Z0-9]+)[.=]([A-Z0-9]+)", text)
    if mark and not (mark[1].isdigit() and mark[2].isdigit()):
        text = f"{mark[1]}-{mark[2]}"
    if not re.fullmatch(r"[A-Z0-9]+(-[A-Z0-9]+)?", text):
        return None
    norm = normalise(text)
    # digits alone are never accepted; "8-16740" may still be a misread B-16740
    if len(norm) < MIN_LENGTH or norm.isdigit() and "-" not in text or registry.is_type(norm):
        return None
    chinese = norm.startswith("B") and dash_at(text) == 1  # B-7378 is not a 737-8
    if MODEL_NAME.fullmatch(norm) and not chinese:
        return None
    return Candidate(text, score)


def fits(c, registration):
    """Whether the dash that was read, or its absence, allows this registration."""
    if c.dash is None:
        return not normalise(registration).isalpha()  # else "DELTA" would be D-ELTA
    return dash_at(registration) == c.dash


def allowed(c, registrations):
    return {r: t for r, t in registrations.items()
            if fits(c, r) and not normalise(r).isdigit()}


def rivals(c, registrations):
    """The look-alikes the text could also be: all of them without a dash, including
    the all-letter ones, since the dash may just have been missed."""
    return {r: t for r, t in registrations.items()
            if (c.dash is None or dash_at(r) == c.dash) and not normalise(r).isdigit()}


def blur(text):
    """fold(), with D counted as 0 too: B-12DD and B-1200."""
    return fold(normalise(text)).replace("D", "0")


def dashed(registry, text, score):
    """The Candidate for a text that could be a registration with a dash, else None."""
    c = candidate(registry, text, score)
    return c if c and c.dash is not None else None


def consensus(registry, readings):
    """The database registration that many (text, score) readings of one line agree on,
    else None."""
    counts, best = Counter(), {}
    for text, score in readings:
        c = dashed(registry, text, score)
        for registration in allowed(c, registry.exact(c.norm)) if c else ():
            counts[registration] += 1
            best[registration] = max(score, best.get(registration, 0.0))
    if not counts:
        return None
    (leader, count), *others = counts.most_common(2)
    runner_up = others[0][1] if others else 0
    if (count < CONSENSUS_COUNT or best[leader] < CONSENSUS_SCORE
            or runner_up * CONSENSUS_LEAD > count):
        return None
    texts = Counter(blur(text) for text, _ in readings)  # also those of no registration
    text = blur(leader)
    if texts[text] < max(texts.values()) or registry.blurred(text) - {leader}:
        return None
    return leader


def settle(registry, seen, more):
    """consensus() of the readings that more() makes. That takes a while, so only if one
    of the (text, score) readings `seen` could be a registration with a dash."""
    if any(dashed(registry, text, score) for text, score in seen):
        return consensus(registry, more())
    return None


def searchable(c):
    if c.norm.isdigit():
        return False
    if c.dash is None:
        return bool(UNDASHED.fullmatch(c.text))
    return bool(DASHED.fullmatch(c.text))


class _Search:
    """What one photo's texts turned up."""

    def __init__(self, registry, online):
        self.registry, self.online = registry, online
        self.hits = {}  # registration: [sure, best score, types]
        self.names = {}  # type: name given by the online search
        self.unlisted = []  # Candidates read well that name no known registration
        self.unclear = False

    def add(self, registration, types, score, sure):
        hit = self.hits.setdefault(registration, [False, 0.0, set()])
        hit[0] = hit[0] or sure
        hit[1] = max(hit[1], score)
        hit[2] |= types

    def take(self, c):
        """Looks the candidate up; True if it names a registration."""
        exact = allowed(c, self.registry.exact(c.norm))
        if exact:
            needed = LOOKALIKE_SCORE if rivals(c, self.registry.alike(c.norm)) else MIN_SCORE
            for registration, types in exact.items():
                self.add(registration, types, c.score,
                         c.score >= needed and len(exact) == 1)
            return True
        if self.online and c.score >= ONLINE_SCORE and searchable(c):
            answer = self.online.lookup(c.text)
            if answer:
                self.add(answer.registration, {answer.type}, c.score, True)
                self.names[answer.type] = answer.name
                return True
        # Look-alikes; never for a plain word, which could turn into an N-number.
        alike = {}
        if c.dash is not None or not c.norm.isalpha():
            alike = rivals(c, self.registry.alike(c.norm))
        if len(alike) == 1 and allowed(c, alike):
            (registration, types), = alike.items()
            self.add(registration, types, c.score, c.score >= MIN_SCORE)
            return True
        if alike:
            self.unclear = True
        elif c.score >= MIN_SCORE and searchable(c):  # read well, so it is another aircraft
            self.unlisted.append(c)
        return False


def _names(registry, line, score, registration):
    """Whether the line, or a word of it, is exactly this registration and no look-alike."""
    for text in [line] + line.split():
        c = candidate(registry, text, score)
        if (c and c.norm == normalise(registration)
                and set(allowed(c, registry.exact(c.norm))) == {registration}
                and not rivals(c, registry.alike(c.norm))):
            return True
    return False


def _ends(text, registration):
    """Whether the text is the end of the registration, and not a model number."""
    end = normalise(text)
    return (len(end) >= END_LENGTH and normalise(registration).endswith(end)
            and end not in MODEL_NUMBERS
            and not MODEL_NAME.fullmatch(end) and not MODEL_NAME.fullmatch("A" + end))


def confirmed(registry, readings, registration):
    """Whether a weak reading of the registration is borne out by its ending, read surely
    in another reading."""
    weak = [i for i, (line, score, *agreeing) in enumerate(readings)
            if agreeing and (agreeing[0] or 0) >= WEAK_AGREE
            and _names(registry, line, score, registration)]
    ends = [i for i, (text, score, *_) in enumerate(readings)
            if score >= END_SCORE and _ends(text, registration)]
    return any(i != j for i in weak for j in ends)


def _tag(registry, unlisted):
    """The one registration among the unlisted Candidates that is read surely and has a
    usual form; "" if there is none, or there are several."""
    sure = {}  # norm: Candidate with the best score
    for c in sorted(unlisted, key=lambda c: c.score):
        if c.dash is not None and c.score >= ONLINE_SCORE and registry.usual_form(c.text):
            sure[c.norm] = c
    return next(iter(sure.values())).text if len(sure) == 1 else ""


def type_of(registry, registration, types, online, names=None):
    """Match for a registration that is certain; `types` are those in the database,
    or the one found online, whose name is in `names`."""
    if len(types) != 1:
        answer = online.lookup(registration) if online else None
        if not answer:
            return Match("review", registration, reason=SEVERAL_TYPES if types else NOT_LISTED)
        return Match("found", registration, answer.type,
                     registry.name(answer.type) or answer.name)
    code, = types
    return Match("found", registration, code, registry.name(code) or (names or {}).get(code, ""))


def _search(registry, readings, online):
    """(the _Search of all the lines and their words, the hits that count)."""
    search = _Search(registry, online)
    for line, score, *_ in readings:
        whole = candidate(registry, line, score)
        joined = whole.norm if whole and search.take(whole) else ""
        words = line.split()
        if len(words) < 2:
            continue
        for word in words:
            c = candidate(registry, word, score)
            if c and not (c.norm in joined):  # "A888" of "VN A888" is not another one
                search.take(c)

    return search, {r: h for r, h in search.hits.items() if h[1] > OTHER_SCORE}


def _decide(registry, readings, search, found, online):
    """The one Match for what was found."""
    if len(found) > 1:
        return Match("review", reason=SEVERAL)
    doubtful = not any(sure for sure, _, _ in found.values())
    if doubtful and len(search.hits) == 1 and not search.unlisted:  # no other registration
        (registration, (_, _, types)), = search.hits.items()
        if confirmed(registry, readings, registration):
            return type_of(registry, registration, types, online, search.names)
    if not found:
        if search.hits or search.unclear:
            return Match("review", reason=UNCLEAR)
        if search.unlisted:
            return Match("review", _tag(registry, search.unlisted), reason=NOT_LISTED)
        return Match("review", reason=NOT_FOUND)
    (registration, (sure, _, types)), = found.items()
    if not sure:
        return Match("review", reason=UNCLEAR)
    return type_of(registry, registration, types, online, search.names)


def match(registry, readings, online=None):
    """Which aircraft the (text, score, ...) lines read on it show. `online` is an
    online.Online, or None for no search."""
    search, found = _search(registry, readings, online)
    return _decide(registry, readings, search, found, online)


def matches(registry, readings, online=None):
    """Like match(), as a list: several registrations on one aircraft are all taken, but
    only if every one of them is sure."""
    search, found = _search(registry, readings, online)
    if len(found) > 1 and all(sure for sure, _, _ in found.values()):
        return [type_of(registry, registration, types, online, search.names)
                for registration, (_, _, types) in found.items()]
    return [_decide(registry, readings, search, found, online)]


def known(registry, registration, online=None):
    """The type of a registration that you gave as a keyword: no score rules."""
    text = " ".join(registration.upper().translate(DASHES).split())
    norm = normalise(text)
    found = registry.exact(norm) if norm else {}
    if len(found) > 1:  # prefer the spelling you wrote
        found = {text: found[text]} if text in found else found
    if len(found) == 1:
        (official, types), = found.items()
        result = type_of(registry, official, types, online)
    else:
        answer = online.lookup(text) if online and not found else None
        if answer:
            result = Match("found", answer.registration, answer.type,
                           registry.name(answer.type) or answer.name)
        else:
            result = Match("review", reason=SEVERAL if found else KEYWORD_UNKNOWN)
    if result.reason == NOT_LISTED:
        result.reason = KEYWORD_UNKNOWN
    return result


def main(argv):
    print(f"Aircraft database: {build(argv[0], argv[1])} registrations")


if __name__ == "__main__":
    main(sys.argv[1:])
