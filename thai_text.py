"""Thai text rules adapted from Mentor; see LICENSE and NOTICE.md."""
import re

PUA_TO_THAI = {
    "": "ฐ", "": "ญ",                                   # descender removed
    "": "ิ", "": "ี", "": "ึ", "": "ื",
    "": "ั", "": "ํ", "": "็", "": "่",
    "": "้", "": "๊", "": "๋", "": "์",  # shifted left
    "": "่", "": "้", "": "๊", "": "๋",
    "": "์", "": "ุ", "": "ู", "": "ฺ",  # shifted down
    "": "่", "": "้", "": "๊", "": "๋",
    "": "์",                                                          # down and left
}
_PUA = str.maketrans(PUA_TO_THAI)
SARA_AM_SPLIT = re.compile("ํ([่้๊๋]?)า")


def fold(text: str) -> str:
    return SARA_AM_SPLIT.sub(lambda m: m.group(1) + "ำ", text.translate(_PUA))


UPPER = "ัิีึื็"
LOWER = "ฺุู"
TONE = "่้๊๋"
RING, AM, AA = "ํ", "ำ", "า"
OTHER = "์๎"
PIECES = UPPER + LOWER + TONE + RING + AM + OTHER
MARKS = UPPER + LOWER + TONE + RING + OTHER          # the combining marks (ortho_collateral.py)
_SP = "  "
_RUN = re.compile(f"[{PIECES}](?:[{_SP}]*[{PIECES}{AA}])*")
_TOK = re.compile(f"([{_SP}]*)([{PIECES}{AA}])")


_ORDER = {**{p: 0 for p in UPPER + LOWER + RING}, **{p: 1 for p in TONE}, **{p: 2 for p in OTHER}, AM: 3}


def _compose(seen: list[str]) -> str:
    """The cluster's pieces once each in the grammar's order -- or, when two different tones, upper
    vowels or lower vowels remain (impossible, and not a duplicate), once each in the order they came."""
    if AM in seen:
        seen = [p for p in seen if p != RING]
    if any(len({p for p in seen if p in cls}) > 1 for cls in (TONE, UPPER, LOWER)):
        return "".join(seen)
    return "".join(sorted(seen, key=_ORDER.__getitem__))


def normalise(text: str) -> str:
    """To a fixpoint: a piece after a space is not this cluster's, but once ITS cluster composes
    (``จำ ํำ`` -> ``จำ ำ``) it can be this cluster's duplicate."""
    while True:
        t = _normalise_once(text)
        if t == text:
            return t
        text = t


def _normalise_once(text: str) -> str:
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        m = _RUN.match(text, i)
        if m is None:
            out.append(text[i])
            i += 1
            continue
        seen: list[str] = []
        end = m.start()                         # where the cluster's run ends (a non-member stops it)
        evidence = False                        # a piece drawn twice: only then is the cluster rebuilt
        last_dropped = False
        for t in _TOK.finditer(m.group()):
            sp, p = t.group(1), t.group(2)
            if p == AA:                         # the tail of sara am, drawn again: right after it
                if AM in seen and (seen[-1] == AM and not last_dropped or last_dropped):
                    end, evidence, last_dropped = m.start() + t.end(), True, True
                    continue
                break
            if p in seen:                       # a duplicate (spaces before it were the split)
                end, evidence, last_dropped = m.start() + t.end(), True, True
                continue
            if sp:                              # a different mark after a space: not this cluster
                break
            seen.append(p)
            end, last_dropped = m.start() + t.end(), False
        if AM in seen and RING in seen:
            evidence = True
        out.append(_compose(seen) if evidence else text[m.start():end])
        i = end
    return "".join(out)



def fix_thai(text: str) -> str:
    return normalise(fold(text))
