import requests
import streamlit as st

API = "http://127.0.0.1:8000"

st.set_page_config(page_title="StudyMate AI", page_icon="📚")
st.title("📚 StudyMate AI")
st.caption("Ask questions about your notes. Answers come only from your documents.")

# ---------- Sidebar: upload + document list ----------
with st.sidebar:
    st.header("Your documents")
    uploaded = st.file_uploader("Upload a PDF", type="pdf")
    if uploaded and st.button("Index this PDF"):
        with st.spinner("Reading and indexing..."):
            r = requests.post(
                f"{API}/upload",
                files={"file": (uploaded.name, uploaded.getvalue(), "application/pdf")},
                timeout=300,
            )
        if r.ok:
            st.success(f"Indexed {r.json()['chunks_indexed']} chunks")
        else:
            st.error(r.json().get("detail", "Upload failed"))

    try:
        docs = requests.get(f"{API}/documents", timeout=10).json()["documents"]
        for d in docs:
            st.write("•", d)
    except requests.exceptions.RequestException:
        st.warning("Backend not running. Start uvicorn first.")

# ---------- Chat ----------
if "messages" not in st.session_state:
    st.session_state.messages = []

for m in st.session_state.messages:
    with st.chat_message(m["role"]):
        st.markdown(m["content"])
        if m.get("sources"):
            with st.expander("Sources"):
                for s in m["sources"]:
                    st.write(f"{s['doc']}, page {s['page']} (distance {s['distance']})")

if question := st.chat_input("Ask a question about your documents"):
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                r = requests.post(f"{API}/ask", json={"question": question}, timeout=120)
                data = r.json() if r.ok else {"answer": r.json().get("detail", "Error"), "sources": []}
            except requests.exceptions.RequestException as e:
                data = {"answer": f"Could not reach backend: {e}", "sources": []}

        st.markdown(data["answer"])
        if data["sources"]:
            with st.expander("Sources"):
                for s in data["sources"]:
                    st.write(f"{s['doc']}, page {s['page']} (distance {s['distance']})")

    st.session_state.messages.append(
        {"role": "assistant", "content": data["answer"], "sources": data["sources"]}
    )