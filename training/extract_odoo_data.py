"""
Universal Odoo Data Extractor (XML-RPC)
======================================
Extracts data from any Odoo instance (local or Odoo.sh) via XML-RPC.
"""

import sys
import xmlrpc.client
import json
import re
import os
import getpass
from pathlib import Path
from dotenv import load_dotenv
from xmlrpc.client import Transport, SafeTransport

sys.path.insert(0, str(Path(__file__).parent.parent.parent))


class OdooTransport(Transport):
    """XML-RPC transport that injects X-Odoo-Database header (required by Odoo 19)."""
    def __init__(self, db: str, use_https=False):
        super().__init__()
        self._db = db
        self._use_https = use_https

    def send_content(self, connection, request_body):
        connection.putheader("Content-Type", "text/xml")
        connection.putheader("Content-Length", str(len(request_body)))
        connection.putheader("X-Odoo-Database", self._db)
        connection.endheaders(request_body)


class OdooSafeTransport(SafeTransport):
    """HTTPS version of OdooTransport."""
    def __init__(self, db: str):
        super().__init__()
        self._db = db

    def send_content(self, connection, request_body):
        connection.putheader("Content-Type", "text/xml")
        connection.putheader("Content-Length", str(len(request_body)))
        connection.putheader("X-Odoo-Database", self._db)
        connection.endheaders(request_body)


def make_proxy(url: str, db: str) -> xmlrpc.client.ServerProxy:
    transport = OdooSafeTransport(db) if url.startswith("https") else OdooTransport(db)
    return xmlrpc.client.ServerProxy(url, transport=transport)

# Path setup
BASE = Path("/Users/admin/PycharmProjects/19.0")
load_dotenv(BASE / "ai_psrag" / ".env")

OUTPUT = BASE / "ai_psrag/training/data"
OUTPUT.mkdir(parents=True, exist_ok=True)

def clean_html(raw_html):
    if not raw_html:
        return ""
    # Remove HTML tags and extra whitespace
    cleanr = re.compile('<.*?>')
    cleantext = re.sub(cleanr, '', raw_html)
    cleantext = re.sub(r'\s+', ' ', cleantext)
    return cleantext.strip()

def to_mlx_format(pair):
    """Formats for MLX-LM training."""
    return {
        "text": f"<|im_start|>user\n{pair['prompt']}<|im_end|>\n<|im_start|>assistant\n{pair['completion']}<|im_end|>"
    }

ARTICLES_COLLECTION = "odoo_knowledge_articles"


def ingest_articles_to_chromadb(articles_raw: list):
    """
    Stores knowledge articles in a dedicated ChromaDB collection with visibility metadata.
    Each article is stored as a Document so it can be filtered by visibility at search time.
    The collection is wiped and rebuilt on every run to stay in sync with Odoo.
    """
    from ai_psrag.config import CHROMA_DB_PATH, MODEL_EMBED, OLLAMA_BASE_URL
    from langchain_community.embeddings import OllamaEmbeddings
    from langchain_chroma import Chroma
    from langchain_core.documents import Document
    import shutil

    if not articles_raw:
        print("  ✗ No articles to ingest into ChromaDB.")
        return

    import os
    collection_path = CHROMA_DB_PATH.parent / "chroma_articles"
    staging         = CHROMA_DB_PATH.parent / "chroma_articles_staging"
    old             = CHROMA_DB_PATH.parent / "chroma_articles_old"

    if staging.exists():
        shutil.rmtree(staging)
    staging.mkdir(parents=True)

    def _access_label(art):
        perm   = art.get('internal_permission') or 'none'
        public = art.get('is_article_visible_by_everyone', False)
        if public:
            return 'public'
        if perm in ('write', 'read'):
            return 'internal'
        return 'members_only'

    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=1200,    # safe for nomic-embed-text (8192 token limit)
        chunk_overlap=100,
        separators=["\n\n", "\n", ". ", " "],
    )

    chunks = []
    for art in articles_raw:
        body_text = clean_html(art.get('body', ''))
        if not art['name'] or not body_text:
            continue
        parent = art.get('parent_id')
        meta = {
            "article_id":          art['id'],
            "name":                art['name'],
            "access":              _access_label(art),
            "internal_permission": art.get('internal_permission') or 'none',
            "is_public":           str(art.get('is_article_visible_by_everyone', False)),
            "parent":              parent[1] if parent else "",
        }
        for chunk in splitter.split_text(body_text):
            chunks.append(Document(page_content=chunk, metadata=meta))

    if not chunks:
        print("  ✗ No article content to embed.")
        return

    print(f"  Embedding {len(chunks)} chunks from {len(articles_raw)} articles...")
    try:
        from langchain_ollama import OllamaEmbeddings as OllamaEmbeddingsNew
        embeddings = OllamaEmbeddingsNew(model=MODEL_EMBED, base_url=OLLAMA_BASE_URL)
    except ImportError:
        embeddings = OllamaEmbeddings(model=MODEL_EMBED, base_url=OLLAMA_BASE_URL)

    Chroma.from_documents(
        documents=chunks,
        embedding=embeddings,
        persist_directory=str(staging),
        collection_name=ARTICLES_COLLECTION,
    )

    # Atomic swap — live collection is never touched until the new one is ready
    if collection_path.exists():
        if old.exists():
            shutil.rmtree(old)
        os.rename(collection_path, old)
    os.rename(staging, collection_path)
    if old.exists():
        shutil.rmtree(old)

    from collections import Counter
    access_counts = Counter(c.metadata['access'] for c in chunks)
    print(f"  ✓ Stored {len(chunks)} chunks in ChromaDB at {collection_path}")
    for acc, cnt in access_counts.items():
        print(f"      {acc}: {cnt} chunks")


def main():
    print("\n--- Universal Odoo XML-RPC Data Extractor ---")
    
    # Try loading from .env
    env_url  = os.getenv("ODOO_URL")
    env_db   = os.getenv("ODOO_DB")
    env_user = os.getenv("ODOO_USER")
    env_pwd  = os.getenv("ODOO_PASSWORD")

    print(f"Current Config: URL={env_url or 'None'}, DB={env_db or 'None'}, User={env_user or 'None'}")
    
    if all([env_url, env_db, env_user, env_pwd]):
        print("Using credentials from .env (press Enter to accept or type to override)")
    url      = input(f"Odoo URL [{env_url}]: ").strip() or env_url
    db       = input(f"Database Name [{env_db}]: ").strip() or env_db
    username = input(f"Username/Email [{env_user}]: ").strip() or env_user

    if env_pwd:
        use_env_pwd = input("Use password/API key from .env? [Y/n]: ").strip().lower() != 'n'
        password = env_pwd if use_env_pwd else getpass.getpass("Password/API Key: ").strip()
    else:
        password = getpass.getpass("Password/API Key: ").strip()

    if not all([url, db, username, password]):
        print("Error: Missing credentials.")
        return

    print(f"\nConnecting to {url}...")
    try:
        common = make_proxy(f'{url}/xmlrpc/2/common', db)
        uid = common.authenticate(db, username, password, {})
        if not uid:
            print("Authentication failed! Please check your credentials.")
            return

        models = make_proxy(f'{url}/xmlrpc/2/object', db)
        all_pairs = []
        raw_articles = []  # kept for ChromaDB ingest

        # 1. Extract Knowledge Articles
        print("Extracting Knowledge Articles...")
        try:
            # Odoo 19 enterprise uses internal_permission + is_article_visible_by_everyone
            # (no 'visibility' field — that was a different version)
            articles = models.execute_kw(db, uid, password, 'knowledge.article', 'search_read',
                [[['active', '=', True]]],
                {'fields': ['name', 'body', 'internal_permission',
                            'is_article_visible_by_everyone', 'parent_id']})

            def _access_label(art):
                perm    = art.get('internal_permission') or 'none'
                public  = art.get('is_article_visible_by_everyone', False)
                if public:
                    return 'public'
                if perm in ('write', 'read'):
                    return 'internal'
                return 'members_only'

            for art in articles:
                body_text = clean_html(art.get('body', ''))
                if not art['name'] or not body_text:
                    continue
                access = _access_label(art)
                parent = art.get('parent_id')
                parent_str = f" (section: {parent[1]})" if parent else ""
                all_pairs.append({
                    "prompt": f"What is written in the knowledge article '{art['name']}'?",
                    "completion": (
                        f"The article '{art['name']}'{parent_str} "
                        f"[access: {access}] contains the following information:\n\n{body_text}"
                    ),
                    "_meta": {
                        "access": access,
                        "internal_permission": art.get('internal_permission') or 'none',
                        "is_public": art.get('is_article_visible_by_everyone', False),
                        "article_id": art['id'],
                    },
                })
            raw_articles = articles
            print(f"  ✓ Found {len(articles)} articles.")
        except Exception as e:
            print(f"  ✗ Knowledge module not found or accessible: {e}")

        # 2. Extract Product Data
        print("Extracting Product Data...")
        try:
            products = models.execute_kw(db, uid, password, 'product.template', 'search_read', 
                [[['active', '=', True]]], 
                {'fields': ['name', 'description_sale', 'categ_id']})
            
            for prod in products:
                desc = clean_html(prod.get('description_sale', '')) or "No description available."
                categ = prod['categ_id'][1] if prod.get('categ_id') else "Unknown"
                all_pairs.append({
                    "prompt": f"Give me details about product '{prod['name']}'.",
                    "completion": f"Product: {prod['name']}\nCategory: {categ}\nDescription: {desc}"
                })
            print(f"  ✓ Found {len(products)} products.")
        except Exception as e:
            print(f"  ✗ Product module not accessible: {e}")

        if not all_pairs:
            print("No data extracted.")
            return

        # Save to JSONL (strip internal _meta key before writing)
        output_file = OUTPUT / "odoo_data.jsonl"
        with open(output_file, "w", encoding="utf-8") as f:
            for pair in all_pairs:
                record = to_mlx_format({k: v for k, v in pair.items() if k != '_meta'})
                f.write(json.dumps(record, ensure_ascii=False) + "\n")

        # Also save a metadata sidecar for future ChromaDB ingestion (Option B)
        meta_file = OUTPUT / "odoo_articles_meta.jsonl"
        with open(meta_file, "w", encoding="utf-8") as f:
            for pair in all_pairs:
                if '_meta' in pair:
                    row = {**pair['_meta'], "name": pair['prompt'].split("'")[1]}
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
        
        print(f"\n✓ Successfully saved {len(all_pairs)} pairs to {output_file}")

        # Ingest articles into ChromaDB with visibility metadata
        print("\nIngesting Knowledge Articles into ChromaDB...")
        try:
            ingest_articles_to_chromadb(raw_articles)
        except Exception as e:
            print(f"  ✗ ChromaDB ingest failed: {e}")

    except Exception as e:
        print(f"Connection error: {e}")

if __name__ == "__main__":
    main()
