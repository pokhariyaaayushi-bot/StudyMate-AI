import json

import numpy as np
from google.genai import types
from sklearn.cluster import KMeans
from sklearn.decomposition import PCA
from sklearn.metrics import silhouette_score

from rag import LLM_MODEL, client, collection

cache = {}


def topic_map(doc):
    data = collection.get(where={"doc": doc}, include=["embeddings", "documents", "metadatas"])
    texts = data["documents"]
    embeddings = data["embeddings"]
    metadatas = data["metadatas"]
    if texts is None or embeddings is None or metadatas is None or len(texts) < 10:
        return None
    key = (doc, hash(tuple(texts)))
    if key in cache:
        return cache[key]

    X = np.array(embeddings)

    # Try several cluster counts and keep the best-separated one
    best = None
    for k in range(3, min(8, len(texts) - 1) + 1):
        km = KMeans(n_clusters=k, n_init=10, random_state=42).fit(X)
        score = silhouette_score(X, km.labels_, metric="cosine")
        if best is None or score > best[0]:
            best = (score, km)
    if best is None:
        return None
    km = best[1]
    labels = km.labels_
    centers = km.cluster_centers_
    if labels is None or centers is None:
        return None

    # Name each cluster from the chunks closest to its centre
    samples = []
    for c, centre in enumerate(centers):
        members = np.where(labels == c)[0]
        nearest = members[np.argsort(np.linalg.norm(X[members] - centre, axis=1))[:3]]
        samples.append(f"GROUP {c}:\n" + "\n".join(texts[i][:400] for i in nearest))

    names = [f"Topic {c + 1}" for c in range(len(samples))]
    named = False
    try:
        response = client.models.generate_content(
            model=LLM_MODEL,
            contents="Give each group a topic name of 2-4 words. Return a JSON list "
                     "of strings in group order.\n\n" + "\n\n".join(samples),
            config=types.GenerateContentConfig(response_mime_type="application/json"),
        )
        if response.text:
            result = json.loads(response.text)
            if len(result) == len(names):
                names, named = [str(n) for n in result], True
    except Exception as e:
        print("Topic naming failed:", e)

    xy = PCA(n_components=2).fit_transform(X)
    ptp = np.ptp(xy, axis=0)
    span = np.where(ptp == 0, 1.0, ptp)
    xy = (xy - xy.min(axis=0)) / span
    points = []
    for (x, y), t, m in zip(xy, labels, metadatas):
        raw_page = m.get("page") if m else None
        page = raw_page if isinstance(raw_page, int) else 0
        points.append({"x": float(x), "y": float(y), "topic": int(t), "page": page})
    result = {"topics": names, "points": points}
    if named:
        cache[key] = result
    return result