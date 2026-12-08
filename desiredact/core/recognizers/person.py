"""Indian person names (PERSON).

spaCy's English NER misses many Indian names (and lower-case ones typed in chat) and, on
Hinglish, tags function words as people: "Namaste bhai", "kya haal hai", "ki kal Pune",
"Ganesh Chaturthi". Two recognizers address this, both emitting ``PERSON``:

``IndianNameRecognizer`` -- gazetteer + rules on raw text
    * title rule:   Mr / Mrs / Ms / Dr / Shri / Sri / Smt / Kumari + name   -> 0.85
                    (the first word after a title may be lower case and unknown)
    * intro rule:   "my name is", "name:", "mera naam", "myself", "call me" + any word;
                    "I am", "this is", "hi", "dear", "regards" + gazetteer name  -> 0.85
    * suffix rule:  gazetteer name + ji / garu / avare / sir / madam / bhai / here /
                    "this side" / speaking                                   -> 0.85
    * context rule: a capitalised word outside the gazetteer, not a chat / role / place /
                    brand word, after ask / remind / tell / call ("Remind Tanvika to"),
                    before an honorific ("X ji") or a postposition ("kal X ko bol dena") -> 0.85
    * gazetteer:    first name + surname (capitalised)                          -> 0.85
                    first name + surname (lower-case)                           -> 0.7
                    capitalised unambiguous first name alone                    -> 0.6
                    ambiguous first name (Kiran, Asha, Ravi) / surname alone /
                    lower-case first name alone                                 -> 0.3 (needs context)
    A candidate followed by a festival / place / institution word ("Chaturthi", "Nagar",
    "Airport") is dropped, and place names are never names.

    A capitalised name followed by a Hinglish postposition ("Neha ko", "Rao ne") also counts
    as name context (-> 0.85); for ambiguous names only ko / ne / se do ("Bharat ka GDP").

``IndianAwareSpacyRecognizer`` -- spaCy PERSON with a Hinglish-aware clean-up
    Each spaCy span is split at Hinglish function words, chat spellings, form vocabulary and
    greetings (data/chat_words.txt + stopwords.txt). A span that was mostly such words keeps
    only parts anchored by the gazetteer or a postposition; an all-lower-case part needs a
    gazetteer name *and* name context; parts that are places, acronyms ("OTP") or followed by
    a festival / institution word are dropped. See ``clean_spans``.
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
# Hinglish postpositions after a capitalised name: "Neha ko", "Sharma ne", "Ravi ka phone".
# ka/ki/ke are also plain possessives of things ("Bharat ka GDP", "Ganga ki safai"), so for
# names that are also common words only the person-directed ko/ne/se count.
_POSTPOSITION = re.compile(r"^[ \t]+(?P<pp>ko|se|ne|ka|ki|ke)\b", re.IGNORECASE)
_PERSON_POSTPOSITIONS = frozenset({"ko", "ne", "se"})
# Words that, just before a name, say it is a person: "my friend kiran", "mera dost rahul".
_RELATION_WORDS = frozenset(
    """friend dost brother bro sister sis behen bhai bhaiya didi father papa mother maa mummy
    wife husband pati patni son beta daughter beti uncle aunty aunt cousin colleague manager
    boss teacher doctor tenant landlord nominee neighbour neighbor""".split()
)
# "file name is ...", "company name: ..." are not people.
_NON_PERSON_OWNERS = frozenset(
    """file company bank branch product app domain user brand device project network wifi
    folder business shop store school college course movie song book pet dog cat model
    """.split()
)


# One-word localities: "Saraswathipuram", "Rajajinagar", "Kengeri Halli", "Secunderabad".
_PLACE_SUFFIX = re.compile(
    r"^[a-z]{3,}(?:puram|pur|nagar|abad|ganj|halli|palya|peth|wadi|garh|pura|guda|gudi|"
    r"patnam|patti|palayam|bagh|kunj|vihar|kere)$"
)

# A PERSON candidate inside an address, after the house number, is a locality or building:
# "address 160/27, Shanti Niketan, Kakkanad" -- unless a c/o-type marker or a name intro
# comes in between ("Flat 4B, c/o Ramesh Kumar").
_ADDRESS_CUE = re.compile(
    r"\b(?:address|addr|pata|deliver(?:y)?\s+to|ship\s+to|residing\s+at|resident\s+of|r/o|"
    r"located\s+at|flat(?:\s+no)?|house(?:\s+no)?|h\.?\s?no|plot(?:\s+no)?|door\s+no|"
    r"shop\s+no|ward(?:\s+no)?)\b\.?",
    re.IGNORECASE,
)
_HOUSE_NO = re.compile(r"(?<![\w/])#?\s*\d{1,5}[A-Za-z]?(?:\s*[/-]\s*\d{1,5}[A-Za-z]?)*(?![\w/])")
_ADDRESS_RESET = re.compile(
    r"\b(?:c/o|s/o|w/o|d/o|care\s+of|attn|attention|name|naam|recipient|receiver|contact)\b",
    re.IGNORECASE,
)
_SENTENCE_BREAK = re.compile(r"[\n?!]|[.]\s+(?=[A-Z][a-z])")


def _in_address(text: str, start: int) -> bool:
    """Does ``start`` come after the house number of an address in the same sentence?"""
    window = text[max(0, start - 120) : start]
    breaks = list(_SENTENCE_BREAK.finditer(window))
    if breaks:
        window = window[breaks[-1].end() :]
    cues = list(_ADDRESS_CUE.finditer(window))
    if not cues:
        return False
    rest = window[cues[-1].end() :]
    number = _HOUSE_NO.search(rest)
    if not number:
        return False
    return not _ADDRESS_RESET.search(rest[number.end() :])


# "Reach me on ...", "Ping us at ...": a capitalised word at the start of a sentence followed
# by an object pronoun or article is a verb, not a name.
_VERB_OBJECT = re.compile(
    r"^[ \t]+(?:me|us|him|her|them|it|my|our|your|his|their|the|a|an|this|that|these|those)\b",
    re.IGNORECASE,
)
_SENTENCE_START = re.compile(r"(?:^|[.!?:;\n]|\s-)\s*[\"'(]?$")


# Lone first names outside the gazetteer need one of these around a capitalised word:
#   verb before:   "ask / remind / tell / call / ping X to ...", "let X know"
#   honorific:     "X ji", "X bhai", "X sir", "X garu"
#   postposition:  "kal X ko bol dena", "X se pucho" (sentence-initial: ko / ne + a verb)
_ASK_VERB = re.compile(
    r"(?<![\w])(?:ask|asked|remind|reminded|tell|told|call|called|ping|pinged|message|"
    r"messaged|text|texted|inform|informed|cc|thank|thanked|let|introduce|meet|met|email|"
    r"mail|whatsapp)[ \t]+$",
    re.IGNORECASE,
)
_ASK_AFTER = re.compile(
    r"^(?:[ \t]*[,.!?;:)]|[ \t]*$|[ \t]+(?:to|that|about|for|if|whether|back|know|and|on|at|"
    r"tomorrow|today|now|once|later|asap|ko|se)\b)",
    re.IGNORECASE,
)
_HONORIFIC_AFTER = re.compile(
    r"^[ \t]+(?:ji|bhai|bhaiya|didi|sir|madam|garu|avare|avaru|saab|sahab|uncle|aunty|akka|"
    r"anna)\b",
    re.IGNORECASE,
)
_PP_AFTER = re.compile(r"^[ \t]+(?P<pp>ko|ne|se)\b(?P<rest>[^.!?\n]{0,40})", re.IGNORECASE)
_COMM_VERB = re.compile(
    r"^[ \t]+(?:\w+[ \t]+)?(?:bol|bolo|bolna|bola|boli|bata|batao|batana|bataya|bhej|bhejo|"
    r"bhejna|bheja|de|do|dena|diya|di|call|phone|msg|message|puch|pucho|poocho|kaha|"
    r"yaad|samjha|samjhao|mil|milo|milna)\b",
    re.IGNORECASE,
)


@dataclass
class _Tok:
    start: int
    end: int
    text: str
    lower: str
    embedded: bool
    dot: bool = False  # directly followed by "." ("K. Ramesh", "Ravi K.")

    @property
    def is_title_case(self) -> bool:
        return self.text[0].isupper() and (len(self.text) == 1 or not self.text.isupper())

    @property
    def is_initial(self) -> bool:
        # "K. Ramesh", "Ravi K"; "I" and "A" are words, and initials only with a dot ("A. Rao")
        return len(self.text) == 1 and self.text.isupper() and (self.text not in "IA" or self.dot)

    @property
    def span_end(self) -> int:
        """End offset of this token as the last word of a name: an initial keeps its dot."""
        return self.end + 1 if self.dot and self.is_initial else self.end

    @property
    def is_acronym(self) -> bool:
        return len(self.text) > 1 and self.text.isupper()


def _tokenize(text: str) -> List[_Tok]:
    out = []
    for m in _WORD.finditer(text):
        if m.group() in ("s", "S") and m.start() and text[m.start() - 1] in "'’":
            continue  # possessive: "Reddy's Laboratories" -> Reddy, Laboratories
        # chunk = surrounding non-space run; tokens inside e-mails / UPI ids / URLs are skipped
        cs = text.rfind(" ", 0, m.start()) + 1
        ce = text.find(" ", m.end())
        chunk = text[cs : ce if ce != -1 else len(text)]
        before = text[m.start() - 1] if m.start() else " "
        after = text[m.end()] if m.end() < len(text) else " "
        embedded = bool(_EMBEDDED_CHUNK.search(chunk)) or before.isdigit() or after.isdigit()
        dot = text[m.end() : m.end() + 1] == "."
        out.append(_Tok(m.start(), m.end(), m.group(), m.group().lower(), embedded, dot))
    return out


class _Lex:
    def __init__(self) -> None:
        self.first = lx.first_names()
        self.ambiguous = lx.ambiguous_names()
        self.surnames = lx.surnames()
        self.chat = lx.chat_words()
        self.stop = lx.stopwords() | self.chat | TITLES
        self.places = lx.places()
        self.festivals = lx.festivals()
        self.institutions = lx.non_name_words()
        self.localities = lx.locality_words()
        self.brands = lx.brands()

    def blocks(self, t: _Tok) -> bool:
        """Does this token, following a name, make it a festival / place / institution?"""
        return (
            t.lower in self.festivals
            or t.lower in self.localities
            or (t.lower in self.institutions and t.is_title_case)
        )

    def place(self, t: _Tok) -> bool:
        return t.lower in self.places or bool(_PLACE_SUFFIX.match(t.lower))

    def gaz(self, t: _Tok) -> bool:
        return t.lower in self.first or t.lower in self.surnames

    def excluded(self, t: _Tok) -> bool:
        return (
            t.embedded
            or t.lower in self.stop
            or t.lower in self.brands
            or (self.place(t) and not self.gaz(t))
            or (self.blocks(t) and not self.gaz(t))
        )

    def function_word(self, t: _Tok) -> bool:
        """Never part of a name: a function / chat word or a chunk of an id. Initials are not."""
        return not t.is_initial and (t.embedded or t.lower in self.stop)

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

    def _forward(self, text, toks, i, first_ok, lower_ok=False) -> Optional[Tuple[int, int]]:
        """Collect up to 4 name tokens starting at toks[i]; returns (first, last) indices.

        ``lower_ok``: after a strong intro ("my name is zaitra sridhar"), a lower-case name may
        continue with lower-case words outside the gazetteer (chat words still end it).
        """
        if i >= len(toks) or not first_ok(toks[i]):
            return None
        lex = self.lex
        all_lower = toks[i].text.islower()

        def next_ok(t: _Tok) -> bool:
            if lex.name_like(t):
                return True
            return lower_ok and all_lower and t.text.islower() and len(t.text) > 1 and not lex.excluded(t)

        j = i
        while j + 1 < len(toks) and j - i < 3:
            if not _joinable(text, toks[j], toks[j + 1]) or not next_ok(toks[j + 1]):
                break
            j += 1
        while j > i and toks[j].is_initial and not toks[j].dot:  # "Ravi K. hai" keeps "K."
            j -= 1
        if all(t.is_initial for t in toks[i : j + 1]):
            return None
        return i, j

    def _blocked(self, text, toks, j) -> bool:
        """Is the span ending at toks[j] followed by a festival / place / institution word?"""
        k = j
        for _ in range(2):
            if k + 1 >= len(toks) or not re.fullmatch(r"(?:['’]s)?[ \t]+", text[toks[k].end : toks[k + 1].start]):
                return False
            k += 1
            if self.lex.blocks(toks[k]):
                return True
        return False

    def _after_title(self, t: _Tok) -> bool:
        return t.is_initial or (not self.lex.excluded(t) and len(t.text) > 1)

    def _title_spans(self, text, toks):
        for i, t in enumerate(toks):
            if t.lower not in TITLES or t.embedded:
                continue
            if t.text.isupper() and len(t.text) <= 2:  # "MS Word", "DR" (debit) ...
                continue
            if i + 1 >= len(toks) or not re.fullmatch(r"\.?\s*", text[t.end : toks[i + 1].start]):
                continue
            # a title says a name follows, so its first word may be lower case and unknown
            # ("Shri harinakshi dasgupta"); chat / function words are still refused
            span = self._forward(text, toks, i + 1, self._after_title)
            if span:
                yield span[0], span[1], 0.85

    def _intro_spans(self, text, toks):
        starts = {t.start: k for k, t in enumerate(toks)}
        lex = self.lex

        def strong_first(t: _Tok) -> bool:
            return t.is_initial or (not lex.excluded(t) and len(t.text) > 1)  # "R. Sreeja"

        def medium_first(t: _Tok) -> bool:
            return t.is_initial or (strong_first(t) and (lex.gaz(t) or t.is_title_case))

        for m in _STRONG_INTRO.finditer(text):
            owner = (m.group("owner") or "").lower()
            if m.group("strong") and owner in _NON_PERSON_OWNERS:
                continue
            k = starts.get(m.end())
            if k is None:
                continue
            strong = bool(m.group("strong"))
            span = self._forward(text, toks, k, strong_first if strong else medium_first, lower_ok=strong)
            if span:
                yield span[0], span[1], 0.85

    def _context_spans(self, text, toks):
        """A capitalised word that is not in the gazetteer, with clear name context."""
        lex = self.lex
        for i, t in enumerate(toks):
            if not t.is_title_case or len(t.text) < 3 or lex.excluded(t) or lex.gaz(t):
                continue
            j = i  # an optional capitalised surname: "remind Tanvika Bhadra to ..."
            if (
                i + 1 < len(toks)
                and re.fullmatch(r"[ \t]+", text[t.end : toks[i + 1].start])
                and toks[i + 1].is_title_case
                and not lex.excluded(toks[i + 1])
            ):
                j = i + 1
            before = text[max(0, t.start - 30) : t.start]
            after = text[toks[j].span_end :]
            initial = bool(_SENTENCE_START.search(text[: t.start]))
            if _ASK_VERB.search(before) and _ASK_AFTER.match(after):
                yield i, j, 0.85
            elif _HONORIFIC_AFTER.match(after):
                yield i, j, 0.85
            else:
                m = _PP_AFTER.match(after)
                if m and (not initial or (m.group("pp").lower() != "se" and _COMM_VERB.match(m.group("rest")))):
                    yield i, j, 0.85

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
        after = text[toks[end_i].span_end :]
        if _WEAK_INTRO.search(before) or _POST_MARKER.match(after):
            score = 0.85
        elif all(t.is_title_case for t in names) and _postposition_context(lex, names, after):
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
        for builder in (self._title_spans, self._intro_spans, self._context_spans, self._gazetteer_spans):
            for i, j, score in builder(text, toks):
                if self._blocked(text, toks, j):
                    continue
                if builder == self._gazetteer_spans and score < 0.85 and _in_address(text, toks[i].start):
                    continue
                spans.append((toks[i].start, toks[j].span_end, score, builder.__name__.strip("_")))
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


def _postposition_context(lex: "_Lex", names: List[_Tok], after: str) -> bool:
    """Is a capitalised name followed by a Hinglish postposition ("Neha ko", "Rao ka")?"""
    m = _POSTPOSITION.match(after)
    if not m:
        return False
    if len(names) == 1 and names[0].lower in lex.ambiguous:
        return m.group("pp").lower() in _PERSON_POSTPOSITIONS
    return True


_INTRO_BEFORE = re.compile(_STRONG_INTRO.pattern + "$", re.IGNORECASE)


def _name_context(lex: "_Lex", text: str, toks: List[_Tok], first: int, last: int) -> bool:
    """Does the text around toks[first..last] say a person's name is there?

    Intro before ("my name is", "hi", "mera naam"), a title or relation word just before
    ("Smt.", "my friend", "mera dost"), or an honorific / "here" / "speaking" after.
    """
    start, end = toks[first].start, toks[last].end
    before = text[max(0, start - 40) : start]
    if _WEAK_INTRO.search(before) or _INTRO_BEFORE.search(before):
        return True
    if _POST_MARKER.match(text[end:]):
        return True
    prev = toks[max(0, first - 2) : first]
    return any(t.lower in TITLES or t.lower in _RELATION_WORDS for t in prev)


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
            for s, e in self.clean_spans(text, r.start, r.end):
                kept.append(
                    RecognizerResult(
                        r.entity_type, s, e, r.score,
                        analysis_explanation=r.analysis_explanation,
                        recognition_metadata=r.recognition_metadata,
                    )
                )
        return kept

    def clean_span(self, text: str, start: int, end: int) -> Optional[Tuple[int, int]]:
        """The first span ``clean_spans`` keeps, or None."""
        spans = self.clean_spans(text, start, end)
        return spans[0] if spans else None

    def clean_spans(self, text: str, start: int, end: int) -> List[Tuple[int, int]]:
        """Cut a spaCy PERSON span down to the parts that can be names.

        1. The span is split at function / chat words ("Rahul ko bol dena" -> "Rahul"), so
           they are trimmed from the edges and never sit inside a name.
        2. If more than half the span was function / chat words, spaCy was reading Hinglish
           as a name: a leftover part is kept only if it is anchored (a gazetteer name, or a
           capitalised word followed by a postposition: "Tanishka ko").
        3. A part written all in lower case is kept only if it is a gazetteer name *and* the
           text around it says a name is there ("my friend kiran"); chat is typed in lower
           case and spaCy guesses names from it.
        4. Parts that are places, acronyms ("OTP"), only initials, or followed by a festival /
           institution word ("Ganesh Chaturthi", "Sharma Clinic") are dropped.
        """
        lex = self.lex
        all_toks = _tokenize(text)
        index = {id(t): k for k, t in enumerate(all_toks)}
        inside = [t for t in all_toks if t.start >= start and t.end <= end]
        if not inside:
            return []
        runs: List[List[_Tok]] = [[]]
        for t in inside:
            if lex.function_word(t):
                if runs[-1]:
                    runs.append([])
            else:
                runs[-1].append(t)
        runs = [r for r in runs if r]
        mostly_function = 2 * sum(lex.function_word(t) for t in inside) > len(inside)
        out = []
        for run in runs:
            first, last = index[id(run[0])], index[id(run[-1])]
            if not self._keep_run(text, all_toks, run, first, last, mostly_function):
                continue
            out.append((run[0].start, run[-1].span_end))
        return out

    def _keep_run(self, text, all_toks, run, first, last, mostly_function) -> bool:
        lex = self.lex
        names = [t for t in run if not t.is_initial]
        if not names:
            return False
        if any(lex.blocks(t) for t in run[1:]) or (lex.blocks(run[0]) and not lex.gaz(run[0])):
            return False
        if all(lex.place(t) or t.lower in lex.brands for t in names):
            return False
        if _in_address(text, run[0].start):
            return False
        if (
            len(names) == 1
            and not lex.gaz(names[0])
            and _SENTENCE_START.search(text[: run[0].start])
            and _VERB_OBJECT.match(text[run[-1].span_end :])
        ):
            return False
        if all(t.is_acronym and not lex.gaz(t) for t in names):  # "OTP", "KYC", "EMI"
            return False
        for nxt in all_toks[last + 1 : last + 3]:
            if lex.blocks(nxt):
                return False
            if not nxt.is_title_case:
                break
        after = text[all_toks[last].span_end :]
        if mostly_function:
            anchored = any(lex.gaz(t) and t.lower not in lex.ambiguous for t in names) or (
                all(t.is_title_case for t in names) and _postposition_context(lex, names, after)
            )
            if not anchored:
                return False
        if not any(c.isupper() for t in run for c in t.text):
            return all(lex.gaz(t) for t in names) and _name_context(lex, text, all_toks, first, last)
        return True
