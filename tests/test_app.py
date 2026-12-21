"""Attack the app and check it holds. Run: python -m unittest tests.test_app

The AI is replaced with a stand-in here, so these tests are free and repeatable.
"""
import os
import tempfile
import unittest
from unittest.mock import patch

os.environ["BYS_DATA"] = tempfile.mkdtemp(prefix="bys-test-")

from fastapi.testclient import TestClient  # noqa: E402

from app import brain, cabinet, server  # noqa: E402
from app.privacy import Mask, find_people  # noqa: E402
from app.reader import make_cards  # noqa: E402

GOOD = {"found": True, "answer": "Your fixed pay is [AMOUNT_2].",
        "quotes": [{"card": "C1", "quote": "fixed pay of [AMOUNT_2]"}], "law": None}


class FakeAI:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return {"search": "compensation, fixed pay"} if prompt.startswith(brain.REWORD) else self.reply


class AppTest(unittest.TestCase):
    def setUp(self):
        server.recent.clear()
        self.running = TestClient(server.app)
        self.running.__enter__()
        self.addCleanup(self.running.__exit__, None, None, None)
        for owner in self.owners():  # start every test with an empty cabinet
            cabinet.delete(owner)
        self.asha, self.rohan = TestClient(server.app), TestClient(server.app)
        self.assertEqual(self.asha.post("/api/samples/asha").status_code, 200)

    @staticmethod
    def owners():
        with cabinet.cabinet() as db:
            return [r[0] for r in db.execute("SELECT DISTINCT owner FROM documents WHERE owner != 'law'")]

    def ask(self, person, question, reply):
        ai = FakeAI(reply)
        with patch.object(brain, "ask_ai", ai):
            response = person.post("/api/ask", json={"question": question})
        return response, ai

    # --- one person can never reach another person's documents
    def test_other_people_see_nothing(self):
        self.assertEqual(self.rohan.get("/api/desk").json()["documents"], [])

    def test_search_never_crosses_over(self):
        self.rohan.post("/api/samples/rohan")
        _, ai = self.ask(self.rohan, "What is the joining bonus at Chaiwala Labs?", GOOD)
        self.assertNotIn("one-time joining bonus", ai.prompts[-1])
        self.assertIn("written notice", ai.prompts[-1] + str(self.rohan.get("/api/desk").json()))

    def test_made_up_or_law_cookie_opens_nothing(self):
        for key in ("law", "a" * 43, "' OR 1=1 --"):
            thief = TestClient(server.app, cookies={"drawer": key})
            self.assertEqual(thief.get("/api/desk").json()["documents"], [])

    def test_cookie_is_hidden_from_scripts(self):
        cookie = TestClient(server.app).get("/api/desk").headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=strict", cookie)

    # --- private details never reach the AI
    def test_ai_sees_labels_not_details(self):
        response, ai = self.ask(self.asha, "Asha here, is Rs 14,00,000 my salary?", GOOD)
        sent = " ".join(ai.prompts)
        for secret in ("Asha", "Rao", "14,00,000", "11,00,000", "Chaiwala"):
            self.assertNotIn(secret, sent)
        self.assertEqual(response.json()["status"], "answered")
        self.assertIn("Rs ", response.json()["answer"])  # real value put back for the user

    def test_mask_formats(self):
        text = ("Dear Rohan Mehta, PAN ABCDE1234F, Aadhaar 1234 5678 9012, +91 98450 12345, "
                "r.m@example.com, ₹12.5 lakh, 18 LPA, Lantern Grid Technologies Private Limited")
        mask = Mask(find_people(text))
        hidden = mask.hide(text)
        for secret in ("Rohan", "Mehta", "ABCDE1234F", "5678", "98450", "example.com", "12.5", "18", "Lantern"):
            self.assertNotIn(secret, hidden)
        self.assertEqual(mask.reveal(hidden), text)

    # --- the AI's work is checked
    def test_invented_answers_are_blocked(self):
        bad = {
            "fake quote": {**GOOD, "quotes": [{"card": "C1", "quote": "you get free lunch"}]},
            "wrong number": {**GOOD, "answer": "Your notice period is 45 days."},
            "fake label": {**GOOD, "answer": "Your pay is [AMOUNT_9]."},
            "no quote": {**GOOD, "quotes": []},
            "quotes as text": {**GOOD, "quotes": ["fixed pay"]},
            "quotes as one item": {**GOOD, "quotes": {"card": "C1"}},
            "quotes as a number": {**GOOD, "quotes": 5},
            "odd shape": {"found": True, "answer": ["x"], "quotes": [{"card": None}], "law": "no"},
        }
        for name, reply in bad.items():
            with self.subTest(name):
                result = self.ask(self.asha, "what is my salary?", reply)[0].json()
                self.assertEqual((result["status"], result["answer"]), ("unsure", ""))

    def test_odd_law_note_is_dropped(self):
        for law in ({"card": ["L1"], "note": "x"}, [{"card": "L1"}], "L1"):
            result = self.ask(self.asha, "what is my salary?", {**GOOD, "law": law})[0].json()
            self.assertEqual((result["status"], result["law"]), ("answered", None))

    def test_a_crash_is_explained_not_leaked(self):
        with patch.object(brain, "check", side_effect=ValueError("private text")):
            response = self.ask(self.asha, "what is my salary?", GOOD)[0]
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("private text", response.text)

    def test_not_in_document(self):
        reply = {"found": False, "answer": "", "quotes": [], "law": None}
        result = self.ask(self.asha, "do i get health insurance?", reply)[0].json()
        self.assertEqual(result["status"], "not_found")

    # --- delete means delete
    def test_shred_leaves_nothing_in_the_file(self):
        file = cabinet.DATA / "app.db"
        vector = cabinet.to_vectors(["8. Notice Period\nDuring probation, either party may end employment with "
                                     "15 days written notice. After probation, the notice period is 60 days."])[0]
        before = file.read_bytes()
        self.assertTrue(b"Chaiwala Labs" in before and vector[:64] in before)
        self.asha.delete("/api/desk")
        after = file.read_bytes()
        self.assertFalse(b"Chaiwala Labs" in after, "text is still in the file")
        self.assertFalse(vector[:64] in after, "numbers are still in the file")
        self.assertEqual(self.asha.get("/api/desk").json()["documents"], [])
        self.assertEqual(cabinet.search(cabinet.LAW, ["overtime"], 3)[0]["owner"], "law")

    # --- bad input
    def test_bad_uploads(self):
        for data in (b"", b"hello", b"%PDF-1.4 broken"):
            self.assertEqual(self.asha.post("/api/documents?name=x.pdf", content=data).status_code, 400)
        big = b"%PDF-" + b"0" * (server.MAX_BYTES + 1)
        self.assertEqual(self.asha.post("/api/documents", content=big).status_code, 413)

    def test_question_limit(self):
        codes = [self.ask(self.asha, "what is my salary?", GOOD)[0].status_code for _ in range(11)]
        self.assertEqual(codes, [200] * 10 + [429])

    # --- the public link
    def test_public_link(self):
        self.assertTrue(self.asha.get("/api/desk").json()["uploads"])
        server.today.update(date="", count=0)
        with patch.object(server, "PUBLIC", True), patch.object(server, "DAILY_QUESTIONS", 2):
            pdf = (cabinet.ROOT / "samples" / "asha_offer_letter.pdf").read_bytes()
            self.assertEqual(self.asha.post("/api/documents", content=pdf).status_code, 403)
            page = TestClient(server.app, base_url="https://testserver")
            first = page.post("/api/samples/rohan")
            self.assertFalse(first.json()["uploads"])
            self.assertIn("secure", first.headers["set-cookie"].lower())
            codes = [self.ask(page, "what is my salary?", GOOD)[0].status_code for _ in range(3)]
            self.assertEqual(codes, [200, 200, 429])
            with patch.object(server, "MAX_DOCS_IN_CABINET", 1):
                self.assertEqual(page.post("/api/samples/asha").status_code, 503)

    def test_cards(self):
        self.assertEqual(len(self.asha.get("/api/desk").json()["documents"][0]["clauses"]), 13)
        loose = make_cards("\n".join(f"This is line {i} of a letter with no numbered clauses." for i in range(60)))
        self.assertGreater(len(loose), 3)
        self.assertTrue(all(len(c["body"]) <= 1200 for c in make_cards("word " * 2000)))


if __name__ == "__main__":
    unittest.main()
