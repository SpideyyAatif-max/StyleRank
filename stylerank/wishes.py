"""What does the shopper want? Turns typed words into choices this catalogue really has.

This works without a language model. With one, only the reading of the sentence changes: its words still go through
the Vocabulary below, so a type or colour that the shop does not have can never slip through.
"""
import re
from dataclasses import asdict, dataclass, field, replace

BANDS = {"low": 1, "middle": 2, "high": 3}
AUDIENCES = ("women", "men", "girls", "boys", "kids", "baby")

# Shoppers' words for product types, as the catalogue may call them. Names it does not have are ignored.
TYPE_WORDS = {
    "gown": ["dress"], "frock": ["dress"], "sundress": ["dress"], "shirt dress": ["dress"], "t-shirt dress": ["dress"],
    "sweater dress": ["dress"], "dress shirt": ["shirt"], "tee": ["t-shirt"], "tshirt": ["t-shirt"],
    "jumper": ["sweater"], "pullover": ["sweater"], "sweatshirt": ["sweater", "hoodie"], "knitwear": ["sweater", "cardigan"],
    "pants": ["trousers"], "trouser": ["trousers"], "jeans": ["trousers"], "chinos": ["trousers"], "slacks": ["trousers"],
    "tank top": ["vest top"], "vest": ["vest top", "tailored waistcoat", "outdoor waistcoat"], "camisole": ["vest top"], "parka": ["jacket", "coat"], "puffer": ["jacket"],
    "suit": ["blazer", "jacket", "trousers", "tailored waistcoat"], "legging": ["leggings"], "tights": ["tights", "underwear tights"],
    "swimwear": ["swimsuit", "bikini top", "swimwear bottom", "swimwear set"], "bikini": ["bikini top", "swimwear bottom"],
    "trainer": ["sneakers"], "heels": ["pumps", "heeled sandals", "heels", "wedge"], "handbag": ["bag"], "purse": ["bag"],
    "shoe": ["sneakers", "boots", "sandals", "pumps", "ballerinas", "flat shoe", "flat shoes", "other shoe", "heeled sandals",
             "heels", "wedge", "slippers", "flip flop", "bootie", "moccasins"],
    "dress shoe": ["pumps", "flat shoe", "flat shoes", "other shoe"], "beanie": ["hat"], "jumpsuit": ["jumpsuit"],
    "underwear": ["underwear bottom", "bra", "underwear body", "underwear set"], "jewellery": ["earring", "necklace", "bracelet", "ring"],
    "jewelry": ["earring", "necklace", "bracelet", "ring"], "pajama": ["pyjama set", "pyjama bottom", "pyjama jumpsuit"],
    "pyjama": ["pyjama set", "pyjama bottom", "pyjama jumpsuit"],
}
# Named so that "the shop has no coats" can be said, instead of showing something else.
BASIC_TYPES = """dress skirt trousers shorts shirt blouse top t-shirt sweater cardigan hoodie jacket coat blazer waistcoat
    leggings tights sock boot sneakers sandals bra hat cap scarf glove belt bag tie swimsuit bikini necklace earring bracelet
    ring watch umbrella sunglasses backpack wallet cape poncho kimono robe""".split()
# These say more than the type they map to, so they also stay in the style.
KEEP_IN_STYLE = {"jeans": "denim", "chinos": "chinos", "parka": "parka", "puffer": "padded", "sundress": "summer",
                 "sweatshirt": "sweatshirt", "gown": "evening"}
COLOUR_WORDS = {
    "navy": ["dark blue"], "gray": ["grey"], "charcoal": ["dark grey"], "cream": ["off white", "light beige"],
    "ivory": ["off white"], "burgundy": ["dark red"], "maroon": ["dark red"], "khaki": ["greenish khaki"],
    "olive": ["greenish khaki", "dark green"], "tan": ["beige", "light beige", "dark beige"], "nude": ["beige", "light beige"],
    "camel": ["beige", "dark beige", "yellowish brown"], "lilac": ["light purple", "purple"], "violet": ["purple"],
    "lavender": ["light purple"], "teal": ["turquoise", "dark turquoise"], "mint": ["light green"], "golden": ["gold"],
    "mustard": ["dark yellow", "yellowish brown"], "rose": ["pink", "light pink"],
}
BASIC_COLOURS = set("black white grey blue red green yellow orange pink purple brown beige turquoise gold silver bronze".split())
AUDIENCE_WORDS = {
    "women": "women woman womens women's ladies lady female her wife girlfriend mother mom mum mama sister aunt grandmother",
    "men": "men man mens men's male him his husband father dad brother uncle grandfather guy guys gentleman",
    "girls": "girl girls girl's daughter niece", "boys": "boy boys boy's son nephew",
    "kids": "kid kids kid's child children children's toddler", "baby": "baby babies baby's newborn infant",
}
AUDIENCE_OF = {word: audience for audience, words in AUDIENCE_WORDS.items() for word in words.split()}
# Which sections of the shop are for whom. "Contemporary" is H&M menswear, "Divided" and "Mama" are womenswear.
SECTIONS = (("baby", r"baby|newborn"), ("girls", r"girl"), ("boys", r"boy"), ("kids", r"kid|child|teen"),
            ("men", r"\bmens?\b|\bmen's|contemporary"), ("women", r"women|ladies|divided|mama|h&m\+"))
NOT_FOR = {
    None: {"baby", "girls", "boys", "kids"},  # grown-up clothes, unless the shopper says otherwise
    "women": {"men", "baby", "girls", "boys", "kids"}, "men": {"women", "baby", "girls", "boys", "kids"},
    "girls": {"men", "women", "boys", "baby"}, "boys": {"men", "women", "girls", "baby"},
    "kids": {"men", "women", "baby"}, "baby": {"men", "women", "girls", "boys", "kids"},
}
NEGATIONS = set("not no without except avoid hate never don't dont doesn't isn't nothing non".split())
AFTER_NEGATION = set("a an the in or and any too very like want anything wear wearing of".split())
FILLER = set("""a about all also am an and any anything are around as at avoid be been best bit but buy by can clothes clothing
    colour colours color colors could do does don't dont else find for from get give go going good got great hate have hello help hey hi
    how i i'd i'm if in instead is isn't it it's its just like look looking looks love make maybe me mine more my need new nice no not
    nothing of off ok okay on one ones only or other others our out outfit outfits piece pieces please pick picks prefer really
    recommend show some someone something somewhere sort suggest thank thanks that the their them then there these they thing things
    this those to too try under up us very want wants was we wear wearing were what what's when where which who will with
    without would you your people person gift present different another really same price priced prices costs cost money
    point points pts pt budget cheap cheaper cheapest affordable inexpensive expensive pricey costly luxury premium
    reasonable reasonably mid-range midrange mid range high-end end splurge bargain below less than max maximum over above matter
    matters actually either neither rather maybe perhaps still now today day thing""".split())

STOP = "zzstop"
MORE = re.compile(r"\b(something else|anything else|show (me )?(some )?(more|others)|more (options|picks|like (this|these|that))|"
                  r"other (ones|options|picks)|different (ones|options|picks)|what else|next)\b", re.I)
POINTS = re.compile(r"(\d+(?:\.\d+)?)\s*(?:points?|pts?)\b", re.I)
MONEY = re.compile(r"[$€£₹]\s*\d|\d\s*(?:[$€£₹]|dollars?|euros?|pounds?|usd|eur|gbp|rs\b|pkr|rupees?|bucks)|"
                   r"\b(?:under|below|less than|max(?:imum)?|up to)\s+\d+(?!\s*(?:\d|\.|points?|pts?))", re.I)


@dataclass(frozen=True)
class Reading:
    """The request in the shopper's words, before it meets the catalogue."""
    types: tuple[str, ...] = ()
    avoid_types: tuple[str, ...] = ()
    colours: tuple[str, ...] = ()
    avoid_colours: tuple[str, ...] = ()
    bands: tuple[int, ...] = ()
    audience: str | None = None
    style: str = ""
    max_points: float | None = None
    clear: bool = True  # False: nothing here says what to look for


@dataclass(frozen=True)
class Wanted:
    """The request in the catalogue's terms. Everything here can be used as a filter."""
    type_ids: tuple[int, ...] = ()
    avoid_type_ids: tuple[int, ...] = ()
    colour_ids: tuple[int, ...] = ()
    avoid_colour_ids: tuple[int, ...] = ()
    bands: tuple[int, ...] = ()
    audience: str | None = None
    style: str = ""
    max_points: float | None = None
    missing: tuple[str, ...] = field(default=(), compare=False)  # asked for, but not in this shop

    def as_dict(self) -> dict:
        return {name: value for name, value in asdict(self).items() if value not in ((), None, "")}


def words_of(text: str) -> list[str]:
    text = re.sub(r"\bt[ -]?shirt", "t-shirt", text.lower().replace("’", "'"))
    return re.findall(r"[a-z0-9]+(?:['-][a-z0-9]+)*", text)


def singular(word: str) -> str:
    if word in ("shorts", "pants", "jeans", "chinos", "slacks", "heels", "tights", "trousers", "leggings"):
        return word  # "short" and "short dress" mean something else
    if re.search(r"(ss|sh|ch|x|z)es$", word):
        return word[:-2]
    if word.endswith("ies") and len(word) > 4:
        return word[:-3] + "y"
    return word[:-1] if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3 else word


def phrase(text: str) -> tuple[str, ...]:
    return tuple(singular(word) for word in words_of(text))


class Vocabulary:
    """The product types, colours and sections of this catalogue, and the everyday words that lead to them."""

    def __init__(self, types: list[tuple[int, str]], colours: list[tuple[int, str]], departments: list[tuple[int, str]]):
        self.type_names, self.colour_names = dict(types), dict(colours)
        self.departments_for = {audience: [d for d, section in departments if self.section_audience(section) in hidden]
                                for audience, hidden in NOT_FOR.items()}  # the ones to leave out
        self._types: dict[tuple, set[int]] = {}
        for type_id, name in types:
            # "Jumpsuit/Playsuit" answers to both names.
            for part in {name, *name.split("/")}:
                self._types.setdefault(phrase(part), set()).add(type_id)
        named = dict(self._types)
        self._known_types = {phrase(word) for word in (*TYPE_WORDS, *BASIC_TYPES)} | set(named)
        for word, targets in TYPE_WORDS.items():
            found = set().union(*(named.get(phrase(target), set()) for target in targets))
            if found:
                self._types.setdefault(phrase(word), set()).update(found)
        self._colours: dict[tuple, set[int]] = {}
        for colour_id, name in colours:
            words = phrase(name)
            self._colours.setdefault(words, set()).add(colour_id)
            for word in words:
                if word in BASIC_COLOURS:  # "blue" also finds light and dark blue
                    self._colours.setdefault((word,), set()).add(colour_id)
        exact = dict(self._colours)
        for word, targets in COLOUR_WORDS.items():
            found = set().union(*(exact.get(phrase(target), set()) for target in targets))
            if found:
                self._colours.setdefault((word,), set()).update(found)
        self._known_colours = {(word,) for word in BASIC_COLOURS | set(COLOUR_WORDS)} | set(self._colours)

    @staticmethod
    def section_audience(section: str) -> str | None:
        return next((audience for audience, pattern in SECTIONS if re.search(pattern, section.lower())), None)

    def types(self, text: str) -> set[int]:
        return self._types.get(phrase(text), set())

    def colours(self, text: str) -> set[int]:
        return self._colours.get(phrase(text), set())

    def longest(self, words: list[str], start: int) -> tuple[str, int] | None:
        """The longest type or colour that starts here: its kind, and how many words it has."""
        for length in (3, 2, 1):
            part = tuple(singular(word) for word in words[start:start + length])
            if len(part) == length:
                if part in self._known_types:
                    return "type", length
                if part in self._known_colours:
                    return "colour", length
        return None

    def mentions(self, text: str) -> tuple[set[int], set[int]]:
        """Every type and colour a text talks about. Used to check what a language model wrote."""
        words, types, colours, at = words_of(text), set(), set(), 0
        while at < len(words):
            found = self.longest(words, at)
            if found:
                part = " ".join(words[at:at + found[1]])
                types |= (self.types(part) or {0}) if found[0] == "type" else set()
                colours |= (self.colours(part) or {0}) if found[0] == "colour" else set()
            at += found[1] if found else 1
        return types, colours

    def resolve(self, reading: Reading) -> Wanted:
        missing, style = [], [reading.style]

        def ids(words, look_up):
            result = set()
            for word in words:
                found = look_up(word)
                result |= found
                if not found:
                    missing.append(word)
                style.extend(KEEP_IN_STYLE[w] for w in phrase(word) if w in KEEP_IN_STYLE)
            return result
        types, colours = ids(reading.types, self.types), ids(reading.colours, self.colours)
        avoid_types = set().union(*map(self.types, reading.avoid_types)) - types
        avoid_colours = set().union(*map(self.colours, reading.avoid_colours)) - colours
        text = " ".join(dict.fromkeys(" ".join(style).split()))
        return Wanted(tuple(sorted(types)), tuple(sorted(avoid_types)), tuple(sorted(colours)), tuple(sorted(avoid_colours)),
                      tuple(sorted(reading.bands)), reading.audience, text, reading.max_points, tuple(dict.fromkeys(missing)))


def _bands(text: str, before: tuple[int, ...]) -> tuple[int, ...] | None:
    text = text.lower()
    if re.search(r"\b(price|money|cost)\b.{0,12}\b(doesn't|does not|don't|no|not)\b.{0,8}\b(matter|object|issue)|any price", text):
        return ()
    if re.search(r"\b(not|isn't|nothing|without being|don't want).{0,12}\b(expensive|pricey|costly)|\b(affordable|reasonabl[ey])\b", text):
        return (1, 2)
    if re.search(r"\bcheaper|less expensive|lower price", text):
        return tuple(b for b in (1, 2, 3) if b < max(before)) if before and max(before) > 1 else (1,)
    if re.search(r"\b(not|nothing|isn't).{0,8}\bcheap\b", text):
        return (2, 3)
    if re.search(r"\b(cheap(est)?|inexpensive|bargain|low(est)? price|(on a|low|small|tight) budget|budget)\b", text):
        return (1,)
    if re.search(r"\b(mid-?range|mid range|middle price|moderate(ly)? price)", text):
        return (2,)
    if re.search(r"\b(luxury|premium|high-?end|expensive|splurge|higher price)\b", text):
        return (3,)
    return None


def _one_message(text: str, vocabulary: Vocabulary, before: Reading) -> Reading:
    words, at, negated = words_of(re.sub(r"[.!?;]+(?=\s|$)|\bbut\b", " __stop__ ", text).replace("__stop__", STOP)), 0, False
    found = {"type": [], "colour": [], "not type": [], "not colour": []}
    style, audience = [], None
    while at < len(words):
        if words[at] == STOP:  # "I don't like black. Jeans please": the second sentence is a wish
            negated, at = False, at + 1
            continue
        word, known = words[at], vocabulary.longest(words, at)
        if known:
            kind, length = known
            found[("not " if negated else "") + kind].append(" ".join(words[at:at + length]))
            at += length
            continue
        if word in NEGATIONS:
            negated = True
        elif word not in AFTER_NEGATION:
            negated = False
        if word in AUDIENCE_OF:
            audience = AUDIENCE_OF[word]
        elif word not in FILLER and word not in NEGATIONS and not word.isdigit():
            style.append(word)
        at += 1
    points = POINTS.search(text)
    return Reading(tuple(found["type"]), tuple(found["not type"]), tuple(found["colour"]), tuple(found["not colour"]),
                   _bands(text, before.bands) or (), audience, " ".join(style), float(points[1]) if points else None)


def read_locally(messages: list[str], vocabulary: Vocabulary) -> Reading:
    """Read a whole conversation by matching words. Later messages change earlier ones."""
    so_far = Reading()
    for text in messages:
        new = _one_message(text, vocabulary, so_far)
        if new.types and so_far.types and set(new.types) != set(so_far.types):
            # Another kind of article is a new request. Only who it is for carries over.
            so_far = replace(new, audience=new.audience or so_far.audience)
            continue
        bands = _bands(text, so_far.bands)
        colours = new.colours or tuple(c for c in so_far.colours if c not in new.avoid_colours)
        so_far = Reading(
            new.types or tuple(t for t in so_far.types if t not in new.avoid_types), (*so_far.avoid_types, *new.avoid_types), colours,
            tuple(c for c in (*so_far.avoid_colours, *new.avoid_colours) if c not in new.colours),
            so_far.bands if bands is None else bands, new.audience or so_far.audience,
            " ".join(dict.fromkeys(f"{so_far.style} {new.style}".split())), new.max_points or so_far.max_points)
    return replace(so_far, clear=bool(so_far.types or so_far.style or so_far.colours))
