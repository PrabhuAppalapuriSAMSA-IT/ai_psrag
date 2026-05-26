"""
Codebase Ingestion — Odoo 18/19 Custom Addons → ChromaDB
=========================================================
Indexes all Python/XML/CSV/JS files from the configured
Odoo directories into a local ChromaDB vector store.

Usage:
    python3 ai_psrag/context/ingest.py
    python3 ai_psrag/context/ingest.py --reset   # wipe and rebuild
"""

import sys
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from ai_psrag.config import (
    CHROMA_DB_PATH, INGEST_PATHS, INGEST_EXTENSIONS,
    INGEST_EXCLUDE_DIRS, CHUNK_SIZE, CHUNK_OVERLAP, MODEL_EMBED,
    OLLAMA_BASE_URL,
)

from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_community.embeddings import OllamaEmbeddings
from langchain_chroma import Chroma
from rich.console import Console
from rich.progress import track

console = Console()

BATCH_SIZE = 500  # chunks per ChromaDB write — avoids OOM on large ingests


def collect_files(paths):
    files = []
    for base in paths:
        base = Path(base)
        if not base.exists():
            console.print(f"[yellow]⚠ Path not found: {base}[/yellow]")
            continue
        for f in base.rglob("*"):
            if f.is_file() and f.suffix in INGEST_EXTENSIONS:
                if not any(ex in f.parts for ex in INGEST_EXCLUDE_DIRS):
                    files.append(f)
    return sorted(set(files))


def load_documents(files):
    from langchain_core.documents import Document
    docs = []
    for f in track(files, description="Loading files..."):
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
            if not text.strip():
                continue
            docs.append(Document(
                page_content=text,
                metadata={
                    "source":    str(f),
                    "filename":  f.name,
                    "extension": f.suffix,
                    "module":    f.parts[-3] if len(f.parts) >= 3 else "",
                }
            ))
        except Exception as e:
            console.print(f"[red]Error reading {f}: {e}[/red]")
    return docs


def split_documents(docs):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=CHUNK_SIZE,
        chunk_overlap=CHUNK_OVERLAP,
        separators=["\nclass ", "\ndef ", "\n\n", "\n", " "],
    )
    return splitter.split_documents(docs)


def build_vectorstore(chunks, reset=False):
    import shutil, os

    embeddings = OllamaEmbeddings(
        model=MODEL_EMBED,
        base_url=OLLAMA_BASE_URL,
    )

    # Write to a staging directory so the live collection is never touched
    # until the new index is fully built.  os.rename() is atomic on the same
    # filesystem — in-flight reads on the old path finish normally.
    staging = CHROMA_DB_PATH.parent / (CHROMA_DB_PATH.name + "_staging")
    old     = CHROMA_DB_PATH.parent / (CHROMA_DB_PATH.name + "_old")

    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    console.print(f"[blue]Writing {len(chunks)} chunks to staging area...[/blue]")

    vectorstore = None
    for i in track(range(0, len(chunks), BATCH_SIZE), description="Indexing batches..."):
        batch = chunks[i : i + BATCH_SIZE]
        if vectorstore is None:
            vectorstore = Chroma.from_documents(
                documents=batch,
                embedding=embeddings,
                persist_directory=str(staging),
                collection_name="odoo19_codebase",
            )
        else:
            vectorstore.add_documents(batch)

    # Atomic swap: staging → live, old live → cleanup
    if CHROMA_DB_PATH.exists():
        if old.exists():
            shutil.rmtree(old)
        os.rename(CHROMA_DB_PATH, old)
    os.rename(staging, CHROMA_DB_PATH)
    if old.exists():
        shutil.rmtree(old)

    console.print("[green]✓ Atomic swap complete — live index updated.[/green]")
    return vectorstore


def main():
    parser = argparse.ArgumentParser(description="Odoo Codebase → ChromaDB")
    parser.add_argument("--reset", action="store_true", help="(no-op: ingest always rebuilds via staging swap)")
    args = parser.parse_args()

    console.print("\n[bold blue]Odoo 18/19 Codebase Ingestion[/bold blue]")
    console.print(f"Indexing: {[str(p) for p in INGEST_PATHS]}\n")

    files  = collect_files(INGEST_PATHS)
    console.print(f"[green]{len(files)} files found[/green]")

    docs   = load_documents(files)
    console.print(f"[green]{len(docs)} documents loaded[/green]")

    chunks = split_documents(docs)
    console.print(f"[green]{len(chunks)} chunks created[/green]")

    build_vectorstore(chunks)

    console.print("\n[bold green]✓ Indexing complete![/bold green]")
    console.print(f"  Vector store: {CHROMA_DB_PATH}")


if __name__ == "__main__":
    main()