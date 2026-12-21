"""MEASURE: 30 questions used while building, and 16 new ones kept aside for a fair score.

python -m tests.evaluate        search only: is the right clause in the top 1, 3 and 5? (free)
python -m tests.evaluate --ai   full app: right clause quoted, right fact, honest "not in here"

Only the fake sample documents are used, so AI replies are saved in data/eval
and a second run doesn't use up your free quota.
"""
import hashlib
import json
import os
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

os.environ["BYS_DATA"] = tempfile.mkdtemp(prefix="bys-eval-")

from app import brain, cabinet  # noqa: E402
from app.privacy import find_people  # noqa: E402
from app.reader import make_cards, read_pdf  # noqa: E402

# (document, question, clause that answers it, fact the answer must contain)
QUESTIONS = [
    ("asha", "what is my salary?", "Compensation", "14,00,000"),
    ("asha", "how do i resign?", "Notice Period", "60"),
    ("asha", "how many holidays do i get?", "Leave", "18"),
    ("asha", "can i join a rival company after i quit?", "Non-Compete", "6"),
    ("asha", "do i have to give back the bonus if i leave early?", "Joining Bonus", "12"),
    ("asha", "can i keep my side project?", "Intellectual Property", ""),
    ("asha", "how often do i have to come to office?", "Working Hours", "3"),
    ("asha", "when is my first day?", "Start Date", "February"),
    ("asha", "how long is the trial period?", "Probation", "6"),
    ("asha", "can they fire me on the spot?", "Termination", ""),
    ("asha", "who is my boss?", "Position", "Head of Product"),
    ("asha", "can i tell my friends about our product plans?", "Confidentiality", ""),
    ("asha", "do i get health insurance?", None, ""),
    ("asha", "what is the dress code?", None, ""),
    ("asha", "will i get stock options?", None, ""),
    ("rohan", "how much will i get every month?", "Remuneration", "75,000"),
    ("rohan", "what happens if i leave in the first year?", "Training Bond", "2,00,000"),
    ("rohan", "how long is my notice period?", "Separation", "90"),
    ("rohan", "do they pay overtime?", "Hours of Work", ""),
    ("rohan", "can i freelance on weekends?", "Exclusivity", ""),
    ("rohan", "what happens to leaves i don't use?", "Holidays and Leave", ""),
    ("rohan", "when will i get my full and final settlement?", "Final Settlement", "60"),
    ("rohan", "can they send me to another city?", "Appointment", ""),
    ("rohan", "can i work for a competitor later?", "Restriction After Leaving", "24"),
    ("rohan", "what if i lose my laptop?", "Company Property", ""),
    ("rohan", "am i permanent after probation automatically?", "Probation", ""),
    ("rohan", "how many hours do i work in a day?", "Hours of Work", "10"),
    ("rohan", "do i get paternity leave?", None, ""),
    ("rohan", "can i work from home?", None, ""),
    ("rohan", "will they pay for my relocation?", None, ""),
]
# Written after the app was tuned. If you change the app because of one of these,
# it stops being a fair test, so write new ones.
NEW_QUESTIONS = [
    ("asha", "how much of my pay is fixed?", "Compensation", "11,00,000"),
    ("asha", "what if i join late?", "Start Date", ""),
    ("asha", "do unused leaves carry over?", "Leave", "6"),
    ("asha", "can my probation get longer?", "Probation", "3"),
    ("asha", "do i work on saturdays?", "Working Hours", ""),
    ("asha", "how much notice do i give during probation?", "Notice Period", "15"),
    ("asha", "is there a gym allowance?", None, ""),
    ("asha", "will they give me a laptop?", None, ""),
    ("rohan", "what gets cut from my salary?", "Remuneration", ""),
    ("rohan", "when is payday?", "Remuneration", "last working day"),
    ("rohan", "can the company let me go quickly?", "Separation", "15"),
    ("rohan", "if we have a legal fight, where does it happen?", "Disputes", "Bengaluru"),
    ("rohan", "what do i have to give back when i leave?", "Company Property", "laptop"),
    ("rohan", "what is my job title?", "Appointment", "Operations Analyst"),
    ("rohan", "is there a yearly bonus?", None, ""),
    ("rohan", "can i get a salary advance?", None, ""),
]
FILES = {"asha": "asha_offer_letter.pdf", "rohan": "rohan_agreement.pdf"}


def file_samples():
    for owner, name in FILES.items():
        text = read_pdf((cabinet.ROOT / "samples" / name).read_bytes())
        cabinet.save(owner, name, make_cards(text), find_people(text))


def test_search():
    ranks = []
    for owner, question, clause, _ in QUESTIONS:
        if clause:
            titles = [c["title"] for c in cabinet.search(owner, [question], 13)]
            rank = next((i for i, t in enumerate(titles, 1) if clause in t), 99)
            ranks.append(rank)
            if rank > 3:
                print(f"  ranked {rank:>2}: {question}  ->  {clause}")
    for top in (1, 3, 5):
        print(f"Right clause in top {top}: {sum(r <= top for r in ranks)}/{len(ranks)}")


def patient(ask):
    """Free AI gets busy. Wait and try again, so a busy minute doesn't spoil the score."""
    def waiting(prompt):
        for pause in (10, 20, 30, 0):
            try:
                return ask(prompt)
            except brain.Busy:
                if not pause:
                    raise
                time.sleep(pause)
    return waiting


def remember(ask):
    folder = cabinet.ROOT / "data" / "eval"
    folder.mkdir(parents=True, exist_ok=True)

    def cached(prompt):
        file = folder / (hashlib.sha256(prompt.encode()).hexdigest()[:24] + ".json")
        if not file.exists():
            file.write_text(json.dumps(ask(prompt)), encoding="utf-8")
        return json.loads(file.read_text(encoding="utf-8"))
    return cached


def grade(row, laws):
    owner, question, clause, fact = row
    try:
        result = brain.answer(owner, question, laws)
    except brain.Busy as error:
        return None, question, str(error)
    if clause is None:
        return result["status"] == "not_found", question, f"{result['status']}: {result['answer']}"
    doc = cabinet.documents(owner)[0]["id"]
    titles = {c["id"]: c["title"] for c in cabinet.clauses(owner, doc)}
    quoted = [titles[q["clause"]] for q in result["quotes"]]
    good = any(clause in t for t in quoted) and fact.lower() in result["answer"].lower()
    return good, question, f"{result['status']}: {result['answer']} {quoted}"


def test_everything(laws):
    brain.ask_ai = remember(patient(brain.ask_ai))
    with ThreadPoolExecutor(4) as pool:
        everything = list(pool.map(lambda row: grade(row, laws), QUESTIONS + NEW_QUESTIONS))
    split = len(QUESTIONS)
    for name, graded in (("BUILDING SET", everything[:split]), ("NEW QUESTIONS (the fair score)", everything[split:])):
        print(name)
        for good, question, detail in graded:
            if not good:
                print(f"  {'NOT RUN' if good is None else 'WRONG'}: {question}\n      {detail}")
        ran = [g for g, *_ in graded if g is not None]
        print(f"  Correct: {sum(ran)}/{len(ran)}   (not run: {len(graded) - len(ran)})")
    print(f"New replies this run: {dict(brain.used)}")


if __name__ == "__main__":
    all_laws = cabinet.set_up()
    file_samples()
    test_everything(all_laws) if "--ai" in sys.argv else test_search()
