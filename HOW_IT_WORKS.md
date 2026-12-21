# Before You Sign

Ask questions about an offer letter or employment agreement. The app answers from the document, highlights the clause that proves it, and says so when the document doesn't mention something.

## Run it
1. `python -m pip install -r requirements.txt`
2. Copy `.env.example` to `.env` and paste in a Gemini API key.
3. Run `.\start.bat` and open http://127.0.0.1:8020

## What happens when you add a document
| Step | File | From lesson |
|---|---|---|
| Read the PDF and cut it into cards, one per clause | `app/reader.py` | 3 |
| Turn each card into 384 numbers, on this computer | `app/cabinet.py`, `to_vectors` | 2 |
| Save the cards under their owner | `app/cabinet.py`, `save` | 4 |

## What happens when you ask a question
| Step | File |
|---|---|
| Hide names, companies, amounts, phone numbers and IDs | `app/privacy.py` |
| Reword the question into contract language | `app/brain.py`, `reword` |
| Find the 8 closest cards with both wordings | `app/cabinet.py`, `search` |
| Ask the AI, using only those cards and the law library | `app/brain.py`, `answer` |
| Check every quote and number, and drop anything unproven | `app/brain.py`, `check` |
| Put the real names and amounts back | `app/privacy.py`, `reveal` |

## Security
- Every search names one owner, so it only looks in that person's drawer.
- Each browser has a random key in a cookie that scripts can't read. The database keeps only a hash of it.
- The PDF itself is never saved. Its text and vectors are.
- "Shred everything" overwrites the text and vectors in the database file.
- Documents over 24 hours old are removed when the app starts or someone adds a document.

## The public link
Setting `PUBLIC=1` turns uploads off, so visitors can only open the two made-up documents. It also limits everyone together to `DAILY_QUESTIONS` a day. That count starts again if the server restarts or wakes from sleep. `render.yaml` and `Dockerfile` hold the hosting setup, and the Gemini key goes in Render's settings, never in the code.

Run `python make_public_copy.py` before putting the code on GitHub. It copies only the safe files and stops if it finds a key.

## Known limits
- Masking uses patterns and can miss private details. The free Gemini tier may use what it receives, so use fake documents only.
- There are no accounts. Clearing your cookies locks you out of your documents.
- The database file isn't encrypted.
- Scanned PDFs don't work, because they contain pictures and not text.
- The law library has 9 cards. Karnataka cards use the Act's wording, and national law cards are summaries. A lawyer hasn't reviewed them.

## Measure it
- `python -m unittest tests.test_app` attacks the app: cross-user access, leaks to the AI, invented answers, deletion.
- `python -m tests.evaluate` checks search on 24 questions with known clauses.
- `python -m tests.evaluate --ai` checks the full app on the 30 questions used while building it, plus 16 new ones kept aside for a fair score. 10 of the 46 have no answer in the document.
