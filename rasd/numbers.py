"""Reads a number the way hotel staff say it and returns its digits.

    "تسعمية وسبعة"  -> "907"      (one number, parts joined with "و")
    "ثلاثة تسعة خمسة" -> "395"      (digit by digit)
    "أحدعش صفر ثمانية" -> "1108"    (said in pieces: 11, 0, 8)

This is our own check on the AI model. The model reads the room number and also
quotes the words it read it from; this file re-reads that quote. If the two
readings differ, the report is flagged for a person to confirm.

The parser is strict on purpose: when it is not sure, it returns None. A wrong
room number is worse than a question to the supervisor.

To teach it a new spelling, add the word to one of the tables below.
Arabic only for now: Urdu number words are not covered.
"""

import re

from rasd.text import to_western_digits

# ---------------------------------------------------------------------------
# 1. Spelling. People write the same word in many ways ("أربعة", "اربعه").
#    normalise() rewrites text so that those spellings become identical.
#    Every word in the tables below is written in this normalised spelling.
# ---------------------------------------------------------------------------

_MARKS = re.compile("[ً-ْٰـ]")  # short vowels and the stretch mark
_SAME_LETTER = str.maketrans(
    {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي", "ئ": "ي", "ؤ": "و", "ة": "ه"}
)
_PUNCTUATION = re.compile(r"[^\w]+")


def normalise(text: str) -> str:
    """Western digits, one spelling per letter, no punctuation, single spaces."""
    text = to_western_digits(text)
    text = _MARKS.sub("", text)
    text = text.translate(_SAME_LETTER)
    return " ".join(_PUNCTUATION.sub(" ", text).split())


def contains_words(message: str, quote: str) -> bool:
    """True if the quoted words really appear in the message, as whole words."""
    quote = normalise(quote)
    message = f" {normalise(message)} "
    if not quote:
        return False
    # The quote may leave out a leading "و" that is glued to its first word.
    return f" {quote} " in message or f" و{quote} " in message


def contains_words_in_order(message: str, quote: str) -> bool:
    """True if every word of the quote is in the message, in the same order.

    Other words may stand between them: a model often quotes two parts of a
    message as one piece. A leading "و" (and) on a word is ignored.
    """

    def bare(word: str) -> str:
        return word[1:] if word.startswith("و") and len(word) > 1 else word

    wanted = [bare(word) for word in normalise(quote).split()]
    if not wanted:
        return False
    position = 0
    for word in normalise(message).split():
        if bare(word) == wanted[position]:
            position += 1
            if position == len(wanted):
                return True
    return False


# Short words Arabic writes glued to the front of the next word: "بدار المنارة" is
# "in Dar al-Manara". و and ف (and, so) may come before ب ل ك (in, to, like).
_GLUED = ("وب", "ول", "وك", "فب", "فل", "فك", "و", "ف", "ب", "ل", "ك")


def unglued(word: str) -> list[str]:
    """A word as written, and what it would be without a short word glued to its front.

    "بدار" gives "بدار" and "دار". "للمنارة" also gives "المنارة": after a glued
    ل the article is written without its alef.
    """
    forms = [word]
    for short in _GLUED:
        rest = word[len(short) :]
        if word.startswith(short) and rest:
            forms.append(rest)
            if short.endswith("ل") and rest.startswith("ل"):
                forms.append("ا" + rest)
    return forms


def contains_name(message: str, name: str) -> bool:
    """True if every word of a name (a hotel, a person) is in the message, in the same order.

    The model returns a name bare, but a message often glues a short word to its
    front ("بدار المنارة", "ليوسف"), so a word of the message also counts without
    that short word.
    """
    wanted = normalise(name).split()
    if not wanted:
        return False
    position = 0
    for word in normalise(message).split():
        if wanted[position] in unglued(word):
            position += 1
            if position == len(wanted):
                return True
    return False


# The words for each numbered place, as normalise() writes them, without "ال" or a glued short word.
PLACE_WORDS = {
    "room": {"غرفه", "روم", "room", "جناح", "کمرہ", "کمره"},
    "floor": {"دور", "طابق", "floor", "منزل", "فلور"},
    "elevator": {"مصعد", "اصنصير", "اسانسير", "لفت", "لفٹ", "elevator", "lift"},
}
# Words that may stand between the place word and its number: "غرفة رقم 412", "کمرہ نمبر 412".
_NUMBER_LABELS = {"رقم", "رقمها", "رقمه", "نمبر", "no", "number", "num"}


# Words that, right after a number, show it counts time or people, not a place: "من 5 ساعات", "4 حجاج".
_COUNT_WORDS = set(
    "ساعه ساعات ساعتين دقيقه دقيقتين دقايق دقائق ثانيه ثواني يوم يومين ايام ليله ليالي اسبوع اسابيع "
    "شهر شهور سنه سنين مرات حاج حاجه حجاج حجاجنا حاجات شخص شخصين اشخاص نفر انفار ناس".split()
) | {  # Hajj counting words (owner's decision 116), and Urdu ones: bag, card, chair, meal, time
    normalise(word) for word in (
        "شنطة شنط حقيبة حقائب كرتون كراتين وجبة وجبات باص باصات حافلة حافلات بطاقة بطايق بطاقات "
        "كرسي كراسي سوار أساور مرات ساعة "
        "بیگ بیگز تھیلا تھیلے کارڈ کارڈز کرسی کرسیاں دفعہ "
        "گھنٹے گھنٹہ منٹ دن بجے حاجی لوگ بندے کھانا کھانے "  # owner's decision 117
        # A plural place word after a number makes it a count, never a location (decision 126): "3 غرف".
        "غرف أدوار طوابق مصاعد اصنصيرات اسانسيرات کمرے rooms floors elevators lifts"
    ).split()
}


def _is_word_of(word: str, words: set) -> bool:
    """True if the word, without a glued short word or "ال", is one of the words."""
    for form in unglued(word.lower()):
        if form in words or (form.startswith("ال") and form[2:] in words):
            return True
    return False


def _is_place_word(word: str, kind: str) -> bool:
    return _is_word_of(word, PLACE_WORDS[kind])


# Words glued to the front of a spoken number: "بخمس", "لثلاث", "بالثالث".
_GLUED_TO_NUMBER = ("بال", "لل", "كال", "فال", "ب", "ل", "ك", "ف")
# "مية" alone is water in the dialect ("ما في مية"); it is a hundred inside a longer number, or right after
# a place word ("غرفة مية"), where it is read as 100 and must be confirmed by a person (owner's decision 119).
_WATER = {"ميه", "مية"}
# Only these exact phrases mean "again" (owner's decision 127): "مرة ثانية", "مره ثانيه", "ثاني مرة",
# "مرة ثالثة", as normalise() writes them. "مرة" alone means "very" in Hijazi and Gulf Arabic.
_AGAIN = {("مره", "ثانيه"), ("ثاني", "مره"), ("مره", "ثالثه")}


def _number_word(word: str) -> str | None:
    """The word as the number parser knows it ("بخمس" gives "خمس"), or None if it is not a number word."""
    for form in (word, *(word[len(g):] for g in _GLUED_TO_NUMBER if word.startswith(g) and len(word) > len(g))):
        if form.isdigit():
            return None
        if form == "و" or form in _FIRST_OF_TEEN or form in _TEN_WORDS or form in _HUNDRED_WORDS:
            return form
        if form in _THOUSAND_WORDS or _look_up(form) is not None:
            return form
    return None


def _numbers_in(message: str) -> list[tuple[str, str, str, bool]]:
    """Every number in the message, written in digits or said in words: (its digits, the word right
    before it with "رقم" skipped, the word right after it, whether a person must confirm it).
    Glued words count: "بغرفه412", "5ساعات"."""
    words = normalise(message).split()

    def before(i: int) -> str:
        if i > 1 and words[i - 1].lower() in _NUMBER_LABELS:
            return words[i - 2]
        return words[i - 1] if i > 0 else ""

    found, i = [], 0
    while i < len(words):
        parts = re.fullmatch(r"(\D*?)([0-9]+)(\D*)", words[i])
        if parts:
            glued_before, digits, glued_after = parts.groups()
            after = glued_after or (words[i + 1] if i + 1 < len(words) else "")
            found.append((digits, glued_before or before(i), after, False))
            i += 1
            continue
        end = i
        while end < len(words) and _number_word(words[end]) is not None:
            end += 1
        said = [_number_word(word) for word in words[i:end]]
        taken = next((k for k in range(len(said), 0, -1) if said[0] != "و" and spoken_number(" ".join(said[:k]))), 0)
        if not taken:
            i += 1
            continue
        after = words[i + taken] if i + taken < len(words) else ""
        alone = said[0] if taken == 1 else None
        after_place = any(before(i) and _is_place_word(before(i), place) for place in PLACE_WORDS)
        word_before_run = words[i - 1] if i > 0 else ""
        again = taken == 1 and not after_place and (
            (word_before_run.removeprefix("و"), words[i]) in _AGAIN or (words[i].removeprefix("و"), after) in _AGAIN
        )
        if alone in _WATER and after_place:
            found.append(("100", before(i), after, True))  # "غرفة مية": a hundred, for a person to confirm
        elif alone not in _WATER and not again:
            found.append((spoken_number(" ".join(said[:taken])), before(i), after, False))
        i += taken
    return found


# A message of at most this many words is shorthand: the problem and the number ("مكيف 518").
_SHORTHAND_WORDS = 4


def place_number_confirmed(message: str, number: str, kind: str) -> bool:
    """The owner's ALLOW list (decision 126). A room, floor or elevator number is confirmed only when it
    is the only number in the message (digits or spoken words), no count or time word follows it, it is
    next to no place word of another kind, and one of these holds:
      a. it comes right after a singular place word of the same kind: "غرفة 412", "کمرہ نمبر 412";
      b. it comes right before one, in Urdu order: "3 منزل", "2 لفٹ";
      c. the whole message is shorthand, at most four words: "مكيف 518".
    Every other case goes to the supervisor.
    """
    if not number or kind not in PLACE_WORDS:
        return False
    found = _numbers_in(message)
    if {digits for digits, _, _, _ in found} != {number}:
        return False
    allowed = len(normalise(message).split()) <= _SHORTHAND_WORDS  # c
    for _, word_before, word_after, must_confirm in found:
        if must_confirm or (word_after and _is_word_of(word_after, _COUNT_WORDS)):
            return False
        for word in (word_before, word_after):
            if word and any(_is_place_word(word, other) for other in PLACE_WORDS if other != kind):
                return False
        allowed = allowed or _is_place_word(word_before, kind) or _is_place_word(word_after, kind)  # a, b
    return allowed


def contains_number(message: str, number: str) -> bool:
    """True if the message has exactly this number written in digits.

    Arabic and Urdu digits count. "907" is not found inside "1907".
    """
    return number in re.findall(r"[0-9]+", to_western_digits(message))


# ---------------------------------------------------------------------------
# 2. The number words.
# ---------------------------------------------------------------------------

_UNITS = {
    0: "صفر زيرو",
    1: "واحد واحده وحده",
    2: "اثنين اثنان اثنتين ثنين ثنتين اتنين تنين تنتين",
    3: "ثلاثه ثلاث ثلاته تلاته تلات تلاثه",
    4: "اربعه اربع",
    5: "خمسه خمس",
    6: "سته ست",
    7: "سبعه سبع",
    8: "ثمانيه ثماني ثمان تمانيه تماني تمان",
    9: "تسعه تسع",
}

# 11 to 19 have many dialect spellings. Each one is a beginning plus an ending:
# "خمسط" + "عش" = "خمسطعش", "خمست" + "اشر" = "خمستاشر".
_TEEN_BEGINNINGS = {
    11: "احد حد ايد اد",
    12: "اثن ثن طن اطن تن اتن",
    13: "ثلاثط ثلاثت ثلاث ثلاتط ثلاط ثلط ثلتط ثلت تلاتط تلات تلاط تلط تلتط تلت",
    14: "اربعط اربعت اربط ربعط ربعت",
    15: "خمسط خمست خمصط خمصت",
    16: "ستط ستت ست سط",
    17: "سبعط سبعت سبط",
    18: "ثمانط ثمانت ثمنط ثمنت ثمط تمانط تمانت تمنط تمنت تمط",
    19: "تسعط تسعت تسط",
}
TEEN_ENDINGS = "عش عشر اشر اعش اعشر".split()  # the commonest ending comes first


def teen_spellings() -> dict[int, list[str]]:
    """The words for 11 to 19 with the commonest ending: 15 -> ["خمسطعش", "خمستعش", ...].

    The prompt in understand.py shows this list to the model, so a spelling added
    to _TEEN_BEGINNINGS is learned by our parser and by the model together.
    """
    return {
        value: [beginning + TEEN_ENDINGS[0] for beginning in beginnings.split()]
        for value, beginnings in _TEEN_BEGINNINGS.items()
    }

_TENS = {
    20: "عشرين عشرون",
    30: "ثلاثين ثلاثون ثلاتين تلاتين تلاثين",
    40: "اربعين اربعون",
    50: "خمسين خمسون",
    60: "ستين ستون",
    70: "سبعين سبعون",
    80: "ثمانين ثمانون تمانين",
    90: "تسعين تسعون",
}

# 300 to 900 are also a beginning plus an ending: "تسع" + "ميه" = "تسعميه".
_HUNDRED_BEGINNINGS = {
    300: "ثلاث ثلات ثلث تلات تلت",
    400: "اربع ربع",
    500: "خمس خمص",
    600: "ست",
    700: "سبع",
    800: "ثمان ثماني ثمن تمان تماني تمن",
    900: "تسع",
}
HUNDRED_ENDINGS = "ميه مايه ميت".split()  # the commonest ending comes first
_HUNDREDS = {100: "ميه مايه ميت", 200: "ميتين ميتان مايتين مايتان"}


def hundred_spellings() -> dict[int, list[str]]:
    """The words for 100 to 900 with the commonest ending: 600 -> ["ستمية"], 300 -> ["ثلاثمية", ...].

    They are written the way people write them, with "ة" at the end. The prompt in
    understand.py shows this list to the model, like the list for 11 to 19.
    """
    words = {value: spellings.split() for value, spellings in _HUNDREDS.items()}
    for value, beginnings in _HUNDRED_BEGINNINGS.items():
        words[value] = [beginning + HUNDRED_ENDINGS[0] for beginning in beginnings.split()]
    return {value: [as_written(word) for word in words[value]] for value in sorted(words)}


def as_written(word: str) -> str:
    """Our tables spell a final "ة" as "ه". This gives the usual spelling back: "ميه" -> "مية"."""
    return word[:-1] + "ة" if word.endswith("ه") else word

_THOUSANDS = {1000: "الف", 2000: "الفين الفان"}

# "the second", "the fifth": used for floors and elevators.
_ORDINALS = {
    1: "اول اولي حادي",
    2: "ثاني ثانيه تاني تانيه",
    3: "ثالث ثالثه ثالت تالت تالته",
    4: "رابع رابعه",
    5: "خامس خامسه",
    6: "سادس سادسه ساتت",
    7: "سابع سابعه",
    8: "ثامن ثامنه تامن تامنه",
    9: "تاسع تاسعه",
    10: "عاشر عاشره",
}

# Words that name the place. They may sit next to the number and are skipped.
_PLACE_WORDS = set(
    "غرفه الغرفه غرفت رقم نمره روم مصعد المصعد اصنصير الاصنصير اسانسير الاسانسير "
    "دور الدور طابق الطابق جناح الجناح کمرہ کمره نمبر لفٹ منزل".split()
)

# Two-word forms: "خمس مية" (500), "ثلاث آلاف" (3000), "أربعة عشر" (14).
_HUNDRED_WORDS = {"ميه", "مايه"}
_THOUSAND_WORDS = {"الاف", "تالاف", "تلاف"}
_TEN_WORDS = {"عشر", "عشره"}
_FIRST_OF_TEEN = {"احد": 1, "احدي": 1, "اثنا": 2, "اثني": 2}  # "أحد عشر", "اثنا عشر"


def _build_word_table() -> dict[str, tuple[str, int]]:
    """One lookup table: word -> (kind, value). Kinds: unit, teen, tens, hundred, thousand, ordinal."""
    table: dict[str, tuple[str, int]] = {}

    def add(kind: str, value: int, words) -> None:
        for word in words:
            if table.get(word, (kind, value)) != (kind, value):
                raise ValueError(f"numbers.py: the word '{word}' is listed with two different meanings")
            table[word] = (kind, value)

    for value, words in _UNITS.items():
        add("unit", value, words.split())
    add("teen", 10, ["عشره", "عشر"])
    for value, beginnings in _TEEN_BEGINNINGS.items():
        add("teen", value, [b + e for b in beginnings.split() for e in TEEN_ENDINGS])
    for value, words in _TENS.items():
        add("tens", value, words.split())
    for value, words in _HUNDREDS.items():
        add("hundred", value, words.split())
    for value, beginnings in _HUNDRED_BEGINNINGS.items():
        add("hundred", value, [b + e for b in beginnings.split() for e in HUNDRED_ENDINGS])
    for value, words in _THOUSANDS.items():
        add("thousand", value, words.split())
    for value, words in _ORDINALS.items():
        add("ordinal", value, words.split())
    return table


_WORDS = _build_word_table()


# ---------------------------------------------------------------------------
# 3. Reading.
#    Step A: turn each word into a part: (kind, value, joined).
#            "joined" means the word was linked with "و" to the word before it.
#    Step B: parts linked with "و" are ADDED:        تسعمية + و سبعة   = 907
#    Step C: parts said side by side are JOINED:     "11" "0" "8"      = 1108
# ---------------------------------------------------------------------------


def _look_up(word: str):
    """Returns (kind, value, joined) for one word, or None if it is not a number word."""
    if word.isdigit():
        return ("digits", word, False)
    if word in _WORDS:
        return (*_WORDS[word], False)
    # Try without a leading "و" (and), then without a leading "ال" (the).
    for prefix, joined in (("و", True), ("ال", False), ("وال", True)):
        rest = word[len(prefix):]
        if word.startswith(prefix) and rest in _WORDS:
            return (*_WORDS[rest], joined)
    return None


def _to_parts(words: list[str]):
    """Step A. Returns a list of (kind, value, joined), or None on an unknown word."""
    parts = []
    joined_by_lone_and = False
    i = 0
    while i < len(words):
        word = words[i]
        following = words[i + 1] if i + 1 < len(words) else ""
        i += 1
        if word in _PLACE_WORDS:
            continue
        if word == "و":
            joined_by_lone_and = True
            continue

        if word in _FIRST_OF_TEEN and following in _TEN_WORDS:
            part = ("teen", 10 + _FIRST_OF_TEEN[word], False)
            i += 1
        else:
            part = _look_up(word)
            if part is None:
                return None
            kind, value, joined = part
            if kind == "unit" and value >= 3 and following in _HUNDRED_WORDS:
                part = ("hundred", value * 100, joined)
                i += 1
            elif kind == "unit" and value >= 3 and following in _THOUSAND_WORDS:
                part = ("thousand", value * 1000, joined)
                i += 1
            elif kind in ("unit", "ordinal") and value >= 1 and following in _TEN_WORDS:
                part = ("teen" if kind == "unit" else "ordinal", 10 + value, joined)
                i += 1

        kind, value, joined = part
        parts.append((kind, value, joined or joined_by_lone_and))
        joined_by_lone_and = False
    return parts


def _add_up(group):
    """Step B. Adds the parts of one group. Returns (digits, is_round, size) or None.

    is_round is True for a bare "400" or "1000": the rest of the number may follow
    without "و". size is the smallest part (100 or 1000) so we know what still fits.
    """
    kinds = [kind for kind, _ in group]
    if "digits" in kinds or "ordinal" in kinds:
        return (str(group[0][1]), False, 0) if len(group) == 1 else None
    if len(set(kinds)) != len(kinds):
        return None  # the same kind twice, like "خمسة وستة", is not one number
    if "teen" in kinds and ("unit" in kinds or "tens" in kinds):
        return None
    total = sum(value for _, value in group)
    is_round = all(kind in ("hundred", "thousand") for kind in kinds)
    size = 100 if "hundred" in kinds else 1000
    return (str(total), is_round, size)


def spoken_number(words: str) -> str | None:
    """The digits of a spoken number, or None if the words are not one clear number."""
    parts = _to_parts(normalise(words).split())
    if not parts:
        return None

    # Split into groups: a part that is not joined with "و" starts a new group.
    groups = []
    for kind, value, joined in parts:
        if joined and groups:
            groups[-1].append((kind, value))
        else:
            groups.append([(kind, value)])
    if any(kind == "ordinal" for kind, _, _ in parts) and len(groups) != 1:
        return None  # "the fifth" stands alone

    # Step C: join the groups, left to right.
    result = ""
    last_is_round, last_size, last_digits = False, 0, ""
    for group in groups:
        added = _add_up(group)
        if added is None:
            return None
        digits, is_round, size = added
        if last_is_round and group[0][0] != "digits" and int(digits) < last_size:
            # "تسعمية خمسطعش": the "و" was dropped, so 900 and 15 make 915.
            digits = str(int(last_digits) + int(digits))
            result = result[: -len(last_digits)]
        result += digits
        last_is_round, last_size, last_digits = is_round, size, digits
    return result
