import os
import shutil
from typing import Optional

import pymupdf as fitz
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from index_and_search import collection, index_pdf
from rag import LLM_MODEL, answer, run_text_action
from quiz import make_quiz, record

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
UPLOAD_DIR = os.path.join(BASE_DIR, "uploads")
DOCUMENTS_DIR = os.path.join(BASE_DIR, "documents")
STATIC_DIR = os.path.join(BASE_DIR, "static")
os.makedirs(UPLOAD_DIR, exist_ok=True)

app = FastAPI(title="StudyMate AI")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


def _find_pdf_path(doc_name: str) -> Optional[str]:
    safe_name = os.path.basename(doc_name)
    if not safe_name or safe_name != doc_name:
        return None
    for folder in (UPLOAD_DIR, DOCUMENTS_DIR):
        candidate = os.path.abspath(os.path.join(folder, safe_name))
        folder_abs = os.path.abspath(folder)
        if candidate.startswith(folder_abs + os.sep) and os.path.isfile(candidate):
            return candidate
    return None


@app.get("/")
def home():
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


class AskRequest(BaseModel):
    question: str
    doc: Optional[str] = None
    history: list[dict[str, str]] = []



class ActionRequest(BaseModel):
    action: str
    text: str
    doc: Optional[str] = None
    page: Optional[int] = None


@app.get("/health")
def health():
    return {"status": "ok", "chunks": collection.count(), "model": LLM_MODEL}


@app.post("/upload")
def upload(file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are supported.")

    safe_name = os.path.basename(file.filename)
    path = os.path.join(UPLOAD_DIR, safe_name)
    with open(path, "wb") as f:
        shutil.copyfileobj(file.file, f)

    try:
        n_chunks = index_pdf(path, safe_name)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Indexing failed: {e}")

    if n_chunks == 0:
        raise HTTPException(
            status_code=422,
            detail="No text found. This may be a scanned PDF (needs OCR).",
        )
    return {"document": safe_name, "chunks_indexed": n_chunks}


@app.get("/documents")
def documents():
    data = collection.get(include=["metadatas"])
    metadatas = data["metadatas"] or []
    counts: dict[str, int] = {}
    for m in metadatas:
        if m and "doc" in m:
            name = str(m["doc"])
            counts[name] = counts.get(name, 0) + 1

    names = sorted(counts.keys())
    details = []
    for name in names:
        pdf_path = _find_pdf_path(name)
        total_pages = 0
        if pdf_path:
            try:
                with fitz.open(pdf_path) as document:
                    total_pages = len(document)
            except Exception:
                total_pages = 0
        details.append({
            "name": name,
            "chunks": counts[name],
            "pages": total_pages,
            "has_file": pdf_path is not None,
        })
    return {"documents": names, "details": details}


@app.delete("/documents/{doc_name}")
def delete_document(doc_name: str):
    safe_name = os.path.basename(doc_name)
    if not safe_name or safe_name != doc_name:
        raise HTTPException(status_code=400, detail="Invalid document name.")

    collection.delete(where={"doc": safe_name})

    # Remove uploaded copy if it lives in uploads/ (preserve sample files in documents/)
    upload_path = os.path.abspath(os.path.join(UPLOAD_DIR, safe_name))
    upload_abs = os.path.abspath(UPLOAD_DIR)
    if upload_path.startswith(upload_abs + os.sep) and os.path.isfile(upload_path):
        os.remove(upload_path)

    return {"deleted": safe_name}


@app.get("/pdf/{doc_name}")
def get_pdf(doc_name: str):
    pdf_path = _find_pdf_path(doc_name)
    if not pdf_path:
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")
    return FileResponse(
        pdf_path,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{os.path.basename(pdf_path)}"'},
    )


@app.get("/pdf/{doc_name}/page/{page_num}")
def get_pdf_page(doc_name: str, page_num: int):
    pdf_path = _find_pdf_path(doc_name)
    if not pdf_path:
        raise HTTPException(status_code=404, detail="PDF file not found on disk.")

    with fitz.open(pdf_path) as document:
        total_pages = len(document)
        if page_num < 1 or page_num > total_pages:
            raise HTTPException(status_code=404, detail=f"Page must be between 1 and {total_pages}.")
        raw_text = document.load_page(page_num - 1).get_text("text")
        text = raw_text.strip() if isinstance(raw_text, str) else ""

    return {
        "doc": os.path.basename(pdf_path),
        "page": page_num,
        "total_pages": total_pages,
        "text": text,
    }


@app.post("/ask")
def ask(req: AskRequest):
    question = req.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question is empty.")

    doc_filter = req.doc.strip() if req.doc else None
    text, sources = answer(question, doc_filter=doc_filter, history=req.history)
    return {
        "answer": text,
        "sources": [
            {"doc": s["doc"], "page": s["page"], "distance": round(s["distance"], 3)}
            for s in sources
        ],
    }


@app.post("/action")
def text_action(req: ActionRequest):
    action = req.action.strip().lower()
    selected = req.text.strip()
    if action not in {"explain", "summarise", "rewrite"}:
        raise HTTPException(status_code=400, detail="Action must be explain, summarise, or rewrite.")
    if not selected:
        raise HTTPException(status_code=400, detail="Selected text is empty.")

    try:
        result = run_text_action(action, selected, doc_name=req.doc, page=req.page)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"LLM error: {e}")

    sources = []
    if req.doc and req.page:
        sources.append({"doc": req.doc, "page": req.page, "distance": 0.0})
    return {"answer": result, "sources": sources}
class QuizRequest(BaseModel):
    doc: str


class QuizResult(BaseModel):
    doc: str
    page: int
    correct: bool


@app.post("/quiz")
def quiz(req: QuizRequest):
    try:
        questions = make_quiz(req.doc)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Quiz failed: {e}")
    if not questions:
        raise HTTPException(status_code=422, detail="Couldn't make a quiz from this document.")
    return {"questions": questions}


@app.post("/quiz/result")
def quiz_result(req: QuizResult):
    record(req.doc, req.page, req.correct)
    return {"ok": True}