from langchain_classic.retrievers import EnsembleRetriever

from app.rag.bm25 import BM25
from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)


class Retriever:
    """Hybrid retriever: Qdrant dense search + BM25 keyword search (0.5 / 0.5).

    If no vector store is available (Qdrant unreachable, missing key), it falls
    back to BM25 only so the assistant keeps answering policy questions.
    """

    def __init__(self, documents, vectorstore=None, k: int = 3):
        try:
            bm25_retriever = BM25().create_retriever(documents)
            bm25_retriever.k = k

            if vectorstore is not None:
                dense_retriever = vectorstore.as_retriever(search_kwargs={"k": k})
                self.retriever = EnsembleRetriever(
                    retrievers=[dense_retriever, bm25_retriever],
                    weights=[0.5, 0.5],
                )
                self.mode = "hybrid"
            else:
                self.retriever = bm25_retriever
                self.mode = "bm25"

            logger.info(f"Retriever initialized (mode={self.mode})")

        except Exception as e:
            raise CustomException("Failed to initialize retriever", e)

    def similarity_search(self, query):
        try:
            return self.retriever.invoke(query)
        except Exception as e:
            if self.mode == "hybrid":
                # Qdrant hiccup at query time: degrade instead of failing the request.
                logger.warning(f"Dense retrieval failed, using BM25 only: {e}")
                bm25 = self.retriever.retrievers[1]
                return bm25.invoke(query)
            raise CustomException("Retrieval failed", e)
