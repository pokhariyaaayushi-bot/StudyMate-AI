import glob, json, os, random
import pymupdf as fitz
from google.genai import types
from rag import client, LLM_MODEL, BASE_DIR

PER_FILE = 15

# filename -> path (uploads wins if a file is in both folders)
pdfs = {}
for folder in ("documents", "uploads"):
    for path in glob.glob(os.path.join(BASE_DIR, folder, "*.pdf")):
        pdfs[os.path.basename(path)] = path

tests = []
for doc, path in pdfs.items():
    with fitz.open(path) as pdf:
        pages = []
        for idx in range(len(pdf)):
            raw_text = pdf.load_page(idx).get_text("text")
            text = raw_text.strip() if isinstance(raw_text, str) else ""
            if len(text) > 200:
                pages.append((idx + 1, text))
    if not pages:
        print(f"Skipped {doc}: not enough text")
        continue
    sample = random.sample(pages, min(PER_FILE, len(pages)))

    prompt = (
        "For each page below, write one exam-style question that the page answers. "
        "Use different wording from the page, and don't mention page numbers. "
        'Return a JSON list of {"question": str, "page": int}.\n\n'
        + "\n\n".join(f"PAGE {i}:\n{t}" for i, t in sample)
    )
    response = client.models.generate_content(
        model=LLM_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(response_mime_type="application/json"),
    )
    if not response.text:
        print(f"Skipped {doc}: empty response from model")
        continue
    made = [{"question": q["question"], "doc": doc, "pages": [q["page"]]}
            for q in json.loads(response.text)]
    tests += made
    print(f"{doc}: {len(made)} questions")

# Unanswerable questions, searched across all documents
for q in ["Who won the 2011 Cricket World Cup?", "How does photosynthesis work?",
          "What is the capital of France?", "Explain Newton's third law.",
          "How do you make pasta?"]:
    tests.append({"question": q, "doc": None, "pages": []})

with open("eval_questions.json", "w", encoding="utf-8") as f:
    json.dump(tests, f, indent=2)
print(f"Saved {len(tests)} questions")