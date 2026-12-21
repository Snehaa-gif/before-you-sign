"""The web server: connects the page to reader, cabinet and brain."""
import hashlib
import os
import re
import secrets
import threading
import time
import traceback
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import brain, cabinet
from .privacy import Mask, find_people
from .reader import ReadError, make_cards, read_pdf

STATIC = Path(__file__).parent / "static"
SAMPLES = {"asha": "asha_offer_letter.pdf", "rohan": "rohan_agreement.pdf"}
MAX_BYTES = 5 * 1024 * 1024
MAX_DOCS = 5
QUESTIONS_PER_MINUTE = 10

# The public link runs with PUBLIC=1: sample documents only, and a shared daily limit
PUBLIC = os.environ.get("PUBLIC") == "1"
DAILY_QUESTIONS = int(os.environ.get("DAILY_QUESTIONS", "100"))
MAX_DOCS_IN_CABINET = 500

laws = []
recent = {}  # owner -> times of recent questions
today = {"date": "", "count": 0}  # starts again whenever the server restarts
lock = threading.Lock()


@asynccontextmanager
async def start(_app):
    laws[:] = cabinet.set_up()
    try:
        await run_in_threadpool(brain.connect)  # so the first visitor doesn't wait for it
    except brain.Busy as error:
        print(f"[start] {error}")
    yield


app = FastAPI(title="Before You Sign", lifespan=start, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def safety_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; "
        "base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    if request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"
    return response


def who(request: Request, response: Response) -> str:
    """Each browser gets a long random key in a cookie that page scripts can't read.
    We store only its hash, so the database alone can't unlock anyone's drawer."""
    key = request.cookies.get("drawer", "")
    if not re.fullmatch(r"[\w-]{43}", key):
        key = secrets.token_urlsafe(32)
    response.set_cookie("drawer", key, max_age=cabinet.KEEP_HOURS * 3600, httponly=True,
                        samesite="strict", secure=PUBLIC or request.url.scheme == "https")
    return hashlib.sha256(key.encode()).hexdigest()


def desk(owner):
    """Everything the page needs to draw the documents, plain and masked."""
    papers = []
    for doc in cabinet.documents(owner):
        mask = Mask(doc["people"])
        papers.append({"id": doc["id"], "name": doc["name"], "clauses": [
            {"id": c["id"], "title": c["title"], "body": c["body"],
             "masked_title": mask.hide(c["title"]), "masked_body": mask.hide(c["body"])}
            for c in cabinet.clauses(owner, doc["id"])]})
    return {"documents": papers, "uploads": not PUBLIC}


def add(owner, name, data):
    cabinet.delete_old()
    if len(cabinet.documents(owner)) >= MAX_DOCS:
        raise HTTPException(400, f"You can keep {MAX_DOCS} documents at a time.")
    if PUBLIC and cabinet.count_documents() >= MAX_DOCS_IN_CABINET:
        raise HTTPException(503, "Too many visitors right now. Try again later.")
    try:
        text = read_pdf(data)
    except ReadError as error:
        raise HTTPException(400, str(error)) from error
    cabinet.save(owner, name, make_cards(text), find_people(text))
    return desk(owner)


@app.get("/api/desk")
def get_desk(owner: str = Depends(who)):
    return desk(owner)


@app.post("/api/documents")
async def upload(request: Request, name: str = "document.pdf", owner: str = Depends(who)):
    if PUBLIC:
        raise HTTPException(403, "Uploads are off here to protect people's real documents.")
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > MAX_BYTES:
            raise HTTPException(413, "That file is over 5 MB.")
    return await run_in_threadpool(add, owner, name[:120], bytes(data))


@app.post("/api/samples/{who_for}")
def sample(who_for: str, owner: str = Depends(who)):
    if who_for not in SAMPLES:
        raise HTTPException(404, "No such sample.")
    return add(owner, SAMPLES[who_for], (cabinet.ROOT / "samples" / SAMPLES[who_for]).read_bytes())


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=400)


@app.post("/api/ask")
def ask(body: Question, owner: str = Depends(who)):
    if not cabinet.documents(owner):
        raise HTTPException(400, "Add a document first.")
    with lock:
        now = time.time()
        for key in [k for k, times in recent.items() if now - times[-1] > 60]:
            del recent[key]
        times = [t for t in recent.get(owner, []) if now - t < 60]
        if len(times) >= QUESTIONS_PER_MINUTE:
            raise HTTPException(429, "Slow down a little. Try again in a minute.")
        if PUBLIC:
            date = time.strftime("%Y-%m-%d")
            if today["date"] != date:
                today.update(date=date, count=0)
            if today["count"] >= DAILY_QUESTIONS:
                raise HTTPException(429, "Today's free questions are used up. Come back tomorrow.")
            today["count"] += 1
        recent[owner] = times + [now]
    try:
        return brain.answer(owner, body.question.strip(), laws)
    except brain.Busy as error:
        raise HTTPException(503, str(error)) from error
    except Exception as error:  # say what broke and where, but never what the visitor typed
        place = traceback.extract_tb(error.__traceback__)[-1]
        print(f"[ask] {type(error).__name__} in {Path(place.filename).name} line {place.lineno}")
        raise HTTPException(503, "Something went wrong with that answer. Please ask again.") from error


@app.delete("/api/desk")
def shred(owner: str = Depends(who)):
    return {"deleted": cabinet.delete(owner)}


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


app.mount("/static", StaticFiles(directory=STATIC), name="static")
