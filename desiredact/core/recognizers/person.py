"""Indian person names (PERSON).

spaCy's English NER misses many Indian names (and lower-case ones typed in chat) and, on
Hinglish, tags function words as people: "Namaste bhai", "kya haal hai", "ki kal Pune",
"Ganesh Chaturthi". Two recognizers address this, both emitting ``PERSON``:

``IndianNameRecognizer`` -- gazetteer + rules on raw text
    * title rule:   Mr / Mrs / Ms / Dr / Shri / Sri / Smt / Kumari + name   -> 0.85
    * intro rule:   "my name is", "name:", "mera naam", "myself", "call me" + any word;
                    "I am", "this is", "hi", "dear", "regards" + gazetteer name  -> 0.85
    * suffix rule:  gazetteer name + ji / garu / avare / sir / madam / bhai / here /
                    "this side" / speaking                                   -> 0.85
    * gazetteer:    first name + surname (capitalised)                          -> 0.85
                    first name + surname (lower-case)                           -> 0.7
                    capitalised unambiguous first name alone                    -> 0.6
                    ambiguous first name (Kiran, Asha, Ravi) / surname alone /
                    lower-case first name alone                                 -> 0.3 (needs context)
    A candidate followed by a festival / place / institution word ("Chaturthi", "Nagar",
    "Airport") is dropped, and place names are never names.

``IndianAwareSpacyRecognizer`` -- spaCy PERSON with a Hinglish-aware clean-up
    Leading/trailing Hinglish function words, greetings and honorifics are trimmed from each
    spaCy span; spans left empty, made only of places or of acronyms ("OTP"), or followed by a
    festival/institution word are dropped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple

from presidio_analyzer import AnalysisExplanation, LocalRecognizer, RecognizerResult
from presidio_analyzer.predefined_recognizers import SpacyRecognizer

from . import lexicons as lx

ENTITY = "PERSON"

TITLES = frozenset(
    "mr mrs ms miss dr shri sri shree smt kumari km prof late sh er capt col".split()
)

# Latin-script word; keeps D'Souza together but leaves the possessive 's out of "Ritvik's".
_WORD = re.compile(r"[A-Za-z]+(?:'(?!s\b)[A-Za-z]+)?")
_EMBEDDED_CHUNK = re.compile(r"[@_]|://|www\.|\.(?:com|in|org|net)\b", re.IGNORECASE)

# Intros after which any (non-stop) word is taken as a name, even lower-case: the intro
# itself says a name follows ("my name is chinmayee", "Name: ritvik", "mera naam ... hai").
# The "medium" ones (myself, call me) need a capitalised or gazetteer word: "I myself think".
_STRONG_INTRO = re.compile(
    r"(?<![\w])(?:(?P<owner>\w+)\s+)?(?:(?P<strong>name\s*(?:is|[:=\-])|name's|"
    r"(?:mera|meri|mere|apna|hamara)\s+naam(?:\s+hai)?|naam\s*(?:[:=\-]|hai))|"
    r"(?P<medium>myself|call\s+me|i\s+go\s+by))[\s,:\-]*",
    re.IGNORECASE,
)
# Intros after which only a gazetteer name is accepted.
_WEAK_INTRO = re.compile(
    r"(?<![\w])(?:i\s+am|i'm|im|this\s+is|it's|main|mai|hi+|hello|hey|dear|namaste|"
    r"regards|thanks|thank\s+you|cheers|with\s+love|meet|met|ask|tell|told)[\s,!.:\-]*$",
    re.IGNORECASE,
)
_POST_MARKER = re.compile(
    r"^[\s,]*(?:ji|garu|avare|avaru|sir|madam|ma'am|maam|bhai|bhaiya|didi|akka|saab|sahab|"
    r"here|this\s+side|speaking|bol\s+rah[aie])\b",
    re.IGNORECASE,
)
# "file name is ...", "company name: ..." are not people.
_NON_PERSON_OWNERS = frozenset(
    """file company bank branch product app domain user brand device project network wifi
    folder business shop store school college course movie song book pet dog cat model
    """.split()
)


@dataclass
class _Tok:
    start: int
    end: int
    text: str
    lower: str
    embedded: bool

    @property
    def is_title_case(self) -> bool:
        return self.text[0].isupper() and (len(self.text) == 1 or not self.text.isupper())

    @property
    def is_initial(self) -> bool:
        # "K. Ramesh", "Ravi K"; "I" and "A" are words, not initials
        return len(self.text) == 1 and self.text.isupper() and self.text not in "IA"

    @property
    def is_acronym(self) -> bool:
        return len(self.text) > 1 and self.text.isupper()


def _tokenize(text: str) -> List[_Tok]:
    out = []
    for m in _WORD.finditer(text):
        # chunk = surrounding non-space run; tokens inside e-mails / UPI ids / URLs are skipped
        cs = text.rfind(" ", 0, m.start()) + 1
        ce = text.find(" ", m.end())
        chunk = text[cs : ce if ce != -1 else len(text)]
        before = text[m.start() - 1] if m.start() else " "
        after = text[m.end()] if m.end() < len(text) else " "
        embedded = bool(_EMBEDDED_CHUNK.search(chunk)) or before.isdigit() or after.isdigit()
        out.append(_Tok(m.start(), m.end(), m.group(), m.group().lower(), embedded))
    return out


class _Lex:
    def __init__(self) -> None:
        self.first = lx.first_names()
        self.ambiguous = lx.ambiguous_names()
        self.surnames = lx.surnames()
        self.stop = lx.stopwords() | TITLES
        self.places = lx.places()
        self.festivals = lx.festivals()
        self.institutions = lx.non_name_words()

    def blocks(self, t: _Tok) -> bool:
        """Does this token, following a name, make it a festival / place / institution?"""
        return t.lower in self.festivals or (t.lower in self.institutions and t.is_title_case)

    def gaz(self, t: _Tok) -> bool:
        return t.lower in self.first or t.lower in self.surnames

    def excluded(self, t: _Tok) -> bool:
        return t.embedded or t.lower in self.stop or t.lower in self.places or self.blocks(t)

    def name_like(self, t: _Tok) -> bool:
        """Can this token continue a name span?"""
        if t.is_initial and not t.embedded:
            return True
        if self.excluded(t):
            return False
        return self.gaz(t) or t.is_title_case


def _joinable(text: str, a: _Tok, b: _Tok) -> bool:
    gap = text[a.end : b.start]
    if a.is_initial:
        return re.fullmatch(r"\.?\s*", gap) is not None
    return re.fullmatch(r"[ \t]+", gap) is not None


class IndianNameRecognizer(LocalRecognizer):
    """Gazetteer- and rule-based detection of Indian person names."""

    CONTEXT = [
        "name", "naam", "friend", "dost", "brother", "sister", "father", "mother", "wife",
        "husband", "son", "daughter", "uncle", "aunty", "aunt", "cousin", "colleague",
        "manager", "boss", "teacher", "doctor", "patient", "tenant", "landlord", "nominee",
        "beneficiary", "applicant", "employee", "customer", "contact", "call", "meet", "met",
        "told", "asked", "said", "dear", "hi", "hello", "regards", "mr", "mrs", "sir",
        "madam", "ji", "bhai", "didi",
    ]

    def __init__(
        self,
        supported_language: str = "en",
        supported_entity: str = ENTITY,
        context: Optional[List[str]] = None,
        name: Optional[str] = None,
    ) -> None:
        super().__init__(
            supported_entities=[supported_entity],
            supported_language=supported_language,
            context=context or self.CONTEXT,
            name=name or "IndianNameRecognizer",
        )

    def load(self) -> None:
        self.lex = _Lex()

    # -- span builders ------------------------------------------------------------------

    def _forward(self, text, toks, i, first_ok) -> Optional[Tuple[int, int]]:
        """Collect up to 4 name tokens starting at toks[i]; returns (first, last) indices."""
        if i >= len(toks) or not first_ok(toks[i]):
            return None
        j = i
        while j + 1 < len(toks) and j - i < 3:
            if not _joinable(text, toks[j], toks[j + 1]) or not self.lex.name_like(toks[j + 1]):
                break
            j += 1
        while j > i and toks[j].is_initial:  # no trailing initials
            j -= 1
        if all(t.is_initial for t in toks[i : j + 1]):
            return None
        return i, j

    def _blocked(self, text, toks, j) -> bool:
        """Is the span ending at toks[j] followed by a festival / place / institution word?"""
        k = j
        for _ in range(2):
            if k + 1 >= len(toks) or not re.fullmatch(r"[ \t]+", text[toks[k].end : toks[k + 1].start]):
                return False
            k += 1
            if self.lex.blocks(toks[k]):
                return True
        return False

    def _title_spans(self, text, toks):
        for i, t in enumerate(toks):
            if t.lower not in TITLES or t.embedded:
                continue
            if t.text.isupper() and len(t.text) <= 2:  # "MS Word", "DR" (debit) ...
                continue
            if i + 1 >= len(toks) or not re.fullmatch(r"\.?\s*", text[t.end : toks[i + 1].start]):
                continue
            span = self._forward(text, toks, i + 1, self.lex.name_like)
            if span:
                yield span[0], span[1], 0.85

    def _intro_spans(self, text, toks):
        starts = {t.start: k for k, t in enumerate(toks)}
        lex = self.lex

        def strong_first(t: _Tok) -> bool:
            return not lex.excluded(t) and len(t.text) > 1

        def medium_first(t: _Tok) -> bool:
            return strong_first(t) and (lex.gaz(t) or t.is_title_case)

        for m in _STRONG_INTRO.finditer(text):
            owner = (m.group("owner") or "").lower()
            if m.group("strong") and owner in _NON_PERSON_OWNERS:
                continue
            k = starts.get(m.end())
            if k is None:
                continue
            first_ok = strong_first if m.group("strong") else medium_first
            span = self._forward(text, toks, k, first_ok)
            if span:
                yield span[0], span[1], 0.85

    def _gazetteer_spans(self, text, toks):
        lex = self.lex
        i, n = 0, len(toks)
        while i < n:
            if not lex.name_like(toks[i]):
                i += 1
                continue
            j = i  # maximal run of joinable name-like tokens
            while j + 1 < n and _joinable(text, toks[j], toks[j + 1]) and lex.name_like(toks[j + 1]):
                j += 1
            run = toks[i : j + 1]
            gaz = [k for k, t in enumerate(run) if lex.gaz(t)]
            if gaz:
                yield from self._score_run(text, toks, i, run, gaz)
            i = j + 1

    def _score_run(self, text, toks, offset, run, gaz):
        lex = self.lex
        s, e = gaz[0], gaz[-1]
        first_tok = run[s]
        if s > 0 and run[s - 1].is_initial:
            while s > 0 and run[s - 1].is_initial:
                s -= 1
        elif s > 0 and first_tok.lower not in lex.first and run[s - 1].is_title_case:
            s -= 1  # unknown first name + known surname: "Chinmayee Gowda"
        if e + 1 < len(run) and run[e].lower in lex.first and (
            run[e + 1].is_title_case or run[e + 1].is_initial
        ):
            e += 1  # known first name + unknown surname / trailing initial: "Ravi K"
        span = run[s : e + 1][:4]
        e = s + len(span) - 1
        names = [t for t in span if not t.is_initial]
        if not names:
            return
        has_initial = len(names) < len(span)
        if len(names) >= 2:
            score = 0.85 if all(t.is_title_case or t.text.isupper() for t in names) else 0.7
        else:
            t = names[0]
            known_first = t.lower in lex.first and t.lower not in lex.ambiguous
            if has_initial and t.is_title_case:
                score = 0.85
            elif known_first and t.is_title_case:
                score = 0.6
            elif t.is_title_case or known_first:
                score = 0.3
            else:
                return
        start_i, end_i = offset + s, offset + e
        before = text[max(0, toks[start_i].start - 40) : toks[start_i].start]
        if _WEAK_INTRO.search(before) or _POST_MARKER.match(text[toks[end_i].end :]):
            score = 0.85
        yield start_i, end_i, score

    # -- Presidio API ---------------------------------------------------------------------

    def analyze(self, text, entities, nlp_artifacts=None) -> List[RecognizerResult]:
        if entities and ENTITY not in entities:
            return []
        if not hasattr(self, "lex"):
            self.load()
        toks = _tokenize(text)
        spans = []
        for builder in (self._title_spans, self._intro_spans, self._gazetteer_spans):
            for i, j, score in builder(text, toks):
                if self._blocked(text, toks, j):
                    continue
                spans.append((toks[i].start, toks[j].end, score, builder.__name__.strip("_")))
        return [self._result(*s) for s in _merge(spans)]

    def _result(self, start, end, score, rule) -> RecognizerResult:
        expl = AnalysisExplanation(
            recognizer=self.name,
            original_score=score,
            pattern_name=rule,
            textual_explanation=f"Indian name rule `{rule}`",
        )
        return RecognizerResult(
            ENTITY, start, end, score,
            analysis_explanation=expl,
            recognition_metadata={
                RecognizerResult.RECOGNIZER_NAME_KEY: self.name,
                RecognizerResult.RECOGNIZER_IDENTIFIER_KEY: self.id,
            },
        )


def _merge(spans):
    """Union overlapping spans, keeping the highest score and the rule that produced it."""
    out: List[list] = []
    for s, e, score, rule in sorted(spans):
        if out and s < out[-1][1]:
            last = out[-1]
            last[1] = max(last[1], e)
            if score > last[2]:
                last[2], last[3] = score, rule
        else:
            out.append([s, e, score, rule])
    return [tuple(x) for x in out]


class IndianAwareSpacyRecognizer(SpacyRecognizer):
    """spaCy PERSON, cleaned of Hinglish function words, greetings, places and festivals."""

    ENTITIES = [ENTITY]

    def __init__(self, supported_language: str = "en", name: Optional[str] = None, **kwargs):
        super().__init__(
            supported_language=supported_language,
            supported_entities=[ENTITY],
            name=name or "IndianAwareSpacyRecognizer",
            **kwargs,
        )
        self.lex = _Lex()

    def analyze(self, text, entities, nlp_artifacts=None) -> List[RecognizerResult]:
        results = super().analyze(text, entities, nlp_artifacts)
        kept = []
        for r in results:
            cleaned = self.clean_span(text, r.start, r.end)
            if cleaned:
                r.start, r.end = cleaned
                kept.append(r)
        return kept

    def clean_span(self, text: str, start: int, end: int) -> Optional[Tuple[int, int]]:
        lex = self.lex
        all_toks = _tokenize(text)
        inside = [t for t in all_toks if t.start >= start and t.end <= end]
        while inside and (inside[0].lower in lex.stop or inside[0].embedded):
            inside.pop(0)
        while inside and (inside[-1].lower in lex.stop or inside[-1].embedded):
            inside.pop()
        if not inside:
            return None
        if any(lex.blocks(t) or t.embedded for t in inside[1:]) or lex.blocks(inside[0]):
            return None
        if all(t.lower in lex.places for t in inside):
            return None
        if all(t.is_acronym and not lex.gaz(t) for t in inside):  # "OTP", "KYC", "EMI"
            return None
        last = all_toks.index(inside[-1])
        for nxt in all_toks[last + 1 : last + 3]:
            if lex.blocks(nxt):
                return None
            if not nxt.is_title_case:
                break
        return inside[0].start, inside[-1].end
