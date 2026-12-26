import json
from rag import retrieve

with open("eval_questions.json", encoding="utf-8") as f:
    tests = json.load(f)

hits_at = {1: 0, 3: 0, 6: 0}
mrr = answerable = refused = unanswerable = 0

for t in tests:
    found = [h["page"] for h in retrieve(t["question"], doc_filter=t["doc"])]

    if not t["pages"]:
        unanswerable += 1
        refused += not found
        continue

    answerable += 1
    rank = next((i for i, p in enumerate(found, 1) if p in t["pages"]), None)
    if rank:
        mrr += 1 / rank
        for k in hits_at:
            hits_at[k] += rank <= k
    else:
        print(f"MISS: {t['question']} | expected {t['pages']} | got {found}")

if answerable:
    for k, n in hits_at.items():
        print(f"Hit@{k}: {n / answerable:.2f}")
    print(f"MRR: {mrr / answerable:.2f}")
if unanswerable:
    print(f"Correct refusals: {refused / unanswerable:.2f}")