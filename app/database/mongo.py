import os
import logging
from datetime import datetime
from typing import List, Dict, Optional
from pymongo import MongoClient, UpdateOne
from pymongo.collection import Collection
from pymongo.database import Database

logger = logging.getLogger(__name__)

class MongoDB:
    def __init__(self):
        self.client: Optional[MongoClient] = None
        self.db: Optional[Database] = None

    def connect_to_mongodb(self):
        """Connect to MongoDB if not already connected."""
        if self.client is None:
            try:
                # Changed to use os.getenv since core.settings is not available
                uri = os.getenv("MONGODB_URI")
                if not uri:
                    raise ValueError("MONGODB_URI environment variable is not set")
                
                db_name = os.getenv("MONGODB_DB_NAME", "ppt_processing")

                self.client = MongoClient(
                    uri, 
                    tlsAllowInvalidCertificates=True
                )
                self.db = self.client[db_name]
                
                # Initialize indexes after successful connection
                self._create_indexes()
                
                logger.info(f"[MongoDB] Connected to database: {db_name}")
            except Exception as e:
                logger.error(f"[MongoDB] Connection failed: {e}")
                raise e

    def close_mongodb_connection(self):
        """Close MongoDB connection."""
        if self.client is not None:
            self.client.close()
            self.client = None
            self.db = None
            logger.info("[MongoDB] Connection closed")

    def get_collection(self, collection_name: str) -> Collection:
        """
        Get a collection from the database. 
        Lazy loads connection if not established.
        """
        if self.db is None:
            logger.info("[MongoDB] Connection missing, reconnecting...")
            self.connect_to_mongodb()
        return self.db[collection_name]

    def _create_indexes(self):
        """Create required indexes on the specific collections."""
        try:
            # Job results indexes
            job_coll = self.get_collection("job_results")
            job_coll.create_index("job_id", unique=True)
            job_coll.create_index("status")
            job_coll.create_index("created_at")
            job_coll.create_index("file_hash") # Added index for the hash

            # Multimodal data indexes
            mm_coll = self.get_collection("multimodal_data")
            mm_coll.create_index([("job_id", 1), ("slide_number", 1)], unique=True)
            mm_coll.create_index("job_id")
            mm_coll.create_index("has_info")
            mm_coll.create_index("filename") # Added index for the filename on slides
            # Text index for search
            mm_coll.create_index([("llamaparse_data.pages.text", "text")])
            
            logger.info("[MongoDB] Indexes created/verified successfully")
        except Exception as e:
            logger.warning(f"[MongoDB] Index creation warning: {e}")

    def insert_job_results(self, results: Dict) -> bool:
        """
        Insert job results into job_results and multimodal_data collections.
        """
        try:
            job_id = results.get("job_id")
            slides = results.get("slide_results", [])
            
            # New fields to extract from results
            filename = results.get("file_name")
            file_hash = results.get("file_hash")

            logger.info(f"[MongoDB] Inserting results for job: {job_id}")

            # 1. Upsert Job Metadata
            job_doc = {
                "job_id": job_id,
                "total_slides": results.get("total_slides"),
                "slides_with_info": results.get("slides_with_info"),
                "slides_without_info": results.get("slides_without_info"),
                "Slides_NO": results.get("Slides_NO", []),
                "status": results.get("status", "completed"),
                "embeddings_generated": results.get("embeddings_generated"),
                "filename": filename, 
                "file_hash": file_hash,
                "created_at": datetime.utcnow()
            }

            if "error" in results:
                job_doc["error"] = results["error"]

            job_collection = self.get_collection("job_results")
            job_collection.update_one(
                {"job_id": job_id},
                {"$set": job_doc},
                upsert=True
            )

            # 2. Bulk Upsert Slide Data
            if slides:
                logger.info(f"[MongoDB] Inserting {len(slides)} slides...")
                ops = [
                    UpdateOne(
                        {"job_id": job_id, "slide_number": slide.get("slide_number")},
                        {"$set": {
                            "job_id": job_id,
                            "filename": filename,  # <--- Added filename to slide data
                            "slide_number": slide.get("slide_number"),
                            "slide_path": slide.get("slide_path"),
                            "has_info": slide.get("has_info", False),
                            "detection_reasoning": slide.get("detection_reasoning", ""),
                            "content_types": slide.get("content_types", []),
                            "llamaparse_data": slide.get("llamaparse_data"),
                            "embedding": slide.get("embedding"),
                        }},
                        upsert=True
                    )
                    for slide in slides
                ]
                
                mm_collection = self.get_collection("multimodal_data")
                mm_collection.bulk_write(ops)

            return True

        except Exception as e:
            logger.error(f"[MongoDB] Insert failed: {e}")
            return False

    def get_job_results(self, job_id: str) -> Optional[Dict]:
        """Get job metadata from job_results collection."""
        try:
            return self.get_collection("job_results").find_one(
                {"job_id": job_id}, {"_id": 0}
            )
        except Exception as e:
            logger.error(f"[MongoDB] Get job failed: {e}")
            return None

    def get_job_slides(self, job_id: str) -> List[Dict]:
        """Get all slides for a job sorted by slide number."""
        try:
            cursor = self.get_collection("multimodal_data").find(
                {"job_id": job_id}, {"_id": 0}
            ).sort("slide_number", 1)
            return list(cursor)
        except Exception as e:
            logger.error(f"[MongoDB] Get slides failed: {e}")
            return []

    def get_slide_by_number(self, job_id: str, slide_number: int) -> Optional[Dict]:
        """Get a specific slide by number."""
        try:
            return self.get_collection("multimodal_data").find_one(
                {"job_id": job_id, "slide_number": slide_number}, {"_id": 0}
            )
        except Exception as e:
            logger.error(f"[MongoDB] Get slide failed: {e}")
            return None

    def search_slides_by_text(self, query: str, limit: int = 10) -> List[Dict]:
        """Full-text search across all slides."""
        try:
            cursor = self.get_collection("multimodal_data").find(
                {"$text": {"$search": query}},
                {"_id": 0, "score": {"$meta": "textScore"}}
            ).sort([("score", {"$meta": "textScore"})]).limit(limit)
            return list(cursor)
        except Exception as e:
            logger.error(f"[MongoDB] Search failed: {e}")
            return []

    def update_slide_embedding(self, job_id: str, slide_number: int, embedding: List[float]) -> bool:
        """Update embedding for a specific slide."""
        try:
            res = self.get_collection("multimodal_data").update_one(
                {"job_id": job_id, "slide_number": slide_number},
                {"$set": {"embedding": embedding, "updated_at": datetime.utcnow()}},
            )
            return res.modified_count > 0
        except Exception as e:
            logger.error(f"[MongoDB] Update embedding failed: {e}")
            return False

    def get_job_statistics(self) -> Dict:
        """Get overall statistics."""
        try:
            return {
                "total_jobs": self.get_collection("job_results").count_documents({}),
                "completed_jobs": self.get_collection("job_results").count_documents({"status": "completed"}),
                "total_slides": self.get_collection("multimodal_data").count_documents({}),
                "slides_with_content": self.get_collection("multimodal_data").count_documents({"has_info": True}),
            }
        except Exception as e:
            logger.error(f"[MongoDB] Get statistics failed: {e}")
            return {}

# Create the Singleton Instance
mongodb = MongoDB()