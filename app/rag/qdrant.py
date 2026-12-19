import uuid

from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointIdsList, VectorParams
from langchain_qdrant import QdrantVectorStore

from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)


def _make_client(qdrant_url: str, api_key: str | None) -> QdrantClient:
    """Build a Qdrant client. ':memory:' gives an in-process instance (tests / no server)."""
    if qdrant_url == ":memory:":
        return QdrantClient(location=":memory:")
    return QdrantClient(url=qdrant_url, api_key=api_key or None, timeout=20)


def _doc_id(doc) -> str:
    """Stable point id so re-uploads overwrite instead of duplicating."""
    key = f"{doc.metadata.get('source', '')}::{doc.page_content}"
    return str(uuid.uuid5(uuid.NAMESPACE_URL, key))


class QdrantDB:

    def __init__(self, qdrant_url: str, collection_name: str, vector_size: int, api_key: str = None):
        try:
            self.qdrant_url = qdrant_url
            self.api_key = api_key
            self.collection_name = collection_name
            self.vector_size = vector_size

            logger.info(f"Connecting to Qdrant at {qdrant_url}...")
            self.client = _make_client(qdrant_url, api_key)

        except Exception as e:
            logger.error(f"Failed to connect to Qdrant: {e}")
            raise CustomException("Failed to connect to Qdrant", e)

    # ── inspection ──────────────────────────────────────────────────────────
    def _existing_vector_size(self) -> int | None:
        """Vector size of the existing collection, or None if it doesn't exist."""
        if not self.client.collection_exists(self.collection_name):
            return None
        info = self.client.get_collection(self.collection_name)
        vectors = info.config.params.vectors
        # Unnamed vector config → VectorParams; named configs → dict[name, VectorParams]
        if isinstance(vectors, dict):
            first = next(iter(vectors.values()), None)
            return first.size if first else None
        return vectors.size

    def existing_ids(self) -> set[str]:
        ids, offset = set(), None
        while True:
            points, offset = self.client.scroll(
                collection_name=self.collection_name, limit=256, offset=offset,
                with_payload=False, with_vectors=False,
            )
            ids.update(str(p.id) for p in points)
            if offset is None:
                return ids

    def count(self) -> int:
        return self.client.count(collection_name=self.collection_name, exact=True).count

    def collection_exists_with_data(self) -> bool:
        try:
            return self._existing_vector_size() == self.vector_size and self.count() > 0
        except Exception as e:
            logger.warning(f"Collection check for '{self.collection_name}': {e}")
            return False

    # ── setup ───────────────────────────────────────────────────────────────
    def create_collection(self, recreate: bool = False):
        if recreate and self.client.collection_exists(self.collection_name):
            logger.info(f"Deleting collection '{self.collection_name}' (vector size changed)")
            self.client.delete_collection(self.collection_name)
        if not self.client.collection_exists(self.collection_name):
            logger.info(f"Creating collection '{self.collection_name}' ({self.vector_size}-d, cosine)")
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(size=self.vector_size, distance=Distance.COSINE),
            )

    def vector_store(self, embedding_model) -> QdrantVectorStore:
        return QdrantVectorStore(
            client=self.client,
            collection_name=self.collection_name,
            embedding=embedding_model,
        )

    def upload_document(self, documents, embedding_model):
        if not documents:
            raise ValueError("No documents to upload.")
        logger.info(f"Uploading {len(documents)} chunks to Qdrant...")
        store = self.vector_store(embedding_model)
        store.add_documents(documents, ids=[_doc_id(d) for d in documents], batch_size=64)
        logger.info("Documents uploaded successfully.")
        return store

    def sync(self, documents, embedding_model) -> QdrantVectorStore:
        """Make the collection match the knowledge base and return a ready vector store.

        Handles the cases that used to break retrieval silently:
          * collection created by an older embedding model (e.g. 768-d bge) while the
            app now embeds with text-embedding-3-small (1536-d) → recreate it;
          * collection missing or empty → create and upload;
          * KB edited → upload new/edited chunks, delete outdated ones.
        """
        existing_size = self._existing_vector_size()
        if existing_size is not None and existing_size != self.vector_size:
            logger.warning(
                f"Collection '{self.collection_name}' has {existing_size}-d vectors but the "
                f"embedding model produces {self.vector_size}-d. Recreating it."
            )
            print(
                f"[qdrant] '{self.collection_name}' is {existing_size}-d, expected "
                f"{self.vector_size}-d → recreating and re-indexing"
            )
            self.create_collection(recreate=True)
        else:
            self.create_collection()

        # Point ids are a hash of the chunk text (_doc_id), so comparing ids
        # tells us exactly which chunks were added, edited or removed.
        # (Comparing only the count missed edits that kept the same count.)
        wanted = {_doc_id(d): d for d in documents}
        existing = self.existing_ids()

        stale = [pid for pid in existing if pid not in wanted]
        missing = [d for pid, d in wanted.items() if pid not in existing]

        if stale:
            print(f"[qdrant] removing {len(stale)} outdated chunks")
            self.client.delete(collection_name=self.collection_name, points_selector=PointIdsList(points=stale))
        if missing:
            print(f"[qdrant] indexing {len(missing)} new or edited chunks")
            return self.upload_document(missing, embedding_model)

        print(f"[qdrant] '{self.collection_name}' up to date ({len(existing)} chunks)")
        return self.vector_store(embedding_model)
