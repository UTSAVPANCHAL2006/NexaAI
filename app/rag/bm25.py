import re

from langchain_community.retrievers import BM25Retriever

from app.common.logger import get_logger
from app.common.custom_exception import CustomException

logger = get_logger(__name__)


_TOKEN = re.compile(r"[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    """Lowercase word tokens with a light plural strip.

    BM25Retriever's default is str.split(): "Charges" != "charges" and
    "bounce?" != "bounce", so keyword search missed obvious matches.
    """
    out = []
    for tok in _TOKEN.findall(text.lower()):
        if len(tok) > 3 and tok.endswith("s") and not tok.endswith("ss"):
            tok = tok[:-1]
        out.append(tok)
    return out


class BM25:

    def create_retriever(self, documents):
        try:
            logger.info("Creating BM25 Retriever")
            
            retriever = BM25Retriever.from_documents(documents, preprocess_func=tokenize)
            retriever.k = 2
            
            logger.info("BM25 Retriever created successfully")
            
            return retriever
        
        except Exception as e:
            logger.error("Failed to create BM25 Retriever")
            raise CustomException(e)