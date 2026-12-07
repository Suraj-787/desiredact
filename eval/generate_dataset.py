"""Generate the synthetic evaluation set: chat-style Indian messages with gold PII spans.

    python -m eval.generate_dataset                     # -> eval/data/synthetic.jsonl
    python -m eval.generate_dataset --n 500 --seed 20261208 --out path.jsonl

Independence: this file does not import or read anything from desiredact/. Every identifier is
built from its published format (sources below), so the test is not shaped by our recognizers.

| Label                   | Published format used here                                                |
|-------------------------|----------------------------------------------------------------------------|
| IN_AADHAAR              | UIDAI: 12 digits, first digit 2-9, last digit = Verhoeff check digit       |
| IN_PAN                  | Income Tax Dept: AAA + holder-type (P,C,H,F,T,...) + name initial + 4 digits + letter |
| IN_PASSPORT             | MEA: 1 letter + 7 digits                                                  |
| IN_VOTER                | ECI EPIC: 3 letters + 7 digits; older state cards SS/NN/NNN/NNNNNN        |
| IN_GSTIN                | GSTN: 2-digit state code + PAN + entity no. + 'Z' + mod-36 check char     |
| IN_VEHICLE_REGISTRATION | MoRTH: state + 2-digit RTO + 1-2 letter series (no I/O) + 4 digits; BH: YY BH NNNN XX |
| IN_DL                   | Parivahan/Sarathi: state + 2-digit RTO + 4-digit year + 7-digit serial    |
| IFSC                    | RBI: 4-letter bank code + '0' + 6-char branch code                        |
| IN_PHONE                | TRAI NNP: mobiles 10 digits starting 6-9 (+91 / 0 prefixes); landlines STD + subscriber |
| UPI_ID                  | NPCI VPA: handle@psp, PSP handles of the major UPI apps and banks          |
| BANK_ACCOUNT            | no national format; 9-18 digits (bank-specific lengths)                    |
| PIN_CODE                | India Post: 6 digits, first digit 1-9 (postal region)                     |
| EMAIL_ADDRESS, PERSON   | hand-written lists (Faker en_IN for a quarter of the names)               |

About 30% of messages are hard negatives: they hold PII-shaped strings that are not personal data
(order IDs, invoices, OTPs, prices, dates, UTRs, PNRs, 12-digit numbers that fail the Aadhaar
checksum, companies and places named after people). Their only gold entities are e-mail addresses,
which are PII but must never be typed as UPI_ID.
"""

from __future__ import annotations

import argparse
import random
import re
from collections import Counter
from pathlib import Path

from faker import Faker

from eval.gold import LABELS, save_jsonl, validate_record

SEED = 20261208
N_MESSAGES = 500
HARD_NEGATIVE_SHARE = 0.30
DEFAULT_OUT = Path(__file__).parent / "data" / "synthetic.jsonl"

UPPER = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "0123456789"

# ---------------------------------------------------------------------------------------------
# Check digits
# ---------------------------------------------------------------------------------------------

_V_D = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 2, 3, 4, 0, 6, 7, 8, 9, 5],
    [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7],
    [4, 0, 1, 2, 3, 9, 5, 6, 7, 8],
    [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2],
    [7, 6, 5, 9, 8, 2, 1, 0, 4, 3],
    [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_V_P = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9],
    [1, 5, 7, 6, 2, 8, 3, 0, 9, 4],
    [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7],
    [9, 4, 5, 3, 1, 2, 6, 8, 7, 0],
    [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5],
    [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_V_INV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_check_digit(digits: str) -> str:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _V_D[c][_V_P[(i + 1) % 8][int(ch)]]
    return str(_V_INV[c])


def verhoeff_valid(digits: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(digits)):
        c = _V_D[c][_V_P[i % 8][int(ch)]]
    return c == 0


_GST_CH = DIGITS + UPPER


def gstin_check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        prod = _GST_CH.index(ch) * (1 if i % 2 == 0 else 2)
        total += prod // 36 + prod % 36
    return _GST_CH[(36 - total % 36) % 36]


def isbn13_check_digit(first12: str) -> str:
    s = sum(int(d) * (1 if i % 2 == 0 else 3) for i, d in enumerate(first12))
    return str((10 - s % 10) % 10)


# ---------------------------------------------------------------------------------------------
# Lexicons (hand-written; deliberately not shared with desiredact)
# ---------------------------------------------------------------------------------------------

FIRST_NAMES = {
    "kannada": "Manjunath Raghavendra Puneeth Nagaraj Basavaraj Shivakumar Prajwal Darshan Yashas "
    "Chethan Sudeep Shwetha Kavya Spoorthi Bhavya Rashmi Pallavi Sahana Chaitra Nandini Harshitha "
    "Akshatha Thejaswini Varun Mallikarjun Girish".split(),
    "hindi": "Aarav Vivaan Rohan Rahul Amit Sanjay Rajesh Vikas Ankit Saurabh Pankaj Deepak Manoj "
    "Priya Pooja Neha Sunita Anjali Kavita Shalini Ritu Nisha Garima Swati Ramesh Suresh".split(),
    "south": "Karthik Senthil Arjun Vignesh Venkatesh Srinivas Anusha Divya Meenakshi Revathi "
    "Keerthana Lakshmi Harish Sreeja Nikhil".split(),
    "east": "Sourav Arijit Debashish Ritwik Moumita Sohini Ananya Tanmoy Payel".split(),
    "west": "Siddharth Omkar Tejas Harpreet Gurpreet Jaspreet Hardik Jignesh Dhruv Mansi Rutuja".split(),
    "other": "Mohammed Imran Faisal Ayesha Zoya Sana Arif Joseph Thomas Mathew Sneha Irfan".split(),
}
SURNAMES = {
    "kannada": "Gowda Hegde Shetty Bhat Rao Patil Kulkarni Naik Shenoy Kamath Achar Murthy Swamy "
    "Poojary Urs".split(),
    "hindi": "Sharma Verma Gupta Yadav Singh Mishra Tiwari Pandey Chauhan Agarwal Srivastava "
    "Tripathi Dubey Saxena Jha".split(),
    "south": "Iyer Iyengar Pillai Nair Menon Krishnan Subramaniam Naidu Raju Reddy".split(),
    "east": "Banerjee Chatterjee Mukherjee Das Ghosh Bose Sen".split(),
    "west": "Deshpande Joshi Kale Patel Shah Mehta Desai Gill Sandhu Dhillon".split(),
    "other": "Khan Siddiqui Ansari Qureshi Shaikh Fernandes D'Souza Pinto Rodrigues Thomas".split(),
}
NATIVE_NAMES = {
    "kn": ["ಕಾವ್ಯ ಶೆಟ್ಟಿ", "ಮಂಜುನಾಥ ಗೌಡ", "ರಘು ಹೆಗ್ಡೆ", "ಶ್ವೇತಾ ಭಟ್", "ಪ್ರಜ್ವಲ್ ಪಾಟೀಲ", "ನಂದಿನಿ ರಾವ್"],
    "hi": ["प्रिया शर्मा", "राहुल वर्मा", "सुनीता यादव", "अमित गुप्ता", "नेहा तिवारी", "विकास सिंह"],
}
TITLES = ["Mr.", "Mrs.", "Ms.", "Smt.", "Shri", "Sri", "Dr."]

PSP_HANDLES = {
    # Google Pay, PhonePe, Paytm, Amazon Pay, BHIM, WhatsApp
    "common": "okhdfcbank okicici oksbi okaxis ybl ibl axl paytm pthdfc ptsbi ptyes ptaxis apl yapl "
    "upi waaxis wahdfcbank wasbi".split(),
    # bank apps and smaller apps
    "tail": "sbi hdfcbank icici axisbank kotak pnb barodampay cnrb unionbank idfcbank indus aubank "
    "rbl yesbank federal kbl boi idbi jupiteraxis naviaxis freecharge ikwik airtel jio superyes".split(),
}
EMAIL_DOMAINS = "gmail.com gmail.com gmail.com gmail.com yahoo.co.in yahoo.com outlook.com hotmail.com " \
    "rediffmail.com icloud.com".split()
# Corporate e-mail domains of payment companies: e-mails whose domain looks like a PSP name.
PSP_LIKE_EMAIL_DOMAINS = "paytm.com phonepe.com sbi.co.in hdfcbank.com icicibank.com axisbank.com".split()
SUPPORT_EMAILS = ["support@swiggy.in", "care@zomato.com", "cs@flipkart.com", "help@paytm.com",
                  "customercare@bescom.co.in", "grievance@irctc.co.in", "noreply@hdfcbank.net",
                  "orders@bigbasket.com", "support@meesho.com", "info@ola.money"]

BANK_CODES = "SBIN HDFC ICIC UTIB PUNB BARB CNRB UBIN KKBK YESB IDIB BKID IOBA MAHB CBIN IDFB INDB " \
    "FDRL KARB SIBL KVBL TMBL UCBA AUBL RATN".split()
BANK_NAMES = ["SBI", "HDFC Bank", "ICICI Bank", "Axis Bank", "Canara Bank", "Kotak", "Bank of Baroda",
              "PNB", "Karnataka Bank", "Union Bank"]

# State codes used on number plates / DLs (weights favour big states)
STATE_CODES = ["KA"] * 6 + ["MH"] * 4 + ["DL"] * 4 + ["TN"] * 3 + ["UP"] * 3 + ["TS", "AP", "KL", "GJ",
               "RJ", "WB", "HR", "PB", "MP", "BR", "OD", "GA", "CG", "JH", "UK"]
GST_STATES = ["29"] * 4 + ["27"] * 3 + ["07"] * 3 + ["33", "36", "37", "32", "24", "08", "09", "19", "06",
              "03", "23", "10", "21", "30"]

CITIES = {  # city: (state, PIN prefix, last-3-digit range, localities)
    "Bengaluru": ("Karnataka", "560", (1, 110), ["Koramangala 4th Block", "Jayanagar 9th Block",
                  "HSR Layout Sector 2", "Malleshwaram 8th Cross", "Basavanagudi", "Whitefield",
                  "Rajajinagar 2nd Stage", "BTM Layout", "Yelahanka New Town", "Vijayanagar"]),
    "Mysuru": ("Karnataka", "570", (1, 30), ["Kuvempunagar", "Saraswathipuram", "Vijayanagar 2nd Stage"]),
    "Mangaluru": ("Karnataka", "575", (1, 30), ["Kadri", "Bejai", "Kankanady"]),
    "Hubballi": ("Karnataka", "580", (20, 32), ["Vidyanagar", "Keshwapur"]),
    "Mumbai": ("Maharashtra", "400", (1, 104), ["Andheri East", "Dadar West", "Powai", "Borivali West",
               "Chembur"]),
    "Pune": ("Maharashtra", "411", (1, 62), ["Kothrud", "Baner", "Hadapsar"]),
    "New Delhi": ("Delhi", "110", (1, 96), ["Lajpat Nagar II", "Dwarka Sector 10", "Rohini Sector 7",
                  "Karol Bagh"]),
    "Noida": ("Uttar Pradesh", "201", (301, 310), ["Sector 62", "Sector 18"]),
    "Gurugram": ("Haryana", "122", (1, 18), ["DLF Phase 3", "Sushant Lok 1"]),
    "Chennai": ("Tamil Nadu", "600", (1, 130), ["Adyar", "T. Nagar", "Velachery", "Anna Nagar West"]),
    "Hyderabad": ("Telangana", "500", (1, 100), ["Madhapur", "Kukatpally", "Ameerpet"]),
    "Kolkata": ("West Bengal", "700", (1, 160), ["Salt Lake Sector V", "Behala", "Garia"]),
    "Jaipur": ("Rajasthan", "302", (1, 40), ["Malviya Nagar", "Vaishali Nagar"]),
    "Lucknow": ("Uttar Pradesh", "226", (1, 30), ["Gomti Nagar", "Aliganj"]),
    "Patna": ("Bihar", "800", (1, 30), ["Boring Road", "Kankarbagh"]),
    "Ahmedabad": ("Gujarat", "380", (1, 61), ["Navrangpura", "Satellite"]),
    "Kochi": ("Kerala", "682", (1, 40), ["Kakkanad", "Edappally"]),
    "Chandigarh": ("Chandigarh", "160", (1, 36), ["Sector 22", "Sector 35"]),
}
BUILDINGS = ["Sai Krupa", "Shanti Niketan", "Green Valley", "Lakshmi Nivas", "Sri Ganesh", "Royal Enclave",
             "Gokul Dham", "Silver Oak"]

COMPANIES = ["Tata Motors", "Tata Consultancy Services", "Bajaj Finserv", "Bajaj Auto",
             "Mahindra & Mahindra", "Kotak Mahindra Bank", "Adani Ports", "Godrej Properties",
             "Aditya Birla Capital", "Infosys", "Wipro", "Reliance Jio", "Maruti Suzuki", "Ashok Leyland",
             "Hero MotoCorp", "Larsen & Toubro", "Dr. Reddy's Laboratories", "Murugappa Group",
             "TVS Motor", "Bharti Airtel", "Shriram Finance", "Kalyan Jewellers", "Haldiram's",
             "Muthoot Finance", "Sobha Developers", "Jindal Steel", "Hindustan Unilever", "Sun Pharma"]
PLACES = ["Indiranagar", "Rajiv Chowk", "Nehru Place", "Rajiv Gandhi International Airport",
          "Kempegowda International Airport", "Chhatrapati Shivaji Maharaj Terminus", "Sardar Patel Stadium",
          "Lal Bahadur Shastri Marg", "MG Road", "Mahatma Gandhi Road", "Netaji Subhash Place",
          "Shivaji Nagar", "Vijay Nagar", "Rajajinagar", "Lajpat Nagar", "Patel Nagar", "Ambedkar Circle",
          "Tilak Nagar", "Subhas Chandra Bose Road", "Jawaharlal Nehru University", "Brigade Road",
          "Sanjay Gandhi National Park", "Krishna Rajendra Market"]
COUPONS = ["WELCOME50", "FLAT200", "SWIGGYIT", "NEWUSER100", "HDFC10", "BIGSALE24", "FESTIVE500", "ZOMATO60"]
FLIGHTS = ["6E", "AI", "UK", "SG", "QP", "IX"]
TRAINS = [("12627", "Karnataka Express"), ("12951", "Mumbai Rajdhani"), ("22691", "Rajdhani Express"),
          ("12007", "Shatabdi Express"), ("16591", "Hampi Express"), ("12301", "Howrah Rajdhani")]
STD_CODES = {"11": 8, "22": 8, "33": 8, "44": 8, "80": 8, "40": 8, "20": 8, "79": 8,
             "821": 7, "824": 7, "141": 7, "522": 7, "484": 7, "836": 7, "612": 7}


# ---------------------------------------------------------------------------------------------
# Value generators
# ---------------------------------------------------------------------------------------------


class Person:
    def __init__(self, first: str, last: str, src: str):
        self.first, self.last, self.src = first, last, src

    @property
    def full(self) -> str:
        return f"{self.first} {self.last}"


class Gen:
    """Draws formatted values. Each method returns (surface_text, format_tag)."""

    def __init__(self, seed: int):
        self.r = random.Random(seed)
        self.fake = Faker("en_IN")
        self.fake.seed_instance(seed)

    def pick(self, seq):
        return self.r.choice(seq)

    def wpick(self, options: dict):
        keys = list(options)
        return self.r.choices(keys, weights=[options[k] for k in keys])[0]

    def digits(self, n: int, first: str = DIGITS) -> str:
        return self.pick(first) + "".join(self.pick(DIGITS) for _ in range(n - 1))

    def letters(self, n: int, alphabet: str = UPPER) -> str:
        return "".join(self.pick(alphabet) for _ in range(n))

    # -- people ---------------------------------------------------------------------------------
    def person(self) -> Person:
        if self.r.random() < 0.25:
            return Person(self.fake.first_name(), self.fake.last_name(), "faker")
        region = self.pick(list(FIRST_NAMES))
        sur_region = region if self.r.random() < 0.8 else self.pick(list(SURNAMES))
        return Person(self.pick(FIRST_NAMES[region]), self.pick(SURNAMES[sur_region]), "handlist")

    def name_surface(self, p: Person, lang: str) -> tuple[str, str]:
        style = self.wpick({"full": 70, "initial_first": 10, "first_initial": 8, "lower": 12 if lang == "hinglish" else 0})
        if style == "initial_first":
            return f"{p.last[0]}. {p.first}", style
        if style == "first_initial":
            return f"{p.first} {p.last[0]}.", style
        if style == "lower":
            return p.full.lower(), style
        return p.full, style

    # -- government IDs -------------------------------------------------------------------------
    def aadhaar_digits(self) -> str:
        body = self.digits(11, first="23456789")
        return body + verhoeff_check_digit(body)

    def bad_aadhaar_digits(self) -> str:
        body = self.digits(11, first="23456789")
        good = verhoeff_check_digit(body)
        return body + self.pick([d for d in DIGITS if d != good])

    def fmt_12(self, d: str) -> tuple[str, str]:
        style = self.wpick({"spaced": 50, "plain": 30, "dashed": 20})
        if style == "spaced":
            return f"{d[:4]} {d[4:8]} {d[8:]}", style
        if style == "dashed":
            return f"{d[:4]}-{d[4:8]}-{d[8:]}", style
        return d, style

    def aadhaar(self, ctx) -> tuple[str, str]:
        return self.fmt_12(self.aadhaar_digits())

    def pan(self, ctx) -> tuple[str, str]:
        holder = self.wpick({"P": 90, "C": 3, "H": 3, "F": 2, "T": 2})
        initial = ctx["person"].last[0].upper() if holder == "P" and ctx["person"].last[0].isalpha() else self.pick(UPPER)
        value = self.letters(3) + holder + initial + self.digits(4, first="0123456789") + self.pick(UPPER)
        style = self.wpick({"upper": 85, "lower": 10, "spaced": 5})
        if style == "lower":
            return value.lower(), style
        if style == "spaced":
            return f"{value[:5]} {value[5:9]} {value[9]}", style
        return value, style

    def passport(self, ctx) -> tuple[str, str]:
        value = self.pick("ABCDEFGHJKLMNPRSTUVWYZ") + self.digits(7, first="123456789")
        if self.r.random() < 0.1:
            return value.lower(), "lower"
        return value, "upper"

    def voter(self, ctx) -> tuple[str, str]:
        if self.r.random() < 0.15:  # older state-format EPIC
            st = self.pick(["KA", "AP", "MH", "TN", "GJ"])
            return f"{st}/{self.digits(2)}/{self.digits(3)}/{self.digits(6)}", "old_slash"
        value = self.letters(3) + self.digits(7)
        if self.r.random() < 0.1:
            return value.lower(), "lower"
        return value, "upper"

    def gstin(self, ctx) -> tuple[str, str]:
        holder = self.wpick({"C": 40, "F": 25, "P": 30, "H": 5})
        pan = self.letters(3) + holder + self.pick(UPPER) + self.digits(4) + self.pick(UPPER)
        first14 = self.pick(GST_STATES) + pan + self.pick("123456789" * 4 + "AB") + "Z"
        value = first14 + gstin_check_char(first14)
        if self.r.random() < 0.08:
            return value.lower(), "lower"
        return value, "upper"

    def vehicle(self, ctx) -> tuple[str, str]:
        if self.r.random() < 0.1:  # Bharat series
            yy = self.pick(["21", "22", "23", "24", "25"])
            series = self.letters(2, "ABCDEFGHJKLMNPQRSTUVWXYZ")
            num = self.digits(4, first="123456789")
            return self.pick([f"{yy} BH {num} {series}", f"{yy}BH{num}{series}"]), "bh_series"
        st = self.pick(STATE_CODES)
        rto = f"{self.r.randint(1, 70):02d}"
        series = self.letters(self.pick([1, 2, 2, 2]), "ABCDEFGHJKLMNPQRSTUVWXYZ")
        num = f"{self.r.randint(1, 9999):04d}"
        style = self.wpick({"spaced": 40, "compact": 30, "dashed": 15, "lower": 10, "mixed": 5})
        if style == "spaced":
            return f"{st} {rto} {series} {num}", style
        if style == "dashed":
            return f"{st}-{rto}-{series}-{num}", style
        if style == "lower":
            return f"{st}{rto}{series}{num}".lower(), style
        if style == "mixed":
            return f"{st}{rto} {series} {num}", style
        return f"{st}{rto}{series}{num}", style

    def dl(self, ctx) -> tuple[str, str]:
        st = self.pick(STATE_CODES)
        rto = f"{self.r.randint(1, 70):02d}"
        year = str(self.r.randint(1995, 2024))
        serial = f"{self.r.randint(1, 9999999):07d}"
        style = self.wpick({"compact": 35, "space_after_rto": 30, "dash_after_state": 15,
                            "dashed_full": 10, "lower": 10})
        if style == "space_after_rto":
            return f"{st}{rto} {year}{serial}", style
        if style == "dash_after_state":
            return f"{st}-{rto}{year}{serial}", style
        if style == "dashed_full":
            return f"{st}-{rto}-{year}-{serial}", style
        if style == "lower":
            return f"{st}{rto}{year}{serial}".lower(), style
        return f"{st}{rto}{year}{serial}", style

    # -- banking --------------------------------------------------------------------------------
    def ifsc(self, ctx) -> tuple[str, str]:
        branch = self.digits(6) if self.r.random() < 0.85 else self.letters(2) + self.digits(4)
        value = self.pick(BANK_CODES) + "0" + branch
        if self.r.random() < 0.1:
            return value.lower(), "lower"
        return value, "alnum_branch" if not branch.isdigit() else "upper"

    def account(self, ctx) -> tuple[str, str]:
        length = self.wpick({9: 3, 10: 8, 11: 18, 12: 16, 13: 8, 14: 18, 15: 12, 16: 8, 17: 4, 18: 5})
        if length == 14 and self.r.random() < 0.5:
            d = "50100" + self.digits(9)
        else:
            d = self.digits(length, first="123456789")
        if self.r.random() < 0.12:
            return " ".join(d[i:i + 4] for i in range(0, len(d), 4)), f"grouped_{length}"
        return d, f"plain_{length}"

    def upi(self, ctx) -> tuple[str, str]:
        p: Person = ctx["person"]
        f, l = p.first.lower().replace("'", ""), p.last.lower().replace("'", "")
        handle_style = self.wpick({"first.last": 25, "firstlast": 15, "first+num": 20, "mobile": 15,
                                   "first_last": 8, "initiallast": 10, "first": 7})
        handle = {
            "first.last": f"{f}.{l}",
            "firstlast": f"{f}{l}",
            "first+num": f"{f}{self.r.randint(1, 9999)}",
            "mobile": self.digits(10, first="6789"),
            "first_last": f"{f}_{l}",
            "initiallast": f"{f[0]}{l}",
            "first": f,
        }[handle_style]
        tier = "common" if self.r.random() < 0.75 else "tail"
        psp = self.pick(PSP_HANDLES[tier])
        value = f"{handle}@{psp}"
        if self.r.random() < 0.08:
            value = value[0].upper() + value[1:]
        return value, f"{handle_style}/{tier}"

    # -- contact --------------------------------------------------------------------------------
    def mobile(self, ctx) -> tuple[str, str]:
        d = self.digits(10, first="6789")
        style = self.wpick({"plain": 25, "plus91_split": 15, "plus91_compact": 8, "plus91_dash": 8,
                            "plus91_space": 8, "zero": 8, "split5": 10, "dash5": 6, "split433": 5,
                            "91_space": 4, "paren": 3})
        return {
            "plain": d,
            "plus91_split": f"+91 {d[:5]} {d[5:]}",
            "plus91_compact": f"+91{d}",
            "plus91_dash": f"+91-{d}",
            "plus91_space": f"+91 {d}",
            "zero": f"0{d}",
            "split5": f"{d[:5]} {d[5:]}",
            "dash5": f"{d[:5]}-{d[5:]}",
            "split433": f"{d[:4]} {d[4:7]} {d[7:]}",
            "91_space": f"91 {d}",
            "paren": f"(+91) {d[:5]}-{d[5:]}",
        }[style], f"mobile_{style}"

    def landline(self, ctx) -> tuple[str, str]:
        std = self.pick(list(STD_CODES))
        sub = self.digits(STD_CODES[std], first="2345")
        style = self.wpick({"dash": 40, "space": 25, "plus91": 20, "paren": 15})
        if style == "dash":
            return f"0{std}-{sub}", f"landline_{style}"
        if style == "space":
            h = len(sub) // 2
            return f"0{std} {sub[:h]} {sub[h:]}", f"landline_{style}"
        if style == "plus91":
            return f"+91 {std} {sub}", f"landline_{style}"
        return f"(0{std}) {sub}", f"landline_{style}"

    def phone(self, ctx) -> tuple[str, str]:
        return self.landline(ctx) if self.r.random() < 0.12 else self.mobile(ctx)

    def email(self, ctx) -> tuple[str, str]:
        p: Person = ctx["person2"] if ctx.get("email_other") else ctx["person"]
        f, l = p.first.lower().replace("'", ""), p.last.lower().replace("'", "")
        user = self.pick([f"{f}.{l}", f"{f}{l}", f"{f}{self.r.randint(1, 999)}", f"{f[0]}{l}", f"{f}_{l}"])
        if self.r.random() < 0.15:
            return f"{user}@{self.pick(PSP_LIKE_EMAIL_DOMAINS)}", "psp_like_domain"
        return f"{user}@{self.pick(EMAIL_DOMAINS)}", "personal"

    def pin(self, city: str) -> tuple[str, str]:
        _, prefix, (lo, hi), _ = CITIES[city]
        value = f"{prefix}{self.r.randint(lo, hi):03d}"
        if self.r.random() < 0.12:
            return f"{value[:3]} {value[3:]}", "spaced"
        return value, "plain"

    # -- distractors (not PII) ------------------------------------------------------------------
    def price(self) -> str:
        amt = self.pick([self.r.randint(99, 999), self.r.randint(1000, 99999), self.r.randint(100000, 2500000)])
        s = indian_grouping(amt)
        return self.pick([f"Rs {s}", f"₹{s}", f"INR {s}", f"Rs. {s}/-", f"₹ {s}", f"{s} rupees", f"Rs{amt}"])

    def date(self) -> str:
        d, m, y = self.r.randint(1, 28), self.r.randint(1, 12), self.r.randint(2024, 2026)
        mon = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[m - 1]
        return self.pick([f"{d:02d}/{m:02d}/{y}", f"{y}-{m:02d}-{d:02d}", f"{d:02d}-{m:02d}-{y}",
                          f"{d} {mon} {y}", f"{mon} {d}", f"{d}.{m}.{y}"])

    def order_id(self) -> str:
        return self.pick([
            "OD" + self.digits(18, first="123456789"),
            "#" + self.digits(10, first="6789"),  # phone-shaped order number
            self.digits(10, first="6789"),
            self.digits(14, first="123456789"),
            "ORD-" + self.digits(8),
        ])

    def amazon_order(self) -> str:
        return f"{self.pick(['402', '403', '404', '405', '406', '407', '408'])}-{self.digits(7)}-{self.digits(7)}"

    def invoice(self) -> str:
        y = self.r.randint(2024, 2026)
        return self.pick([f"INV-{y}-{self.r.randint(1, 9999):05d}", f"INV/{y % 100}-{y % 100 + 1}/{self.r.randint(1, 9999):04d}",
                          f"GST/{y}/{self.r.randint(100, 9999)}", self.digits(10, first="2"),
                          f"BLR-INV-{self.digits(5)}"])

    def utr(self) -> str:  # UPI RRN: last digit of year + julian day + hour + 6-digit sequence
        return f"{self.pick('456')}{self.r.randint(1, 365):03d}{self.r.randint(0, 23):02d}{self.digits(6)}"

    def pnr(self) -> str:
        return self.digits(10, first="123456789")

    def tracking(self) -> str:
        return self.pick([f"{self.pick(['EE', 'RR', 'EM', 'CP'])}{self.digits(9)}IN", self.digits(13, first="123456789"),
                          self.digits(11, first="5")])

    def complaint(self) -> str:
        return self.pick([f"CMP{self.digits(8)}", self.digits(10, first="2345"), f"SR{self.digits(9)}"])

    def hsn(self) -> str:
        return self.pick(["85171300", "61091000", "30049099", "84713010", "94036000", "33049910"])

    def isbn(self) -> str:
        first12 = "97893" + self.digits(7)
        full = first12 + isbn13_check_digit(first12)
        return self.pick([full, f"{full[:3]}-{full[3:5]}-{full[5:9]}-{full[9:12]}-{full[12]}"])

    def otp(self, n: int) -> str:
        return self.digits(n, first="123456789")


def indian_grouping(n: int) -> str:
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail


# ---------------------------------------------------------------------------------------------
# Message builder
# ---------------------------------------------------------------------------------------------


class Builder:
    def __init__(self):
        self.buf: list[str] = []
        self.pos = 0
        self.entities: list[dict] = []
        self.negatives: list[dict] = []

    def text(self, s: str) -> None:
        self.buf.append(s)
        self.pos += len(s)

    def ent(self, label: str, s: str, **meta) -> None:
        self.entities.append({"start": self.pos, "end": self.pos + len(s), "label": label, "text": s, **meta})
        self.text(s)

    def neg(self, kind: str, s: str) -> None:
        self.negatives.append({"start": self.pos, "end": self.pos + len(s), "type": kind, "text": s})
        self.text(s)

    def build(self) -> str:
        return "".join(self.buf)


def _gold(label: str, method: str):
    def slot(g: Gen, b: Builder, ctx: dict) -> None:
        value, fmt = getattr(g, method)(ctx)
        b.ent(label, value, fmt=fmt)
    return slot


def _neg(kind: str, fn):
    def slot(g: Gen, b: Builder, ctx: dict) -> None:
        b.neg(kind, fn(g))
    return slot


def _name(which: str, part: str):
    def slot(g: Gen, b: Builder, ctx: dict) -> None:
        p: Person = ctx[which]
        if part == "first":
            value, fmt = (p.first.lower() if ctx["lang"] == "hinglish" and g.r.random() < 0.15 else p.first), "first"
        elif part == "last":
            value, fmt = p.last, "surname"
        else:
            value, fmt = g.name_surface(p, ctx["lang"])
        b.ent("PERSON", value, fmt=fmt, src=p.src)
    return slot


def _native_name(script: str):
    def slot(g: Gen, b: Builder, ctx: dict) -> None:
        b.ent("PERSON", g.pick(NATIVE_NAMES[script]), fmt=f"script_{script}", src="native")
    return slot


def _address(g: Gen, b: Builder, ctx: dict) -> None:
    city = ctx.setdefault("city", g.pick(list(CITIES)))
    state, _, _, localities = CITIES[city]
    house = g.pick([f"#{g.r.randint(1, 999)}, {g.r.randint(1, 18)}th Cross",
                    f"Flat {g.r.randint(101, 1504)}, {g.pick(BUILDINGS)} Apartments",
                    f"H.No. {g.r.randint(1, 30)}-{g.r.randint(1, 400)}",
                    f"{g.r.randint(1, 300)}/{g.r.randint(1, 40)}, {g.pick(BUILDINGS)}",
                    f"No. {g.r.randint(1, 120)}, {g.pick(['Main Road', '2nd Main', 'Temple Street', 'Station Road'])}"])
    loc = g.pick(localities)
    pin, fmt = g.pin(city)
    style = g.pick(["dash", "space", "state_pin", "nocomma", "short"])
    if style == "dash":
        b.text(f"{house}, {loc}, {city} - ")
    elif style == "space":
        b.text(f"{house}, {loc}, {city} ")
    elif style == "state_pin":
        b.text(f"{house}, {loc}, {city}, {state}, PIN: ")
    elif style == "nocomma":
        b.text(f"{house.replace(',', '')} {loc} {city} ")
    else:
        b.text(f"{loc}, {city}-")
    b.ent("PIN_CODE", pin, fmt=f"address_{style}/{fmt}")


def _pin_only(g: Gen, b: Builder, ctx: dict) -> None:
    city = ctx.setdefault("city", g.pick(list(CITIES)))
    pin, fmt = g.pin(city)
    b.ent("PIN_CODE", pin, fmt=f"bare/{fmt}")


def _support_email(g: Gen, b: Builder, ctx: dict) -> None:
    b.ent("EMAIL_ADDRESS", g.pick(SUPPORT_EMAILS), fmt="role_account")


def _email_other(g: Gen, b: Builder, ctx: dict) -> None:
    value, fmt = g.email({**ctx, "email_other": True})
    b.ent("EMAIL_ADDRESS", value, fmt=fmt)


def _plain(fn):
    def slot(g: Gen, b: Builder, ctx: dict) -> None:
        b.text(fn(g, ctx))
    return slot


SLOTS = {
    # gold PII
    "NAME": _name("person", "full"),
    "FIRST": _name("person", "first"),
    "SURNAME": _name("person", "last"),
    "NAME2": _name("person2", "full"),
    "FIRST2": _name("person2", "first"),
    "NAME_KN": _native_name("kn"),
    "NAME_HI": _native_name("hi"),
    "AADHAAR": _gold("IN_AADHAAR", "aadhaar"),
    "PAN": _gold("IN_PAN", "pan"),
    "PASSPORT": _gold("IN_PASSPORT", "passport"),
    "VOTER": _gold("IN_VOTER", "voter"),
    "GSTIN": _gold("IN_GSTIN", "gstin"),
    "VEHICLE": _gold("IN_VEHICLE_REGISTRATION", "vehicle"),
    "DL": _gold("IN_DL", "dl"),
    "IFSC": _gold("IFSC", "ifsc"),
    "ACCOUNT": _gold("BANK_ACCOUNT", "account"),
    "UPI": _gold("UPI_ID", "upi"),
    "PHONE": _gold("IN_PHONE", "phone"),
    "MOBILE": _gold("IN_PHONE", "mobile"),
    "LANDLINE": _gold("IN_PHONE", "landline"),
    "EMAIL": _gold("EMAIL_ADDRESS", "email"),
    "EMAIL2": _email_other,
    "SUPPORT_EMAIL": _support_email,
    "ADDRESS": _address,
    "PIN": _pin_only,
    # distractors
    "ORDER_ID": _neg("ORDER_ID", Gen.order_id),
    "AMAZON_ORDER": _neg("ORDER_ID", Gen.amazon_order),
    "PHONE_LIKE_ORDER": _neg("ORDER_ID", lambda g: g.digits(10, first="6789")),
    "INVOICE": _neg("INVOICE", Gen.invoice),
    "OTP4": _neg("OTP", lambda g: g.otp(4)),
    "OTP6": _neg("OTP", lambda g: g.otp(6)),
    "PRICE": _neg("PRICE", Gen.price),
    "PRICE2": _neg("PRICE", Gen.price),
    "DATE": _neg("DATE", Gen.date),
    "BAD_AADHAAR": _neg("BAD_AADHAAR_12", lambda g: g.fmt_12(g.bad_aadhaar_digits())[0]),
    "UTR": _neg("UTR", Gen.utr),
    "PNR": _neg("PNR", Gen.pnr),
    "AIR_PNR": _neg("PNR", lambda g: g.letters(6, "ABCDEFGHJKLMNPQRSTUVWXYZ23456789")),
    "TRACKING": _neg("TRACKING", Gen.tracking),
    "COMPLAINT": _neg("COMPLAINT_NO", Gen.complaint),
    "HSN": _neg("HSN", Gen.hsn),
    "ISBN": _neg("ISBN", Gen.isbn),
    "COMPANY": _neg("COMPANY", lambda g: g.pick(COMPANIES)),
    "COMPANY2": _neg("COMPANY", lambda g: g.pick(COMPANIES)),
    "PLACE": _neg("PLACE", lambda g: g.pick(PLACES)),
    "PLACE2": _neg("PLACE", lambda g: g.pick(PLACES)),
    "COUPON": _neg("COUPON", lambda g: g.pick(COUPONS)),
    "FLIGHT": _neg("FLIGHT", lambda g: f"{g.pick(FLIGHTS)} {g.r.randint(100, 9999)}"),
    "TRAIN": _neg("TRAIN", lambda g: " ".join(g.pick(TRAINS))),
    "TIME": _neg("TIME", lambda g: f"{g.r.randint(6, 21)}:{g.pick(['00', '15', '30', '45'])}"),
    # plain text
    "CITY": _plain(lambda g, ctx: ctx.setdefault("city", g.pick(list(CITIES)))),
    "BANKNAME": _plain(lambda g, ctx: g.pick(BANK_NAMES)),
}

SLOT_LABEL = {
    "NAME": "PERSON", "FIRST": "PERSON", "SURNAME": "PERSON", "NAME2": "PERSON", "FIRST2": "PERSON",
    "NAME_KN": "PERSON", "NAME_HI": "PERSON", "AADHAAR": "IN_AADHAAR", "PAN": "IN_PAN",
    "PASSPORT": "IN_PASSPORT", "VOTER": "IN_VOTER", "GSTIN": "IN_GSTIN",
    "VEHICLE": "IN_VEHICLE_REGISTRATION", "DL": "IN_DL", "IFSC": "IFSC", "ACCOUNT": "BANK_ACCOUNT",
    "UPI": "UPI_ID", "PHONE": "IN_PHONE", "MOBILE": "IN_PHONE", "LANDLINE": "IN_PHONE",
    "EMAIL": "EMAIL_ADDRESS", "EMAIL2": "EMAIL_ADDRESS", "SUPPORT_EMAIL": "EMAIL_ADDRESS",
    "ADDRESS": "PIN_CODE", "PIN": "PIN_CODE",
}

# ---------------------------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------------------------

POSITIVE = {
    "en": [
        "My PAN is {PAN} and UPI is {UPI}, draft a refund request to the bank",
        "Hi, I'm {NAME}. Please write a complaint letter, my Aadhaar number is {AADHAAR}",
        "Can you help me fill this KYC form? Name: {NAME}, PAN: {PAN}, Mobile: {PHONE}",
        "Send the money to {UPI} and share the screenshot",
        "My new number is {MOBILE}, please update it in the society WhatsApp list",
        "Write a leave application for {NAME}, contact number {PHONE}",
        "Translate to Hindi: Please deliver the parcel to {ADDRESS}",
        "I lost my wallet with my driving licence {DL} and voter ID {VOTER}. What should I do first?",
        "My passport number is {PASSPORT}, I need to fill the visa form for Dubai",
        "Our firm's GSTIN is {GSTIN}, generate a sample tax invoice for {PRICE}",
        "The car that hit mine was {VEHICLE}, help me write a police complaint",
        "Bank details for the refund: account number {ACCOUNT}, IFSC {IFSC}, name {NAME}",
        "Please check if {IFSC} is the right IFSC code for the {CITY} main branch",
        "Call {FIRST} at {PHONE} if the delivery guy can't find the house",
        "Mr. {NAME} (PAN {PAN}) has requested a no-dues certificate, write it",
        "Smt. {NAME}, {ADDRESS}. Mobile {PHONE}.",
        "My vehicle number is {VEHICLE}, how do I check pending challans?",
        "DL no {DL}, renewal due next month, what documents do I need?",
        "EPIC number {VOTER} - how do I link it with Aadhaar {AADHAAR}?",
        "Write a cover letter for {NAME}, email {EMAIL}, phone {PHONE}",
        "Rewrite this politely: pay the {PRICE} to {UPI} by tonight or I'll cancel the booking",
        "Is {UPI} a valid UPI ID? My friend gave it to me",
        "pls send to my gpay {UPI}",
        "my pan card number is {PAN} but the site says invalid, why?",
        "Fill the form: Applicant {NAME}, Passport No. {PASSPORT}, Address {ADDRESS}",
        "Write a rent agreement clause: tenant {NAME}, Aadhaar {AADHAAR}, permanent address {ADDRESS}",
        "Summarise: {NAME} paid {PRICE} via UPI ({UPI}) on {DATE}, transaction ref {UTR}",
        "Ask {FIRST} to share the IFSC - I think it's {IFSC} - and the account number {ACCOUNT}",
        "Need a reminder message for {NAME2}, his number is {MOBILE}",
        "Office landline: {LANDLINE}, ask for {NAME}",
        "Update my communication address to {ADDRESS}",
        "Ship to {NAME}, {ADDRESS}, ph {PHONE}",
        "Please verify GST number {GSTIN} for our vendor {COMPANY}",
        "My bike {VEHICLE} got towed from {PLACE}, how do I get it back?",
        "I'm {NAME}, my licence number is {DL}, the RTO rejected my application",
        "Book a cab for {FIRST}, pickup from {ADDRESS}, contact {MOBILE}",
        "Format this nicely: Name - {NAME} | PAN - {PAN} | Aadhaar - {AADHAAR} | Mobile - {PHONE}",
        "Write a WhatsApp message to {FIRST} asking for {PRICE} back on {UPI}",
        "Generate a salary slip for {NAME}, bank a/c {ACCOUNT}, PAN {PAN}",
        "My mom {NAME2} wants to open a PPF account; her Aadhaar is {AADHAAR}",
        "The electricity bill is in my father's name, {NAME2}, at {ADDRESS}",
        "Hey this is {FIRST} from the {CITY} office, reach me on {PHONE}",
        "Voter ID {VOTER} shows the wrong address. Draft a Form 8 request.",
        "Passport {PASSPORT} expires on {DATE}, how early can I renew?",
        "Please send the invoice to {EMAIL} and cc {EMAIL2}",
        "Courier address: {ADDRESS}. Receiver: {NAME}, {PHONE}.",
        "Write a reference letter for our driver {NAME2}, DL {DL}, vehicle {VEHICLE}",
        "The vendor's GST is {GSTIN}, IFSC {IFSC}, acc no. {ACCOUNT}",
        "what's wrong with {AADHAAR}? the form keeps rejecting it",
        "{VEHICLE} has been parked outside my gate since morning, who do I call?",
        "Here are the details: {ACCOUNT} / {IFSC} / {BANKNAME}",
        "transfer to {ACCOUNT}, {BANKNAME}, IFSC {IFSC}, beneficiary {NAME}",
        "Remind {FIRST2} to pay me back, her UPI is {UPI}",
        "Compose a formal email from {NAME} ({EMAIL}) asking for a refund of order {ORDER_ID}",
        "Contact person: Dr. {NAME}, {LANDLINE}",
        "My Aadhaar {AADHAAR} and PAN {PAN} are not linked, what's the penalty?",
        "Passport no. {PASSPORT}, file no. pending - write a follow-up mail to the PSK",
        "Is it safe to share my voter id {VOTER} with the loan agent?",
        "GSTIN: {GSTIN}\nInvoice: {INVOICE}\nAmount: {PRICE}\nMake this a proper invoice email",
        "Number plate {VEHICLE}, insurance expired on {DATE}, draft a renewal request",
        "Driving licence number {DL}. Can I drive in the US with this?",
        "Account no: {ACCOUNT}\nIFSC: {IFSC}\nName: {NAME}\nMake this into a clean message",
        "pincode is {PIN}, which areas does it cover?",
        "Will Amazon deliver to PIN {PIN}?",
        "My email is {EMAIL}, I never got the confirmation",
        "Reach out to {NAME} at {EMAIL} for the interview schedule",
        "UPI ID: {UPI} | Phone: {MOBILE}",
        "Write a thank-you note to {NAME} and {NAME2} for hosting us",
        "Can you mail {FIRST} at {EMAIL}? The draft is ready.",
        "{NAME} here. Please change my registered mobile to {MOBILE}.",
        "Text {FIRST} on {MOBILE} that I'll be late by 20 minutes",
        "Our accountant {NAME2} needs your PAN {PAN} before {DATE}",
        "Kindly update the KYC: Aadhaar {AADHAAR}, address {ADDRESS}",
        "Can you translate this for {SURNAME} uncle? He only reads Kannada.",
    ],
    "hinglish": [
        "Mera PAN {PAN} hai, ITR file karne mein help karo",
        "bhai {UPI} pe {PRICE} bhej de, kal wapas kar dunga",
        "mera naam {NAME} hai aur mera number {MOBILE} hai, ek job application likh do",
        "Aadhaar {AADHAAR} se PAN link kaise karte hain? PAN hai {PAN}",
        "{FIRST} ka number {PHONE} hai, usko bol do kal aa jaye",
        "Ghar ka address {ADDRESS} hai, parcel yahin bhejna",
        "account number {ACCOUNT} aur IFSC {IFSC} hai, NEFT kar dena",
        "meri gaadi {VEHICLE} ka challan kitna hai check karo",
        "DL {DL} renew karwana hai, kya documents chahiye?",
        "voter card number {VOTER} hai, naam galat chhapa hai, kya karu?",
        "passport no {PASSPORT}, visa appointment ke liye form bhar do",
        "dukaan ka GSTIN {GSTIN} hai, bill format bana do",
        "{SURNAME} ji ka UPI {UPI} hai, unko rent bhejna hai",
        "{FIRST} didi ko {MOBILE} pe call karo",
        "pincode {PIN} hai, delivery possible hai kya?",
        "mera email {EMAIL} hai, OTP nahi aa raha",
        "a/c no {ACCOUNT} mein paise nahi aaye, bank ko complaint likhni hai",
        "{NAME} ko {UPI} pe payment karna hai, sahi ID hai na?",
        "Uncle ka landline {LANDLINE} hai, wahan call karna",
        "Gpay number {MOBILE} hai mera",
        "Mere bete {FIRST} ka admission form bharna hai, Aadhaar {AADHAAR}",
        "Shri {NAME} ke naam pe gaadi hai, number {VEHICLE}",
        "yeh IFSC {IFSC} kis branch ka hai?",
        "mera khata number {ACCOUNT} hai {BANKNAME} mein",
        "{NAME2} ka DL number {DL} hai, verify kar do",
        "bhai mera naya number save kar le: {MOBILE}",
        "papa ka PAN {PAN} aur Aadhaar {AADHAAR} dono chahiye form ke liye",
        "parcel {ADDRESS} pe bhejna, {FIRST} receive karega",
        "Sir mera naam {NAME} hai, passport {PASSPORT} pe naam ki spelling galat hai",
        "EPIC no {VOTER} se voter list mein naam check karo",
        "GST number {GSTIN} wale vendor ko {PRICE} bhejna hai",
        "{UPI} pe paise bhejo aur screenshot daalo group mein",
        "Mujhe {NAME2} ko ek formal mail likhna hai {EMAIL2} pe",
        "Aadhaar number {AADHAAR} wala card kho gaya, kya karu?",
        "acc no {ACCOUNT}, ifsc {IFSC}, naam {NAME} - salary isme daal do",
    ],
    "kn": [
        "ನನ್ನ ಹೆಸರು {NAME_KN}, ನನ್ನ ಫೋನ್ ನಂಬರ್ {MOBILE}",
        "{NAME_KN} ಅವರ ಆಧಾರ್ ಸಂಖ್ಯೆ {AADHAAR}",
        "Hi, {NAME_KN} here, my UPI is {UPI}",
        "ನನ್ನ ಗಾಡಿ ನಂಬರ್ {VEHICLE}, challan ಎಷ್ಟು ಇದೆ?",
    ],
    "hi": [
        "मेरा नाम {NAME_HI} है और मेरा पैन {PAN} है",
        "{NAME_HI} का मोबाइल नंबर {MOBILE} है",
        "मेरा UPI {UPI} है, पैसे यहाँ भेजो",
        "{NAME_HI} जी, आपका आधार {AADHAAR} अपडेट हो गया है क्या?",
    ],
}

# Optional non-PII tails appended to some positive messages.
TAILS = {
    "en": [" Also my order {ORDER_ID} is still pending.", " (ref {UTR})", " Paid {PRICE} on {DATE}.",
           " Invoice {INVOICE} for reference.", " The OTP was {OTP6} but it expired."],
    "hinglish": [" Order {ORDER_ID} bhi pending hai.", " {PRICE} ka payment {DATE} ko kiya tha.",
                 " Ref no {UTR} hai."],
}

HARD_NEGATIVE = {
    "en": [
        "My order {ORDER_ID} hasn't arrived yet, it's been 10 days. Write a complaint.",
        "Invoice {INVOICE} dated {DATE} shows {PRICE} but I paid less. Draft a reply.",
        "Got this SMS: 'Your OTP for login is {OTP6}. Do not share it with anyone.' Is it a scam?",
        "Compare {COMPANY} and {COMPANY2}: share price {PRICE} vs {PRICE2}",
        "Flight {FLIGHT} on {DATE}, booking ref {AIR_PNR}. What's the baggage limit?",
        "UPI payment failed, UTR {UTR}, amount {PRICE}. What should I do?",
        "Track my parcel {TRACKING} please",
        "Reference number {BAD_AADHAAR} for my complaint, please follow up",
        "Ticket ID {BAD_AADHAAR} - still no response from support",
        "Write to {SUPPORT_EMAIL} about the refund for order {AMAZON_ORDER}",
        "Meet me at {PLACE} at {TIME}, near the metro",
        "Best biryani near {PLACE}?",
        "{COMPANY} quarterly results: revenue {PRICE} crore, summarise the key points",
        "Is {ISBN} the right ISBN for the NCERT class 10 maths book?",
        "Complaint no. {COMPLAINT} registered on {DATE}, no update yet",
        "Delivery on {DATE} between 10 and 2, order {ORDER_ID}, COD {PRICE}",
        "Recharge of {PRICE} done, transaction id {UTR}",
        "The EMI is {PRICE} per month for 24 months starting {DATE}",
        "Use coupon {COUPON} for {PRICE} off on orders above {PRICE2}",
        "What is the customer care number of {COMPANY}?",
        "The {COMPANY} invoice {INVOICE} is pending since {DATE}",
        "Write an email to {SUPPORT_EMAIL} asking about bulk order pricing",
        "Does the {TRAIN} stop at {PLACE}?",
        "Electricity units used: 345, bill {PRICE}, due {DATE}",
        "Shipment {TRACKING} stuck at the {CITY} hub since {DATE}",
        "Calculate GST at 18% on {PRICE}",
        "My salary is {PRICE} per month, how much tax under the new regime?",
        "Conference room booked for {DATE}, booking ref {BAD_AADHAAR}",
        "{COMPANY} or {COMPANY2}, which car is better under {PRICE}?",
        "Directions from {PLACE} to {PLACE2} by metro",
        "My Flipkart account shows order {PHONE_LIKE_ORDER} as delivered but I never got it",
        "The OTP {OTP6} came 10 minutes late, the session had already expired",
        "Train {TRAIN}, PNR {PNR} - is it confirmed?",
        "Order #{PHONE_LIKE_ORDER} was cancelled automatically, why?",
        "HSN code {HSN} - what is the GST rate?",
        "Consumer number {BAD_AADHAAR} - the bill amount looks wrong",
        "Kindly process the claim {COMPLAINT} for {PRICE} raised on {DATE}",
        "My account was charged {PRICE} twice for order {ORDER_ID}",
        "Write a review of the hotel near {PLACE}, we stayed from {DATE} to {DATE}",
        "Which is a better SIP, {COMPANY} or {COMPANY2} mutual fund?",
    ],
    "hinglish": [
        "Mera order {ORDER_ID} abhi tak nahi aaya, refund kab milega?",
        "Bhai {PLACE} pe traffic kaisa hai abhi?",
        "{DATE} ko {PRICE} ka EMI kata, statement mein dikh nahi raha",
        "{COMPANY} ka share {PRICE} pe hai, lena chahiye kya?",
        "Invoice no {INVOICE} ka payment {PRICE} pending hai",
        "Transaction {UTR} fail hua par paise kat gaye",
        "PNR {PNR} confirm hua kya? {TRAIN} hai",
        "Tracking id {TRACKING}, courier kahan pahuncha?",
        "{SUPPORT_EMAIL} pe mail bhejna hai, format batao",
        "OTP {OTP4} aaya hai par app accept nahi kar raha",
        "Ticket number {BAD_AADHAAR} pe koi reply nahi aaya",
        "order #{PHONE_LIKE_ORDER} ka refund {PRICE} kab tak aayega?",
        "{COMPANY} ke customer care se baat karni hai, {TIME} baje tak khula hai?",
        "coupon {COUPON} lagaya par {PRICE} ka discount nahi mila",
    ],
}

TEMPLATE_RE = re.compile(r"\{([A-Z0-9_]+)\}")


def template_labels(t: str) -> set[str]:
    return {SLOT_LABEL[s] for s in TEMPLATE_RE.findall(t) if s in SLOT_LABEL}


def render(g: Gen, template: str, lang: str) -> tuple[str, list[dict], list[dict]]:
    ctx = {"person": g.person(), "person2": g.person(), "lang": lang}
    b = Builder()
    pos = 0
    for m in TEMPLATE_RE.finditer(template):
        b.text(template[pos:m.start()])
        SLOTS[m.group(1)](g, b, ctx)
        pos = m.end()
    b.text(template[pos:])
    return b.build(), b.entities, b.negatives


# ---------------------------------------------------------------------------------------------
# Dataset
# ---------------------------------------------------------------------------------------------

LANG_WEIGHT = {"en": 1.0, "hinglish": 1.3, "kn": 1.6, "hi": 1.6}  # per-template weights


def generate(n: int = N_MESSAGES, seed: int = SEED, hard_negative_share: float = HARD_NEGATIVE_SHARE) -> list[dict]:
    g = Gen(seed)
    n_neg = round(n * hard_negative_share)
    pos_templates = [(lang, i, t) for lang, ts in POSITIVE.items() for i, t in enumerate(ts)]
    neg_templates = [(lang, i, t) for lang, ts in HARD_NEGATIVE.items() for i, t in enumerate(ts)]
    counts = Counter({lab: 0 for lab in LABELS})
    records = []

    for _ in range(n - n_neg):
        # Balance label support: usually target the rarest label, sometimes pick freely.
        if g.r.random() < 0.7:
            low = min(counts.values())
            target = g.pick(sorted(lab for lab, c in counts.items() if c <= low + 2))
            cands = [x for x in pos_templates if target in template_labels(x[2])]
        else:
            cands = pos_templates
        lang, i, t = g.r.choices(cands, weights=[LANG_WEIGHT[c[0]] for c in cands])[0]
        tail_lang = "hinglish" if lang == "hinglish" else "en"
        if lang in TAILS and g.r.random() < 0.18:
            t = t + ("" if t[-1] in ".?!" else ".") + g.pick(TAILS[tail_lang])
        text, ents, negs = render(g, t, lang)
        counts.update(e["label"] for e in ents)
        records.append({"kind": "positive", "lang": lang, "template": f"pos-{lang}-{i}",
                        "text": text, "entities": ents, "negatives": negs})

    # Hard negatives: cover every template once, then sample.
    order = list(neg_templates)
    g.r.shuffle(order)
    while len(order) < n_neg:
        order.append(g.pick(neg_templates))
    for lang, i, t in order[:n_neg]:
        text, ents, negs = render(g, t, lang)
        records.append({"kind": "hard_negative", "lang": lang, "template": f"neg-{lang}-{i}",
                        "text": text, "entities": ents, "negatives": negs})

    g.r.shuffle(records)
    out = []
    for k, r in enumerate(records, 1):
        out.append({"id": f"syn-{k:04d}", **r})
    return out


def summary(records: list[dict]) -> str:
    kinds = Counter(r["kind"] for r in records)
    langs = Counter(r["lang"] for r in records)
    labels = Counter(e["label"] for r in records for e in r["entities"])
    negs = Counter(n["type"] for r in records for n in r["negatives"])
    lines = [f"{len(records)} messages: {dict(kinds)}", f"languages: {dict(langs)}", "gold entities:"]
    lines += [f"  {lab:<24}{labels[lab]:>4}" for lab in LABELS]
    lines.append(f"  {'total':<24}{sum(labels.values()):>4}")
    lines.append("distractor spans: " + ", ".join(f"{k}={v}" for k, v in negs.most_common()))
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate the synthetic DesiRedact evaluation set.")
    ap.add_argument("--n", type=int, default=N_MESSAGES)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args(argv)
    records = generate(args.n, args.seed)
    errs = [e for r in records for e in validate_record(r)]
    if errs:
        raise SystemExit("invalid gold spans:\n" + "\n".join(errs[:20]))
    save_jsonl(records, args.out)
    print(f"wrote {args.out}")
    print(summary(records))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
