import json
import os
import random

from google.genai import types

from rag import BASE_DIR, LLM_MODEL, client, collection, page_chunks

STATS_FILE = os.path.join(BASE_DIR, "quiz_stats.json")


def load_stats():
    try:
        with open(STATS_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def record(doc, page, correct):
    stats = load_stats()
    entry = stats.setdefault(doc, {}).setdefault(str(page), {"right": 0, "wrong": 0})
    entry["right" if correct else "wrong"] += 1
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(stats, f, indent=2)


def pick_pages(doc, n=5):
    metas = collection.get(where={"doc": doc}, include=["metadatas"])["metadatas"] or []
    pages = sorted({
        page for m in metas
        if m and isinstance((page := m.get("page")), int)
    })
    texts = {p: page_chunks(doc, p) for p in pages}
    stats = load_stats().get(doc, {})

    def priority(page):
        s = stats.get(str(page), {"right": 0, "wrong": 0})
        weight = (1 + 3 * s["wrong"]) / (1 + s["right"])
        return random.random() ** (1 / weight)   # weighted random pick

    usable = [p for p in pages if len(texts[p]) > 200]
    return {p: texts[p] for p in sorted(usable, key=priority, reverse=True)[:n]}


def make_quiz(doc):
    pages = pick_pages(doc)
    if not pages:
        return []
    prompt = (
        "Write one multiple-choice question for each page below, using only that page. "
        'Return a JSON list of {"page": int, "question": str, "options": [4 strings], '
        '"answer": str (copied exactly from options), "explanation": str}.\n\n'
        + "\n\n".join(f"PAGE {p}:\n{t}" for p, t in pages.items())
    )
    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    if not response.text:
        return []
    quiz = []
    for q in json.loads(response.text):
        if q.get("page") in pages and q.get("answer") in q.get("options", []):
            random.shuffle(q["options"])
            quiz.append(q)
    return quiz