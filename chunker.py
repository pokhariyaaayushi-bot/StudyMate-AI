import pymupdf as fitz   # same code works, warning disappears


def extract_text_from_pdf(pdf_path):
    pages = []
    with fitz.open(pdf_path) as document:   # auto-closes the file
        for page_index in range(len(document)):
            page_number = page_index + 1
            raw_text = document.load_page(page_index).get_text("text")
            text = raw_text.strip() if isinstance(raw_text, str) else ""
            if text:                         # skip blank / scanned pages
                pages.append({"page": page_number, "text": text})
    return pages


def create_chunks(pages, chunk_size=500, overlap=100):
    chunks = []
    for page in pages:
        text = page["text"]
        start = 0

        while start < len(text):
            end = min(start + chunk_size, len(text))

            # avoid cutting a word in half: move end back to the last space
            if end < len(text):
                last_space = text.rfind(" ", start, end)
                if last_space > start:
                    end = last_space

            chunk_text = text[start:end].strip()
            if len(chunk_text) > 50:         # ignore tiny leftovers
                chunks.append({
                    "id": len(chunks),
                    "page": page["page"],
                    "text": chunk_text,
                })

            if end >= len(text):             # reached the end of the page
                break
            start = max(end - overlap, start + 1)   # guarantees progress

    return chunks


if __name__ == "__main__":
    pdf_path = input("Enter PDF path: ").strip().strip('"')

    try:
        pages = extract_text_from_pdf(pdf_path)
    except Exception as e:
        print("Could not read PDF:", e)
        raise SystemExit(1)

    chunks = create_chunks(pages)

    print(f"\nTotal pages with text: {len(pages)}")
    print(f"Total chunks: {len(chunks)}")

    for chunk in chunks[:3]:                 # preview only first 3
        print(f"\n--- Chunk {chunk['id']} (page {chunk['page']}) ---")
        print(chunk["text"])