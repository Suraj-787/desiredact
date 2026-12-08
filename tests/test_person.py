"""Indian PERSON names: gazetteer + rules, and the Hinglish-aware spaCy clean-up.

Names are common Indian names used as synthetic examples, not real people's data.
"""

import pytest

from desiredact.core.recognizers import IndianNameRecognizer

from .conftest import spans

ENTITY = "PERSON"


@pytest.fixture(scope="module")
def rec():
    r = IndianNameRecognizer()
    r.load()
    return r


def names(rec, text):
    return [s for s, _ in spans(rec, text, ENTITY)]


# --- rules (recognizer level, no spaCy) ---------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        # title rule
        ("Mr. Venkatesh Iyer will call", ["Venkatesh Iyer"]),
        ("Smt. Lakshmi Devi, w/o Shri Ramesh Kumar", ["Lakshmi Devi", "Ramesh Kumar"]),
        ("Dr Chinmay Hegde", ["Chinmay Hegde"]),
        ("Kumari Spoorthi", ["Spoorthi"]),
        ("mr sharma", ["sharma"]),  # lower-case, gazetteer surname
        ("Shri K. Ramesh", ["K. Ramesh"]),  # initial
        ("Shri tanishka mehta ke naam pe", ["tanishka mehta"]),  # lower case after a title
        ("Smt. tanishka devi", ["tanishka devi"]),
        # intro rule
        ("my name is ritvik sharma, please help", ["ritvik sharma"]),
        ("My name is Tanishka Bhadra", ["Tanishka Bhadra"]),  # not in the gazetteer
        ("name: chinmayee", ["chinmayee"]),
        ("mera naam Aarav hai", ["Aarav"]),
        ("Myself Prajwal Gowda from Hassan", ["Prajwal Gowda"]),
        ("I am Kiran", ["Kiran"]),  # ambiguous name + weak intro
        ("Hi Asha, how are you?", ["Asha"]),
        ("Regards, Ravi", ["Ravi"]),
        # suffix rule
        ("Sharma ji ne bola", ["Sharma"]),
        ("Ravi sir will join", ["Ravi"]),
        ("Ritvik here, call me back", ["Ritvik"]),
        ("Suresh this side from accounts", ["Suresh"]),
        ("Rao garu called", ["Rao"]),
        # gazetteer
        ("Ritvik Sharma sent the file", ["Ritvik Sharma"]),
        ("ask priya sharma", ["priya sharma"]),
        ("Neha will review it", ["Neha"]),
        ("Chinmayee Gowda and Mohammed Irfan", ["Chinmayee Gowda", "Mohammed Irfan"]),
        ("Ravi K is on leave", ["Ravi K"]),
        ("Ritvik's laptop", ["Ritvik"]),  # possessive
        ("Joseph D'Souza", ["Joseph D'Souza"]),
    ],
)
def test_positive(rec, text, expected):
    assert names(rec, text) == expected


@pytest.mark.parametrize(
    "text, score",
    [
        ("Mr. Venkatesh Iyer", 0.85),
        ("Ritvik Sharma", 0.85),
        ("priya sharma", 0.7),
        ("Neha said so", 0.6),
        ("Kiran said so", 0.3),  # ambiguous alone: needs context
        ("Patel said so", 0.3),  # surname alone
        ("neha said so", 0.3),  # lower-case first name alone
    ],
)
def test_scores(rec, text, score):
    (result,) = spans(rec, text, ENTITY)
    assert result[1] == pytest.approx(score)


@pytest.mark.parametrize(
    "text",
    [
        "Ganesh Chaturthi holidays",  # festival
        "Durga puja pandal",
        "Raksha Bandhan ki chhutti",
        "Gandhi Jayanti is a holiday",
        "Office in Anna Nagar",  # place
        "Land at Indira Gandhi International Airport",
        "Sharma Clinic opens at 9",
        "Sri Lanka trip",  # title + place
        "Booked a flight from Delhi to Chennai",
        "my file name is report",  # 'file name', not a person's name
        "I am happy with it",  # weak intro needs a gazetteer name
        "I myself think so",
        "this is good",
        "MS Word document",
        "sunny day in pune",  # lower-case ambiguous
        "8gb ram",
    ],
)
def test_not_a_name(rec, text):
    assert names(rec, text) == []


@pytest.mark.parametrize(
    "text",
    [
        "Mr. and Mrs. are titles",  # title with no name
        "Mr. kal aayenge",  # title followed by a chat word
        "my name is not important",  # intro followed by a stop word
        "Name: -",
        "contact ritvik123 on discord",  # glued to digits
        "RITVIKSHARMA",  # no word boundary
        "Ritvikk Sharmaa",  # misspelled: not in gazetteer, no rule fires
    ],
)
def test_near_miss(rec, text):
    assert names(rec, text) == []


def test_lowercase_institution_word_does_not_block(rec):
    assert names(rec, "Priya cross-checked it") == ["Priya"]


@pytest.mark.parametrize(
    "text",
    [
        "pay ritvik@okhdfcbank",
        "mail priya.sharma@gmail.com",
        "login as ritvik_sharma",
        "see https://www.ritvik.in",
    ],
)
def test_no_names_inside_ids(rec, text):
    assert names(rec, text) == []


# --- engine level: context, spaCy clean-up --------------------------------------------

def test_ambiguous_name_with_context(found):
    assert found("my friend Kiran is coming", ENTITY) == ["Kiran"]


@pytest.mark.parametrize(
    "text",
    [
        "Namaste bhai, kya haal hai? Kal milte hai Indiranagar mein",
        "ki kal Pune jaana hai",
        "Ganesh Chaturthi holidays in Mumbai",
        "Happy Diwali to everyone",
    ],
)
def test_spacy_hinglish_false_positives_removed(found, text):
    assert found(text, ENTITY) == []


def test_spacy_span_trimmed(found):
    assert found("Sharma ji ne bola ki kal Pune jaana hai", ENTITY) == ["Sharma"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Hi, I am Chinmayee Gowda from Mysuru", ["Chinmayee Gowda"]),
        ("Smt. Lakshmi Devi, w/o Shri Ramesh Kumar", ["Lakshmi Devi", "Ramesh Kumar"]),
        ("Please ask Venkatesh Iyer to send the file", ["Venkatesh Iyer"]),
        ("my name is ritvik sharma", ["ritvik sharma"]),
    ],
)
def test_engine_positive(found, text, expected):
    assert found(text, ENTITY) == expected


# --- Hinglish chat words (spaCy clean-up) -------------------------------------------------
# All sentences below are invented; none is copied from an evaluation set.

from desiredact.core.recognizers import IndianAwareSpacyRecognizer, lexicons  # noqa: E402


@pytest.fixture(scope="module")
def cleaner():
    return IndianAwareSpacyRecognizer()


def cleaned(cleaner, text, start=0, end=None):
    end = len(text) if end is None else end
    return [text[s:e] for s, e in cleaner.clean_spans(text, start, end)]


def test_chat_words_do_not_collide_with_gazetteer():
    chat = lexicons.chat_words()
    assert len(chat) > 500  # a broad list, not a handful of examples
    assert not chat & lexicons.first_names()
    assert not chat & lexicons.surnames()


@pytest.mark.parametrize(
    "span, expected",
    [
        ("form bhar diya tha fir bhi error aa rha h", []),  # all function / chat words
        ("kya karu", []),
        ("wala num", []),
        ("Bhejna hai", []),  # capitalised at the start of a sentence: still a verb
        ("naam galat chhapa", []),
        ("kal Tanishka ko bol dena", ["Tanishka"]),  # anchored by "ko" after a capital
        ("Rahul nhi aaya", ["Rahul"]),  # trimmed at the edge, gazetteer anchor
        ("naam Ritvik", ["Ritvik"]),  # "naam" is not merged into the name
        ("Remind Meera", ["Meera"]),  # imperative trimmed
        ("Ritvik ko Priya", ["Ritvik", "Priya"]),  # split at an interior postposition
        ("K. Ramesh", ["K. Ramesh"]),  # an initial is not a chat word ("k" is)
    ],
)
def test_spacy_span_cut_at_chat_words(cleaner, span, expected):
    assert cleaned(cleaner, span) == expected


@pytest.mark.parametrize(
    "text, span, expected",
    [
        ("purana dabba bhi le aana", "purana dabba", []),  # lower case, not in the gazetteer
        ("rahul aayega", "rahul", []),  # lower-case gazetteer name, no name context
        ("mera dost rahul aayega", "rahul", ["rahul"]),  # relation word before it
        ("hi neha", "neha", ["neha"]),  # greeting
        ("neha ji", "neha", ["neha"]),  # honorific
        ("Smt. kavita", "kavita", ["kavita"]),  # title
        ("my name is tanishka", "tanishka", []),  # lower case, unknown: left to the intro rule
    ],
)
def test_lowercase_span_needs_gazetteer_and_context(cleaner, text, span, expected):
    start = text.index(span)
    assert cleaned(cleaner, text, start, start + len(span)) == expected


@pytest.mark.parametrize(
    "text, score",
    [
        ("Neha ko bol dena", 0.85),  # postposition after a capitalised name
        ("Patel ne bola", 0.85),
        ("Sharma ka phone", 0.85),
        ("Kiran ko call karo", 0.85),  # ambiguous name, person-directed postposition
        ("Bharat ka GDP", 0.3),  # ambiguous name + possessive: no boost
        ("neha ko bol dena", 0.3),  # lower case: no boost
    ],
)
def test_postposition_is_name_context(rec, text, score):
    (result,) = spans(rec, text, ENTITY)
    assert result[1] == pytest.approx(score)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Sir mera naam R. Sreeja hai, passport pe naam galat hai", ["R. Sreeja"]),  # initial first
        ("mera naam Sachi S. hai", ["Sachi S."]),  # trailing dotted initial kept
        ("Myself K. Tanvika from Hubli", ["K. Tanvika"]),
        ("mera naam zaitra sridhar hai", ["zaitra sridhar"]),  # lower case, outside gazetteer
        ("my name is zaitra and i need help", ["zaitra"]),  # chat / function words end it
        ("My name is Zaitra booking ke liye", ["Zaitra"]),  # no lower-case tail after a capital
    ],
)
def test_intro_with_initials_and_unknown_surnames(rec, text, expected):
    assert names(rec, text) == expected


def test_strong_intro_does_not_take_a_chat_word(rec):
    assert names(rec, "mera naam galat chhapa hai") == []
    assert names(rec, "mera naam Ritvik hai") == ["Ritvik"]


@pytest.mark.parametrize(
    "text",
    [
        "mera naam galat chhapa hai card pe, kya karu",
        "form bhar diya tha fir bhi error aa rha h",
        "ye wala num try kr, dusra band hai",
        "pin daal ke dekho address sahi aayega",
        "bhai wo paise wapas kar dunga kal tak",
        "kal subah tak bhej dena, jaldi chahiye",
        "receipt pe amount galat likha hai, kya karu",
        "challan kitna bana hai check karke batao",
    ],
)
def test_hinglish_chat_has_no_person(found, text):
    assert found(text, ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("kal Tanishka ko bol dena gaadi 8 baje aayegi", ["Tanishka"]),
        ("Ritvik se pucho usko pata hoga", ["Ritvik"]),
        ("Remind Meera to pay me back", ["Meera"]),
        ("mera naam Tanishka Bhadra hai", ["Tanishka Bhadra"]),
    ],
)
def test_names_survive_in_hinglish(found, text, expected):
    assert found(text, ENTITY) == expected


# --- localities, buildings, companies, sentence-initial verbs ----------------------------

@pytest.mark.parametrize(
    "text",
    [
        "Deliver to Flat 9C, Gopal Krupa Apartments, Ashok Bagh, Nashik",
        "House 7, Mohan Niketan colony, Thrissur",  # lower-case locality word
        "Plot 44/2, Sunita Kunj, near the water tank",  # after the house number in an address
        "Address: 18-3, Kavita Nivas, Hubli",
        "Pickup from Rajiv Place metro gate 3",
        "Courier to Anandapuram post office",  # one-word locality (place suffix)
        "Ramesh Nagar market is closed today",
        "Order for Dr. Gupta's Laboratories",  # possessive + company head
        "Kapoor Motors ka service centre",
        "Sharma Finance se loan liya",
        "Jio ka recharge karna hai",  # brand
        "Paytm se payment fail hua",
    ],
)
def test_places_and_companies_are_not_people(found, text):
    assert found(text, ENTITY) == []


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Flat 9C, c/o Ramesh Kumar, Indiranagar", ["Ramesh Kumar"]),  # c/o resets the address
        ("My address is 12 MG Road and my name is Ritvik Sharma", ["Ritvik Sharma"]),
        ("Neha Sharma lives at 12 Gandhi Road", ["Neha Sharma"]),  # name before the address
        ("Krupa Patel will call", ["Krupa Patel"]),  # gazetteer name that is also a building word
        ("Ritvik's laptop is with Neha", ["Ritvik", "Neha"]),
    ],
)
def test_names_near_addresses_kept(found, text, expected):
    assert found(text, ENTITY) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Reach me on the office number",
        "Ping us at the helpdesk",
        "Message me after lunch",
        "Thanks. Whatsapp me the details",
    ],
)
def test_sentence_initial_verb_is_not_a_name(found, text):
    assert found(text, ENTITY) == []


def test_sentence_initial_name_before_pronoun_kept(found):
    assert found("Neha me se kisi ko bata degi", ENTITY) == ["Neha"]


# --- lone first names outside the gazetteer: need clear name context ----------------------
# "Tanvika", "Hrithvi", "Yashodhan" are not in the gazetteer.

@pytest.mark.parametrize(
    "text, expected",
    [
        ("Remind Tanvika to pay me back", ["Tanvika"]),
        ("please ask Hrithvi about the keys", ["Hrithvi"]),
        ("Tell Yashodhan Bhadra that the cab is late", ["Yashodhan Bhadra"]),
        ("Let Tanvika know by tonight", ["Tanvika"]),
        ("kal Tanvika ko bol dena cab 8 baje aayegi", ["Tanvika"]),
        ("Tanvika ko bol dena", ["Tanvika"]),  # sentence-initial: ko + a verb
        ("aaj Hrithvi se baat hui", ["Hrithvi"]),
        ("Yashodhan ji aa gaye", ["Yashodhan"]),
        ("Hrithvi bhai, file bhej do", ["Hrithvi"]),
    ],
)
def test_lone_first_name_with_context(rec, text, expected):
    assert names(rec, text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Tanvika",  # no context
        "Hrithvi Labs is hiring",
        "Doctor ko dikhaya tha",  # role word
        "Office se nikal gaya",
        "Mom se pucho",
        "Monday ko aana",  # weekday
        "Delhi se aaya hu",  # place
        "Amazon se order kiya",  # brand
        "Hindi me likho, English se translate karo",  # languages
        "Call Customer Care to check",
        "Pay Electricity bill today",
        "Ask Google to translate",
        "Excel se data nikalo",  # sentence-initial "se": not enough
        "Tanvika ka phone",  # ka/ki/ke: things have them too
        "ask tanvika to pay",  # lower case and unknown
    ],
)
def test_lone_capitalised_word_without_name_context(rec, text):
    assert names(rec, text) == []


# --- initials are part of the name span ----------------------------------------------------

@pytest.mark.parametrize(
    "text, expected",
    [
        ("Hi, A. Ramesh here", ["A. Ramesh"]),  # "A." is an initial, bare "A" is a word
        ("I met Ramesh K. yesterday", ["Ramesh K."]),  # trailing initial keeps its dot
        ("contact person: Dr. Hrithvi K., phone", ["Hrithvi K."]),
        ("Mujhe Tanvika P. ko mail likhna hai", ["Tanvika P."]),  # dot before the postposition
        ("R.K. Laxman ki book", ["R.K. Laxman"]),
        ("S. Tanvika Rao joined today", ["S. Tanvika Rao"]),
        ("Send it to M Venkatesh", ["M Venkatesh"]),
    ],
)
def test_initials_in_name_span(found, text, expected):
    assert found(text, ENTITY) == expected


@pytest.mark.parametrize("text", ["A good day. I am fine", "I will send A copy"])
def test_single_capital_words_are_not_initials(found, text):
    assert found(text, ENTITY) == []


def test_first_word_of_a_festival_name_is_still_a_name(found):
    assert found("Raksha Kari ka DL number dekh lo", ENTITY) == ["Raksha Kari"]
