"""STORE + SEARCH: the vector database. (Your Lesson 4.)

Every card is filed under its owner, and every search names one owner,
so one person's search never looks inside another person's drawer.
"""
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

import sqlite_vec
from fastembed import TextEmbedding

ROOT = Path(__file__).resolve().parent.parent
DATA = Path(os.environ.get("BYS_DATA", ROOT / "data"))
LAW = "law"  # the shared drawer everyone may read
KEEP_HOURS = 24

DATA.mkdir(parents=True, exist_ok=True)
model = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir=str(ROOT / "data" / "models"))


def to_vectors(texts):
    """Runs on this computer. No text is sent anywhere."""
    return [vector.astype("float32").tobytes() for vector in model.embed(texts)]


@contextmanager
def cabinet():
    db = sqlite3.connect(DATA / "app.db", timeout=15)
    db.row_factory = sqlite3.Row
    db.enable_load_extension(True)
    sqlite_vec.load(db)
    db.enable_load_extension(False)
    db.execute("PRAGMA secure_delete = ON")  # overwrite deleted text with zeros
    try:
        with db:
            yield db
    finally:
        db.close()


def set_up():
    with cabinet() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS documents(
            id TEXT PRIMARY KEY, owner TEXT, name TEXT, people TEXT, created REAL)""")
        db.execute("""CREATE TABLE IF NOT EXISTS clauses(
            id INTEGER PRIMARY KEY, owner TEXT, doc_id TEXT, position INTEGER, title TEXT, body TEXT)""")
        db.execute("""CREATE VIRTUAL TABLE IF NOT EXISTS vectors USING vec0(
            owner TEXT partition key, vector float[384] distance_metric=cosine)""")
    delete(LAW)
    laws = json.loads((Path(__file__).parent / "laws.json").read_text(encoding="utf-8"))
    save(LAW, "laws", [{"title": x["title"], "body": x["body"]} for x in laws], [])
    delete_old()
    return laws


def save(owner, name, cards, people):
    vectors = to_vectors([f"{c['title']}\n{c['body']}" for c in cards])
    doc_id = uuid.uuid4().hex
    with cabinet() as db:
        db.execute("INSERT INTO documents VALUES (?,?,?,?,?)",
                   [doc_id, owner, name, json.dumps(people), time.time()])
        for position, (card, vector) in enumerate(zip(cards, vectors)):
            row = db.execute(
                "INSERT INTO clauses(owner, doc_id, position, title, body) VALUES (?,?,?,?,?)",
                [owner, doc_id, position, card["title"], card["body"]])
            db.execute("INSERT INTO vectors(rowid, owner, vector) VALUES (?,?,?)",
                       [row.lastrowid, owner, vector])
    return doc_id


def search(owner, questions, limit):
    """Search once per wording, then combine: cards ranked high more often win."""
    points = {}
    with cabinet() as db:
        for vector in to_vectors(questions):
            rows = db.execute(
                "SELECT rowid, distance FROM vectors WHERE vector MATCH ? AND k = 10 AND owner = ? ORDER BY distance",
                [vector, owner]).fetchall()
            for rank, row in enumerate(rows):
                points[row["rowid"]] = points.get(row["rowid"], 0) + 1 / (10 + rank)
        best = sorted(points, key=points.get, reverse=True)[:limit]
        cards = []
        for card_id in best:
            row = db.execute("SELECT * FROM clauses WHERE id = ? AND owner = ?", [card_id, owner]).fetchone()
            if row:
                cards.append(dict(row))
    return cards


def documents(owner):
    with cabinet() as db:
        rows = db.execute("SELECT * FROM documents WHERE owner = ? ORDER BY created", [owner]).fetchall()
    return [{**dict(r), "people": json.loads(r["people"])} for r in rows]


def count_documents():
    with cabinet() as db:
        return db.execute("SELECT count(*) FROM documents").fetchone()[0]


def clauses(owner, doc_id):
    with cabinet() as db:
        rows = db.execute("SELECT * FROM clauses WHERE owner = ? AND doc_id = ? ORDER BY position",
                          [owner, doc_id]).fetchall()
    return [dict(r) for r in rows]


def delete(owner):
    with cabinet() as db:
        ids = [r["id"] for r in db.execute("SELECT id FROM clauses WHERE owner = ?", [owner])]
        db.executemany("DELETE FROM vectors WHERE rowid = ?", [[i] for i in ids])
        db.execute("DELETE FROM clauses WHERE owner = ?", [owner])
        db.execute("DELETE FROM documents WHERE owner = ?", [owner])
    return len(ids)


def delete_old():
    with cabinet() as db:
        rows = db.execute("SELECT DISTINCT owner FROM documents WHERE owner != ? AND created < ?",
                          [LAW, time.time() - KEEP_HOURS * 3600]).fetchall()
    for row in rows:
        delete(row["owner"])
