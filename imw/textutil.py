"""Find emojis and words in message text (standard library only)."""
import re
import unicodedata

# ---------------------------------------------------------------- emojis

ZWJ = "‍"
TEXT_SELECTOR = "︎"
EMOJI_SELECTOR = "️"
KEYCAP = "⃣"


def _code_points(spec):
    """Expand "231A-231B 23F0" into a set of characters."""
    found = set()
    for part in spec.split():
        first, _, last = part.partition("-")
        found.update(map(chr, range(int(first, 16), int(last or first, 16) + 1)))
    return frozenset(found)


# Shown as emoji without help.
_DEFAULT_EMOJI = _code_points("""
    231A-231B 23E9-23EC 23F0 23F3 25FD-25FE 2614-2615 2648-2653 267F 2693
    26A1 26AA-26AB 26BD-26BE 26C4-26C5 26CE 26D4 26EA 26F2-26F3 26F5 26FA
    26FD 2705 270A-270B 2728 274C 274E 2753-2755 2757 2795-2797 27B0 27BF
    2B1B-2B1C 2B50 2B55
    1F004 1F0CF 1F18E 1F191-1F19A 1F1E6-1F1FF 1F201 1F21A 1F22F 1F232-1F236
    1F238-1F23A 1F250-1F251 1F300-1F320 1F32D-1F335 1F337-1F37C 1F37E-1F395
    1F398 1F39C-1F39D 1F3A0-1F3CA 1F3CF-1F3D3 1F3E0-1F3F2 1F3F4 1F3F8-1F3FA
    1F400-1F43E 1F440 1F442-1F4FC 1F4FF-1F548 1F54B-1F56E 1F571-1F572
    1F57A-1F586 1F588-1F589 1F58E-1F58F 1F591-1F5A4 1F5A6-1F5A7 1F5A9-1F5B0
    1F5B3-1F5BB 1F5BD-1F5C1 1F5C5-1F5D0 1F5D4-1F5DB 1F5DF-1F5E0 1F5E2
    1F5E4-1F5E7 1F5E9-1F5EE 1F5F0-1F5F2 1F5F4-1F5F9 1F5FB-1F64F 1F680-1F6CA
    1F6CC 1F6D0-1F6DF 1F6E6-1F6E8 1F6EA-1F6EF 1F6F1-1F6F2 1F6F4-1F6FF
    1F7E0-1F7EB 1F7F0 1F90C-1F9FF 1FA70-1FAFF
""")
# Emojis that need U+FE0F to be shown as one, but count with or without it.
_SYMBOL_EMOJI = _code_points("""
    2328 23CF 23ED-23EF 23F1-23F2 23F8-23FA 2600-2604 260E 2611 2618 261D 2620
    2622-2623 2626 262A 262E-262F 2638-263A 2640 2642 265F 2668 267B 267E 2692
    2694-2697 2699 269B-269C 26A0 26A7 26B0-26B1 26C8 26CF 26D1 26D3 26E9
    26F0-26F1 26F4 26F7-26F9 2702 2708-2709 270C-270D 270F 2712 2714 2716 271D
    2721 2733-2734 2744 2747 2763-2764 27A1 2B05-2B07 3297 3299
    1F170-1F171 1F17E-1F17F 1F202 1F237 1F321 1F324-1F32C 1F336 1F37D
    1F396-1F397 1F399-1F39B 1F39E-1F39F 1F3CB-1F3CE 1F3D4-1F3DF 1F3F3 1F3F5
    1F3F7 1F43F 1F441 1F4FD 1F549-1F54A 1F56F-1F570 1F573-1F579 1F587
    1F58A-1F58D 1F590 1F5A5 1F5A8 1F5B1-1F5B2 1F5BC 1F5C2-1F5C4 1F5D1-1F5D3
    1F5DC-1F5DE 1F5E1 1F5E3 1F5E8 1F5EF 1F5F3 1F5FA 1F6CB 1F6CD-1F6CF
    1F6E0-1F6E5 1F6E9 1F6F0 1F6F3
""")
# Ordinary typography: an emoji only when followed by U+FE0F.
_TYPOGRAPHIC = _code_points("""
    A9 AE 203C 2049 2122 2139 2194-2199 21A9-21AA 24C2 25AA-25AB 25B6 25C0
    25FB-25FC 2660 2663 2665-2666 2934-2935 3030 303D
""")
_SKIN_TONES = _code_points("1F3FB-1F3FF")
_REGIONAL = _code_points("1F1E6-1F1FF")
_TAGS = _code_points("E0020-E007F")
_NEEDS_SELECTOR = _SYMBOL_EMOJI | _TYPOGRAPHIC
_MIXED_HANDSHAKE = "\U0001faf1" + ZWJ + "\U0001faf2"
_HANDSHAKE = "\U0001f91d"


def _element(text, i):
    """Read one emoji (without its modifiers) at i: (base, end) or None."""
    if i >= len(text):
        return None
    char = text[i]
    following = text[i + 1:i + 2]
    if following == TEXT_SELECTOR:
        return None
    if char in _TYPOGRAPHIC:
        if following != EMOJI_SELECTOR:
            return None
    elif char in _SKIN_TONES or not (
            char in _DEFAULT_EMOJI or char in _SYMBOL_EMOJI):
        return None
    end = i + 1
    while end < len(text) and (text[end] == EMOJI_SELECTOR
                               or text[end] in _SKIN_TONES):
        end += 1
    return char, end


def _qualified(base):
    return base + EMOJI_SELECTOR if base in _NEEDS_SELECTOR else base


def extract_emojis(text):
    """Every emoji in text, in one canonical form each.

    ZWJ sequences, flags and keycaps are single emojis; skin tones are dropped;
    variation selectors are normalized.
    """
    found = []
    i = 0
    length = len(text or "")
    while i < length:
        char = text[i]
        if char in "0123456789#*":
            end = i + 1
            if text[end:end + 1] == EMOJI_SELECTOR:
                end += 1
            if text[end:end + 1] == KEYCAP:
                found.append(char + EMOJI_SELECTOR + KEYCAP)
                i = end + 1
                continue
            i += 1
            continue
        if char in _REGIONAL:
            # A lone regional indicator is not a flag.
            if text[i + 1:i + 2] and text[i + 1] in _REGIONAL:
                found.append(text[i:i + 2])
                i += 2
            else:
                i += 1
            continue
        element = _element(text, i)
        if element is None:
            i += 1
            continue
        base, i = element
        parts = [_qualified(base)]
        tags = i
        while tags < length and text[tags] in _TAGS:
            tags += 1
        if tags > i:  # subdivision flags such as England
            parts[0] += text[i:tags]
            i = tags
        while text[i:i + 1] == ZWJ:
            element = _element(text, i + 1)
            if element is None:
                break
            base, i = element
            parts.append(_qualified(base))
        emoji = ZWJ.join(parts)
        found.append(_HANDSHAKE if emoji == _MIXED_HANDSHAKE else emoji)
    return found


# ---------------------------------------------------------- Tapback text

# What a Tapback looks like when it arrives as an ordinary text message.
_TAPBACK_TEXT = re.compile(
    r"\s*(?:(?:Loved|Liked|Disliked|Laughed at|Emphasized|Questioned)"
    r"|Reacted .{1,40}? to|Removed .{1,40}? from)"
    r" (?:[“\"].*[”\"]"
    r"|an? (?:image|movie|attachment|audio message|photo|video|sticker"
    r"|location|link|contact))\s*",
    re.DOTALL)


def is_tapback_text(text):
    return bool(text) and _TAPBACK_TEXT.fullmatch(text) is not None


# ----------------------------------------------------------------- words

MINIMUM_LETTERS = 3

_STOP_WORDS = """
a about above after again against all also am an and any are aren't as at be
because been before being below between both but by can can't cannot could
couldn't did didn't do does doesn't doing don't down during each even ever few
for from further get got had hadn't has hasn't have haven't having he he'd
he'll he's her here here's hers herself him himself his how how's i i'd i'll
i'm i've if in into is isn't it it'd it'll it's its itself just let's me more
most mustn't my myself no nor not now of off on once one only or other ought
our ours ourselves out over own really same shan't she she'd she'll she's
should should've shouldn't so some still such than that that'd that'll that's
the their theirs them themselves then there there'd there'll there's these they
they'd they'll they're they've this those though through to too under until up
us very was wasn't we we'd we'll we're we've were weren't what what'd what'll
what's when when's where where'd where's which while who who'd who'll who's
whom why why'd why's will with won't would would've wouldn't y'all you you'd
you'll you're you've your yours yourself yourselves ain't could've might've
mightn't must've needn't
"""
_FILLERS = """
lol lmao lmfao rofl yeah yea yah yas yep yup yes nah nope ok okay okey kay bro
bruh dude like idk idc ikr imo tbh ngl btw omg omw wtf smh gonna wanna gotta
kinda sorta dunno lemme gimme ima imma cuz coz tho thru thx pls plz ya yall hmm
umm uhh huh aww ooh ohh yo
"""
# Everyday words that say nothing about how someone writes.
_GENERIC = """
gna gonna wanna gotta tryna finna boutta wait waiting need needs needed good
think thinks thinking thought know knows knew want wants wanted going goin goes
gone went come comes coming came get gets getting make makes made making take
takes took taking say says said tell told see seen saw look looks looking feel
feels give gave put let keep done doing try trying send sent thing things stuff
something anything nothing everything someone anyone everyone time today tonight
tomorrow yesterday day night morning now later soon already still actually
literally probably maybe definitely basically pretty well right sure much many
lot bit back way new first last next little big bad nice cool great fine thanks
thank sorry please hey hello mean means meant guys man yet though although
because cause always never sometimes anyway else around away off work
"""


def _with_bare_forms(words):
    return frozenset(words) | {word.replace("'", "") for word in words}


def _squeeze(word):
    return re.sub(r"(.)\1+", r"\1", word)


STOP_WORDS = _with_bare_forms(_STOP_WORDS.split())
FILLERS = frozenset(_FILLERS.split())
_SQUEEZED_FILLERS = frozenset(map(_squeeze, FILLERS))
# Kept apart from the fillers: squeezing "good" would also filter out "god".
GENERIC_WORDS = frozenset(_GENERIC.split())
# haha, ahahah, hehe, and so on
_LAUGHTER = re.compile(r"(?=[ha]*h)(?=[ha]*a)[ha]{3,}|(?=e*h)(?=h*e)[he]{3,}")

_URL = re.compile(
    r"(?:https?://|www\.)\S+"
    r"|\b(?:[a-z0-9-]+\.)+(?:com|org|net|edu|gov|io|co|ly|me|app|dev|ai|gg|tv"
    r"|us|uk|in|ca)\b(?:/\S*)?")
_EMAIL = re.compile(r"\S+@\S+")
_ATTACHMENT = re.compile(
    r"￼|<attached:[^>]*>"
    r"|\[(?:image|photo|video|audio|file|attachment)[^\]]*\]"
    r"|\S+\.(?:jpe?g|png|gif|heic|mov|mp4|m4a|caf|pdf|docx?|vcf|zip)\b"
    r"|\battachments?\b")


def _is_filler(word):
    if word in FILLERS or _LAUGHTER.fullmatch(word):
        return True
    squeezed = _squeeze(word)
    return squeezed in _SQUEEZED_FILLERS or re.fullmatch(
        r"(?:lo)+l|lmf?ao", squeezed) is not None


def _is_excluded(word):
    if word in STOP_WORDS or _is_filler(word):
        return True
    if word in GENERIC_WORDS:
        return True
    if not re.search(r"(.)\1\1", word):
        return False
    # "sooo", "goood", "waaait": only stretched words are shortened, so that
    # "too" is not "to".
    if _squeeze(word) in STOP_WORDS:
        return True
    return any(re.sub(r"(.)\1\1+", short, word) in GENERIC_WORDS
               for short in (r"\1", r"\1\1"))


def extract_words(text):
    """The meaningful words in a message, lowercased."""
    if not text or is_tapback_text(text):
        return []
    text = unicodedata.normalize("NFC", text).lower()
    text = re.sub("[‘’ʼ′]", "'", text)
    for pattern in (_ATTACHMENT, _EMAIL, _URL):
        text = pattern.sub(" ", text)
    # Combining marks stay, so that words in scripts that use them survive.
    text = "".join(
        c if c.isalnum() or c == "'" or unicodedata.category(c)[0] == "M"
        else " " for c in text)

    words = []
    for token in text.split():
        word = token.strip("'")
        if any(c.isalnum() and not c.isalpha() for c in word):
            continue  # numbers, and anything containing digits
        if _is_excluded(word):
            continue
        if word.endswith("'s"):
            word = word[:-2]
            if _is_excluded(word):
                continue
        if sum(c.isalpha() for c in word) >= MINIMUM_LETTERS:
            words.append(word)
    return words


# ----------------------------------------------------------------- names

# The word list that comes with macOS. Names in it are capitalized.
DICTIONARY_PATH = "/usr/share/dict/words"
MINIMUM_NAME_LETTERS = 2
# Endings that turn a dictionary word into a form the list may not have.
_PLURALS = (("s", ""), ("es", ""), ("ies", "y"))
_LATIN_ACCENTS = re.compile("[̀-ͯ]")


def _plain(word):
    """Lowercase, without Latin accents, so that "jose" matches "José"."""
    word = unicodedata.normalize("NFD", word.lower())
    return unicodedata.normalize("NFC", _LATIN_ACCENTS.sub("", word))


def _split_camel(chunk):
    """"vonQuibblina" -> ["von", "Quibblina"]; "XMLName" -> ["XML", "Name"]."""
    parts = []
    start = 0
    for i in range(1, len(chunk)):
        before, here, after = chunk[i - 1], chunk[i], chunk[i + 1:i + 2]
        if here.isupper() and (before.islower()
                               or before.isupper() and after.islower()):
            parts.append(chunk[start:i])
            start = i
    parts.append(chunk[start:])
    return parts


def name_tokens(name):
    """Every word a contact or group name is made of, lowercased.

    Symbols, digits and punctuation separate words, and camel case is split.
    Joined spellings ("vonquibblina", "jeanluc") are included too.
    """
    # Symbols go first: compatibility folding would turn "™" into letters.
    name = "".join(
        " " if unicodedata.category(c)[0] == "S" else c for c in name or "")
    name = re.sub("[‘’ʼ′]", "'", unicodedata.normalize("NFKC", name))

    def letters(c):
        return c.isalpha() or c == "'" or unicodedata.category(c)[0] == "M"

    pieces = set()
    for raw in name.split():
        pieces.add("".join(c for c in raw if letters(c)))
        for chunk in "".join(c if letters(c) else " " for c in raw).split():
            for part in [chunk] + _split_camel(chunk):
                pieces.add(part)
                pieces.add(part.replace("'", ""))
                pieces.update(part.split("'"))

    tokens = set()
    for piece in pieces:
        word = piece.strip("'").lower()
        if word.endswith("'s"):
            word = word[:-2]
        if sum(c.isalpha() for c in word) >= MINIMUM_NAME_LETTERS:
            tokens.add(word)
    return tokens


def _runs(word):
    return [len(match.group()) for match in re.finditer(r"(.)\1*", word)]


def _stretches(word, token):
    """Is word a drawn-out spelling of token ("zibbaaa", "samm")?

    Both must squeeze to the same letters. A doubled letter only counts at the
    end, so that a name "God" does not also take "good".
    """
    long, short = _runs(word), _runs(token)
    if any(m < n for m, n in zip(long, short)):
        return False
    return (long[-1] > short[-1]
            or any(m >= 3 and m > n for m, n in zip(long, short)))


class NameFilter:
    """Tells whether a word is (a form of) part of somebody's name."""

    def __init__(self, tokens=()):
        self._tokens = frozenset(map(_plain, tokens))
        self._squeezed = {}
        for token in self._tokens:
            if len(token) >= MINIMUM_LETTERS:
                self._squeezed.setdefault(_squeeze(token), []).append(token)

    def __contains__(self, word):
        word = _plain(word)
        if word.endswith("'s"):
            word = word[:-2]
        forms = {word, word.replace("'", "")}
        # A possessive typed without its apostrophe: "zibbas".
        forms |= {form[:-1] for form in forms
                  if form.endswith("s") and len(form) > MINIMUM_LETTERS}
        return any(
            form in self._tokens
            or any(_stretches(form, token)
                   for token in self._squeezed.get(_squeeze(form), ()))
            for form in forms)


def load_dictionary(path=DICTIONARY_PATH):
    """The ordinary (uncapitalized) words of a word list; None if unreadable."""
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            words = frozenset(
                line.strip() for line in handle if line[:1].islower())
    except OSError:
        return None
    return words or None


def is_ordinary(word, dictionary):
    return word in dictionary or any(
        word.endswith(ending) and word[:-len(ending)] + stem in dictionary
        for ending, stem in _PLURALS)
