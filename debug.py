from index_and_search import model, collection

print("Chunks in database:", collection.count())

for q in ["what are routing protocols", "longest prefix matching"]:
    emb = model.encode([q]).tolist()
    res = collection.query(query_embeddings=emb, n_results=3)
    documents = res["documents"] or [[]]
    metadatas = res["metadatas"] or [[]]
    distances = res["distances"] or [[]]
    print(f"\nQuestion: {q}")
    for text, meta, dist in zip(documents[0], metadatas[0], distances[0]):
        print(f"  distance {dist:.3f} | page {meta['page']} | {text[:100]!r}")
        