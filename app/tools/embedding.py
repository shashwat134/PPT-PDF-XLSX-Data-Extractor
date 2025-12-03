import os
import logging
from typing import List, Dict, Any
from openai import OpenAI

logger = logging.getLogger(__name__)


class EmbeddingGenerator:
    """
    Generate vector embeddings using OpenAI's embedding models
    """
    
    def __init__(self):
        openai_api_key = os.getenv("OPENAI_API_KEY", "")
        self.client = OpenAI(api_key=openai_api_key)
        
        # Embedding model configuration
        self.model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
        self.dimensions = int(os.getenv("EMBEDDING_DIMENSIONS", "1536"))
        
        logger.info(f"Embedding Generator initialized with model: {self.model}")
    
    async def generate_embedding(self, text: str) -> List[float]:

        try:
            if not text or not text.strip():
                logger.warning("Empty text provided for embedding")
                return [0.0] * self.dimensions
            
            # Truncate text if too long (OpenAI has token limits)
            max_chars = 8000  # Approximate limit
            if len(text) > max_chars:
                text = text[:max_chars]
                logger.warning(f"Text truncated to {max_chars} characters for embedding")
            
            # Generate embedding
            response = self.client.embeddings.create(
                model=self.model,
                input=text,
                dimensions=self.dimensions
            )
            
            embedding = response.data[0].embedding
            
            return embedding
            
        except Exception as e:
            logger.error(f"Failed to generate embedding: {str(e)}")
            # Return zero vector on error
            return [0.0] * self.dimensions
    
    async def generate_embeddings_batch(self, texts: List[str]) -> List[List[float]]:

        try:
            if not texts:
                return []
            
            # Filter empty texts and truncate long ones
            processed_texts = []
            for text in texts:
                if text and text.strip():
                    if len(text) > 8000:
                        processed_texts.append(text[:8000])
                    else:
                        processed_texts.append(text)
                else:
                    processed_texts.append(" ")  # Placeholder for empty
            
            # Generate embeddings in batch
            response = self.client.embeddings.create(
                model=self.model,
                input=processed_texts,
                dimensions=self.dimensions
            )
            
            embeddings = [item.embedding for item in response.data]
            
            logger.info(f"Generated {len(embeddings)} embeddings in batch")
            
            return embeddings
            
        except Exception as e:
            logger.error(f"Failed to generate batch embeddings: {str(e)}")
            # Return zero vectors on error
            return [[0.0] * self.dimensions for _ in texts]
    
    def extract_text_from_llamaparse(self, llamaparse_data: Dict[str, Any]) -> str:

        if not llamaparse_data or "pages" not in llamaparse_data:
            return ""
        
        texts = []
        
        for page in llamaparse_data.get("pages", []):
            # Use markdown if available, otherwise plain text
            if "md" in page and page["md"]:
                texts.append(page["md"])
            elif "text" in page and page["text"]:
                texts.append(page["text"])
        
        combined_text = "\n\n".join(texts)
        return combined_text.strip()
    
    async def generate_slide_embeddings(self, slide_result: Dict[str, Any]) -> Dict[str, Any]:

        try:
            llamaparse_data = slide_result.get("llamaparse_data")
            
            # Only generate embeddings if slide has LlamaParse data
            if llamaparse_data and llamaparse_data.get("pages"):
                # Extract text from LlamaParse data
                text = self.extract_text_from_llamaparse(llamaparse_data)
                
                if text:
                    # Generate embedding
                    embedding = await self.generate_embedding(text)
                    
                    # Add embedding to slide result
                    slide_result["embedding"] = embedding
                    slide_result["embedding_model"] = self.model
                    slide_result["embedding_dimensions"] = self.dimensions
                    
                    logger.info(
                        f"Generated embedding for slide {slide_result.get('slide_number')} "
                        f"({len(embedding)} dimensions)"
                    )
                else:
                    slide_result["embedding"] = None
                    logger.info(f"No text to embed for slide {slide_result.get('slide_number')}")
            else:
                slide_result["embedding"] = None
                logger.info(f"No LlamaParse data for slide {slide_result.get('slide_number')}")
            
            return slide_result
            
        except Exception as e:
            logger.error(f"Failed to generate slide embedding: {str(e)}")
            slide_result["embedding"] = None
            return slide_result