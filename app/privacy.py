"""MASK: swap private details for labels before anything reaches the AI.

    "Rs 14,00,000"  ->  [AMOUNT_1]  ->  AI answers "[AMOUNT_1]"  ->  "Rs 14,00,000"

The real values never leave this computer. Pattern matching can miss unusual
formats, so masking lowers the risk but does not remove it.
"""
import re

NAME = r"[A-Z][a-zA-Z.'-]+(?:[ ]+[A-Z][a-zA-Z.'-]*){0,3}"

PATTERNS = [
    ("EMAIL", re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")),
    ("PAN", re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")),
    ("AMOUNT", re.compile(
        r"(?:Rs\.?|INR|₹)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:lakhs?|lacs?|crores?|LPA|/-))?"
        r"|\b\d[\d,.]*\s*(?:lakhs?|lacs?|crores?|LPA)\b", re.I)),
    ("AADHAAR", re.compile(r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b")),
    ("PHONE", re.compile(r"(?:\+91[ -]?)?\b[6-9]\d{4}[ -]?\d{5}\b")),
    ("COMPANY", re.compile(
        r"\b(?:[A-Z][\w&.-]*[ ]+){1,5}(?:Private Limited|Pvt\.? Ltd\.?|Limited|Ltd\.?|LLP)")),
]


def find_people(text: str) -> list[str]:
    """Names usually appear after a greeting, a title or a label."""
    found = []
    for pattern in (rf"\bDear[ ]+(?:Mr\.?|Ms\.?|Mrs\.?|Dr\.?)?[ ]*({NAME})",
                    rf"\b(?:Mr|Ms|Mrs|Dr)\.?[ ]+({NAME})",
                    rf"\b(?:Employee Name|Candidate Name|Name)[ ]*:[ ]*({NAME})"):
        found += re.findall(pattern, text)
    names = set()
    for name in found:
        name = name.strip(" .,'-")
        if len(name) > 2 and name.lower() not in {"sir", "madam", "candidate", "employee", "team"}:
            names.add(name)
            names.update(part for part in name.split() if len(part) > 2)
    return sorted(names, key=len, reverse=True)


class Mask:
    def __init__(self, people=()):
        self.people = [re.compile(rf"\b{re.escape(p)}\b", re.I) for p in people]
        self.label_for = {}  # real value -> label
        self.value_for = {}  # label -> real value

    def _swap(self, kind, value):
        if value not in self.label_for:
            number = 1 + sum(label.startswith(f"[{kind}_") for label in self.value_for)
            label = f"[{kind}_{number}]"
            self.label_for[value], self.value_for[label] = label, value
        return self.label_for[value]

    def hide(self, text: str) -> str:
        for kind, pattern in PATTERNS:
            text = pattern.sub(lambda m, kind=kind: self._swap(kind, m.group().strip()), text)
        for pattern in self.people:
            text = pattern.sub(lambda m: self._swap("PERSON", m.group()), text)
        return text

    def reveal(self, text: str) -> str:
        return re.sub(r"\[[A-Z]+_\d+\]", lambda m: self.value_for.get(m.group(), m.group()), text)
