import os
import re
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(dotenv_path=os.path.join(BASE_DIR, ".env"), override=True)

import pymupdf as fitz
from chromadb.api.types import Where
from google import genai
from google.genai import types
from rank_bm25 import BM25Okapi
from sentence_transformers import CrossEncoder

from index_and_search import model, collection

LLM_MODEL = "gemini-3.5-flash-lite"
MAX_DISTANCE = 0.6
CANDIDATES = 20
MAX_PAGES = 6

SYSTEM_PROMPT = (
    "You are a study assistant. Use ONLY the facts in the provided sources and page images. "
    "Cite them like [doc.pdf, p.3]. Match the length to the request. For a 10-mark or "
    "detailed answer, write an introduction, headed sections that explain each point and "
    "how the points connect, any example or diagram description from the sources, and a "
    "conclusion. Do not add outside facts. If the sources only partly cover the question, "
    "answer that part and say what is missing. If they don't cover it at all, say: "
    "\"I couldn't find this in the uploaded documents.\""
)
NOT_FOUND = "I couldn't find this in the uploaded documents."

api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
if not api_key:
    raise SystemExit("GEMINI_API_KEY not found. Add it to your .env file.")
client = genai.Client(api_key=api_key)

reranker = CrossEncoder("cross-encoder/ms-marco-MiniLM-L-6-v2")


def rewrite_question(question, history):
    chat = "\n".join(f"{m['role']}: {m['content'][:500]}" for m in history or [])
    prompt = (
        f"Chat so far:\n{chat}\n\nLatest message: {question}\n\n"
        "Write a short search query naming only the topic being asked about. "
        "Resolve words like 'that' using the chat. Drop requests about length or marks. "
        "Return only the query."
    )
    try:
        response = client.models.generate_content(model=LLM_MODEL, contents=prompt)
        return (response.text or "").strip() or question
    except Exception:
        return question


def requested_pages(question):
    match = re.search(
        r"\b(?:pages?|pg\.?|p\.)\s*(?:no\.?\s*)?(\d+)(?:\s*(?:-|–|to|and|&)\s*(\d+))?",
        question, re.IGNORECASE,
    )
    if not match:
        return []
    first = int(match.group(1))
    last = int(match.group(2) or first)
    return list(range(first, min(last, first + MAX_PAGES - 1) + 1))


def page_chunks(doc, page):
    data = collection.get(where={"$and": [{"doc": doc}, {"page": page}]})
    pairs = sorted(
        zip(data["ids"], data["documents"] or []),
        key=lambda pair: int(pair[0].rsplit("-", 1)[1]),
    )
    return "\n".join(text for _, text in pairs)


def tokenize(text):
    return re.findall(r"\w+", text.lower())


def retrieve(query, doc_filter=None):
    count = collection.count()
    if count == 0:
        return []
    where: Where | None = {"doc": doc_filter} if doc_filter else None

    # 1. Meaning-based search
    res = collection.query(
        query_embeddings=model.encode([query]).tolist(),
        n_results=min(CANDIDATES, count),
        where=where,
    )
    all_distances = res["distances"]
    if not res["ids"] or not all_distances:
        return []
    vector_ids = res["ids"][0]
    distances = all_distances[0]
    if not distances or distances[0] > MAX_DISTANCE:   # refuse off-topic questions
        return []

    # 2. Keyword search
    data = collection.get(where=where, include=["documents", "metadatas"])
    ids = data["ids"]
    documents = data["documents"]
    metadatas = data["metadatas"]
    if not ids or not documents or not metadatas:
        return []
    scores = BM25Okapi([tokenize(t) for t in documents]).get_scores(tokenize(query))
    order = sorted(range(len(ids)), key=lambda i: scores[i], reverse=True)[:CANDIDATES]
    keyword_ids = [ids[i] for i in order if scores[i] > 0]

    # 3. Reciprocal Rank Fusion
    fused: dict[str, float] = {}
    for ranking in (vector_ids, keyword_ids):
        for rank, chunk_id in enumerate(ranking, 1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (60 + rank)

    meta_by_id = dict(zip(ids, metadatas))
    text_by_id = dict(zip(ids, documents))
    dist_by_id = dict(zip(vector_ids, distances))

    # 4. Rerank the best candidates with the cross-encoder
    candidates = sorted(fused, key=lambda cid: fused[cid], reverse=True)[:CANDIDATES]
    rerank_scores = reranker.predict([(query, text_by_id[c]) for c in candidates])
    ranked = sorted(
        zip(candidates, rerank_scores), key=lambda pair: float(pair[1]), reverse=True
    )

    pages: dict[tuple[str, int], float] = {}
    for chunk_id, _ in ranked:
        meta = meta_by_id.get(chunk_id)
        if not meta:
            continue
        raw_page = meta["page"]
        if not isinstance(raw_page, int):
            continue
        key = (str(meta["doc"]), raw_page)
        if key not in pages:
            # 1.0 is a placeholder for keyword-only matches
            pages[key] = float(dist_by_id.get(chunk_id, 1.0))

    return [
        {"doc": d, "page": p, "distance": dist, "text": page_chunks(d, p)}
        for (d, p), dist in list(pages.items())[:MAX_PAGES]
    ]


def load_pages(pages, doc_filter=None):
    """Read the requested pages directly, with images so diagrams are visible."""
    if doc_filter:
        docs = [doc_filter]
    else:
        metas = collection.get(include=["metadatas"])["metadatas"] or []
        docs = sorted({str(m["doc"]) for m in metas if m and "doc" in m})

    hits = []
    for doc in docs:
        safe_doc = os.path.basename(doc)
        for folder in ("uploads", "documents"):
            path = os.path.join(BASE_DIR, folder, safe_doc)
            if not os.path.isfile(path):
                continue
            with fitz.open(path) as pdf:
                for p in pages:
                    if 1 <= p <= len(pdf) and len(hits) < MAX_PAGES:
                        page = pdf.load_page(p - 1)
                        raw_text = page.get_text("text")
                        text = raw_text.strip() if isinstance(raw_text, str) else ""
                        hits.append({
                            "doc": safe_doc, "page": p, "distance": 0.0,
                            "text": text,
                            "image": page.get_pixmap(dpi=100).tobytes("png"),
                        })
            break
    return hits


def call_llm(question, topic, hits):
    contents = []
    for h in hits:
        contents.append(f"[Source: {h['doc']}, p.{h['page']}]\n{h['text']}")
        if "image" in h:
            contents.append(types.Part.from_bytes(data=h["image"], mime_type="image/png"))
    contents.append(f"Topic: {topic}\nStudent's request: {question}")

    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=SYSTEM_PROMPT,
            max_output_tokens=4000,
            temperature=0.2,
        ),
    )
    return response.text or NOT_FOUND


def answer(question, doc_filter=None, history=None):
    topic = rewrite_question(question, history)
    pages = requested_pages(question)
    hits = load_pages(pages, doc_filter) if pages else retrieve(topic, doc_filter)

    if not hits:
        return NOT_FOUND, []
    try:
        return call_llm(question, topic, hits), hits
    except Exception as e:
        return f"LLM error: {e}", hits


def run_text_action(action, selected_text, doc_name=None, page=None):
    tasks = {
        "explain": "Explain this passage clearly and simply for a student.",
        "summarise": "Summarise this passage in concise bullet points.",
        "rewrite": "Rewrite this passage as clear study notes.",
    }
    if action not in tasks:
        raise ValueError(f"Unsupported action: {action}")
    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=f'{tasks[action]} Use only the passage.\n\n"""\n{selected_text}\n"""',
        config=types.GenerateContentConfig(max_output_tokens=2000, temperature=0.3),
    )
    return response.text or "No response generated."


if __name__ == "__main__":
    while True:
        q = input("\nAsk a question (or 'exit'): ").strip()
        if q.lower() == "exit":
            break
        if q:
            print("\n" + answer(q)[0])