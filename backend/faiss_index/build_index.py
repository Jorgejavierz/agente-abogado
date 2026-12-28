# backend/faiss_index/build_index.py

import os
import re
import faiss
import pickle
from sentence_transformers import SentenceTransformer
from backend.routes.pdf import extraer_texto_pdf

model = SentenceTransformer("all-MiniLM-L6-v2")

# Carpeta al mismo nivel que backend (ejecutar desde la raíz del proyecto)
DOCS_DIR = "Documentos legales"
INDEX_PATH = "backend/faiss_index/index.faiss"
CORPUS_PATH = "backend/faiss_index/corpus.pkl"

MIN_CHARS = 40
TARGET_CHUNK = 800
MAX_CHUNK = 1200

ART_SPLIT = re.compile(
    r"(?=(?:^|\n)\s*(?:Art(?:ículo|\.)?\s*\d+))",
    re.IGNORECASE,
)


def chunk_texto(texto: str, fuente: str) -> list[dict]:
    """
    Parte el texto en chunks útiles para RAG jurídico.
    Prioriza cortes por artículo; si no, agrupa por tamaño.
    """
    texto = re.sub(r"[ \t]+", " ", texto)
    texto = re.sub(r"\n{3,}", "\n\n", texto).strip()
    if not texto:
        return []

    partes = [p.strip() for p in ART_SPLIT.split(texto) if p and p.strip()]
    if len(partes) <= 1:
        partes = [ln.strip() for ln in texto.split("\n") if ln.strip()]

    chunks = []
    buffer = ""

    def flush():
        nonlocal buffer
        t = buffer.strip()
        if len(t) >= MIN_CHARS:
            chunks.append({"texto": t, "fuente": fuente})
        buffer = ""

    for parte in partes:
        if re.match(r"(?i)^\s*Art(?:ículo|\.)?\s*\d+", parte) and buffer:
            flush()

        if len(parte) > MAX_CHUNK:
            if buffer:
                flush()
            inicio = 0
            while inicio < len(parte):
                fin = min(inicio + TARGET_CHUNK, len(parte))
                trozo = parte[inicio:fin].strip()
                if len(trozo) >= MIN_CHARS:
                    chunks.append({"texto": trozo, "fuente": fuente})
                inicio = fin
            continue

        candidato = (buffer + "\n" + parte).strip() if buffer else parte
        if len(candidato) <= MAX_CHUNK:
            buffer = candidato
            if len(buffer) >= TARGET_CHUNK:
                flush()
        else:
            flush()
            buffer = parte

    flush()
    return chunks


def cargar_documentos():
    """
    Carga PDFs y TXT, extrae texto y arma corpus con metadatos.
    """
    if not os.path.isdir(DOCS_DIR):
        print(f"❌ No existe la carpeta: {os.path.abspath(DOCS_DIR)}")
        print("   Creala al mismo nivel que 'backend' o ajustá DOCS_DIR.")
        return []

    corpus = []
    for archivo in os.listdir(DOCS_DIR):
        ruta = os.path.join(DOCS_DIR, archivo)
        if not os.path.isfile(ruta):
            continue

        nombre = archivo.lower()
        texto = None

        if nombre.endswith(".pdf"):
            with open(ruta, "rb") as f:
                texto = extraer_texto_pdf(f.read())
        elif nombre.endswith(".txt"):
            with open(ruta, "r", encoding="utf-8", errors="ignore") as f:
                texto = f.read()
        else:
            continue

        if not texto or not texto.strip():
            print(f"⚠️ No se pudo extraer texto de {archivo}, se descarta.")
            continue

        items = chunk_texto(texto, archivo)
        corpus.extend(items)
        print(f"✅ {archivo}: {len(items)} chunks indexados.")

    return corpus


def construir_indice(corpus):
    textos = [item["texto"] for item in corpus]
    embeddings = model.encode(textos, show_progress_bar=True)

    dimension = embeddings.shape[1]
    index = faiss.IndexFlatL2(dimension)
    index.add(embeddings)

    faiss.write_index(index, INDEX_PATH)
    with open(CORPUS_PATH, "wb") as f:
        pickle.dump(corpus, f)

    print(f"📚 Corpus total: {len(corpus)} chunks.")
    print(f"✅ Índice guardado en {INDEX_PATH}")
    print(f"✅ Corpus guardado en {CORPUS_PATH}")


if __name__ == "__main__":
    corpus = cargar_documentos()
    if corpus:
        construir_indice(corpus)
    else:
        print("⚠️ No se encontraron documentos válidos para indexar.")