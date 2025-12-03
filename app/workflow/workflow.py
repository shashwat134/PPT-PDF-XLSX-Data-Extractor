import os
import json
import base64
import asyncio
import logging
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any

from openai import OpenAI as OpenAIClient
from llama_parse import LlamaParse
from llama_index.core.workflow import Workflow, StartEvent, StopEvent, step, Event, Context

# Internal imports
from app.tools.slides_extractor import PPTProcessor
from app.tools.embedding import EmbeddingGenerator
from app.database.mongo import mongodb
from app.schemas.events import (
    ResultsAggregatedEvent, 
    SlideAnalysisEvent, 
    SlideParsedEvent, 
    SlideDetectionEvent,
    ParseRequestEvent
)

logger = logging.getLogger(__name__)


class PPTWorkflow(Workflow):

    def __init__(self, max_workers: int = 10, timeout: int = 600):
        super().__init__(timeout=timeout)

        self.max_workers = max_workers
        self.openai_client = OpenAIClient(api_key=os.getenv("OPENAI_API_KEY", ""))
        self.storage_base = Path(os.getenv("STORAGE_BASE_PATH", "../storage"))

        logger.info(f"PPTWorkflow initialized with max_workers={max_workers}, timeout={timeout}s")

    # ---- Step 1: Extract slides/pages ----
    @step
    async def extract_slides(self, ctx: Context, ev: StartEvent) -> SlideAnalysisEvent:
        """Extract slides/pages as images from PPT, PDF, or XLSX."""
        job_id, file_path = ev.job_id, ev.get("ppt_path") or ev.get("file_path")
        
        # --- FIX: Added fallback logic for missing filename ---
        file_name = ev.get("filename")
        if file_name is None and file_path:
            # Fallback: if filename is None but file_path exists, use the file name from the path
            file_name = Path(file_path).name
            logger.warning(f"[{job_id}] Filename missing in StartEvent, defaulting to '{file_name}' from path.")

        file_hash = ev.get("file_hash")
        # -----------------------------------------------------
        
        logger.info(f"[{job_id}] Step 1: Extracting from {file_path}")

        # Determine file type
        file_ext = Path(file_path).suffix.lower()
        
        images_dir = self.storage_base / job_id / "images"
        images_dir.mkdir(parents=True, exist_ok=True)

        # Extract based on file type
        if file_ext in ['.ppt', '.pptx']:
            slide_paths = await self._extract_ppt(file_path, images_dir)
        elif file_ext == '.pdf':
            slide_paths = await self._extract_pdf(file_path, images_dir)
        elif file_ext in ['.xlsx', '.xls']:
            slide_paths = await self._extract_xlsx(file_path, images_dir)
        else:
            raise ValueError(f"Unsupported file type: {file_ext}")

        await ctx.set("job_id", job_id)
        await ctx.set("file_type", file_ext)
        await ctx.set("start_time", datetime.now())
        await ctx.set("slide_paths", slide_paths)
        await ctx.set("total_slides", len(slide_paths))
        await ctx.set("file_name", file_name)
        await ctx.set("file_hash", file_hash)

        logger.info(f"[{job_id}] ✓ Extracted {len(slide_paths)} pages/slides")

        # Emit one event per slide for concurrent detection
        for i, slide_path in enumerate(slide_paths, start=1):
            ctx.send_event(SlideAnalysisEvent(job_id=job_id, slide_number=i, slide_path=slide_path))

    @step(num_workers=10)
    async def detect_slide(self, ctx: Context, ev: SlideAnalysisEvent) -> SlideDetectionEvent:
        """Detect content on a single slide using GPT-4 Vision (runs concurrently)."""
        job_id, slide_number, slide_path = ev.job_id, ev.slide_number, ev.slide_path
        logger.info(f"[{job_id}] Detecting content of slide {slide_number}")

        detection = await self._detect_slide_content(slide_path)

        logger.info(
            f"[{job_id}] Slide {slide_number}: has_info={detection.get('has_info', True)}"
        )

        return SlideDetectionEvent(
            job_id=job_id,
            slide_number=slide_number,
            slide_path=slide_path,
            has_info=detection.get("has_info", True),
            reasoning=detection.get("reasoning", ""),
            content_types=detection.get("content_types", []),
        )
    
    @step
    async def collect_detections_and_request_parsing(self, ctx: Context, ev: SlideDetectionEvent) -> ParseRequestEvent | ResultsAggregatedEvent:

        job_id = await ctx.get("job_id")
        total_slides = await ctx.get("total_slides")
        
        detections = ctx.collect_events(ev, [SlideDetectionEvent] * total_slides)
        
        if detections is None:
            return None 
        
        logger.info(f"[{job_id}] ✓ All {total_slides} slides detected")
        
        slides_with_content = [d for d in detections if d.has_info]
        
        logger.info(
            f"[{job_id}] {len(slides_with_content)}/{total_slides} slides have content"
        )
        
        await ctx.set("all_detections", detections)
        await ctx.set("slides_to_parse", len(slides_with_content))
        await ctx.set("parsed_count", 0)
        
        if not slides_with_content:

            # Get file metadata from context to pass to aggregation
            file_name = await ctx.get("file_name")
            file_hash = await ctx.get("file_hash")

            slide_results = [
                {
                    "slide_number": d.slide_number,
                    "slide_path": d.slide_path,
                    "has_info": False,
                    "detection_reasoning": d.reasoning,
                    "content_types": d.content_types,
                    "llamaparse_data": {}
                }
                for d in sorted(detections, key=lambda x: x.slide_number)
            ]
            
            aggregated = self._build_aggregated_results(job_id, slide_results, file_name, file_hash)
            
            return ResultsAggregatedEvent(
                job_id=job_id,
                aggregated_results=aggregated
            )
        
        logger.info(
            f"[{job_id}] Step 3: Requesting sequential parsing for {len(slides_with_content)} slides"
        )
        
        for detection in slides_with_content[1:]:
            ctx.send_event(
                ParseRequestEvent(
                    job_id=job_id,
                    slide_number=detection.slide_number,
                    slide_path=detection.slide_path,
                    detection=detection
                )
            )
        
        first = slides_with_content[0]
        return ParseRequestEvent(
            job_id=job_id,
            slide_number=first.slide_number,
            slide_path=first.slide_path,
            detection=first
        )
    
    @step(num_workers=1) 
    async def parse_slide(self, ctx: Context, ev: ParseRequestEvent) -> SlideParsedEvent:
        """Parse a single slide with LlamaParse (runs sequentially)."""
        job_id = ev.job_id
        slide_number = ev.slide_number
        slide_path = ev.slide_path
        detection = ev.detection
        
        parsed_count = await ctx.get("parsed_count", default=0)
        slides_to_parse = await ctx.get("slides_to_parse")
        
        logger.info(
            f"[{job_id}] Parsing slide {slide_number} ({parsed_count + 1}/{slides_to_parse})"
        )

        try:
            parsed_data = await self._parse_slide_content(slide_path)
            
            pages_count = len(parsed_data.get("pages", []))
            logger.info(
                f"[{job_id}] ✓ Slide {slide_number} parsed → {pages_count} pages"
            )
        except Exception as e:
            logger.error(f"[{job_id}] ✗ Slide {slide_number} parsing failed: {e}")
            parsed_data = {"error": str(e), "pages": []}
        
        await ctx.set("parsed_count", parsed_count + 1)
        await asyncio.sleep(1.0)

        return SlideParsedEvent(
            job_id=job_id,
            slide_number=slide_number,
            slide_path=slide_path,
            has_info=True,
            detection_reasoning=detection.reasoning,
            content_types=detection.content_types,
            llamaparse_data=parsed_data
        )

    @step
    async def collect_parse_results_and_aggregate(self, ctx: Context, ev: SlideParsedEvent) -> ResultsAggregatedEvent:
        """Collect all parse results and combine with detection results."""
        job_id = await ctx.get("job_id")
        slides_to_parse = await ctx.get("slides_to_parse")
        
        parse_results = ctx.collect_events(ev, [SlideParsedEvent] * slides_to_parse)
        
        if parse_results is None:
            return None 
        
        logger.info(f"[{job_id}] ✓ All {slides_to_parse} slides parsed")
        
        all_detections = await ctx.get("all_detections")
        
        parse_map = {p.slide_number: p for p in parse_results}
        
        slide_results = []
        for detection in sorted(all_detections, key=lambda x: x.slide_number):
            if detection.has_info and detection.slide_number in parse_map:
                # Has content and was parsed
                parsed = parse_map[detection.slide_number]
                slide_results.append({
                    "slide_number": detection.slide_number,
                    "slide_path": detection.slide_path,
                    "has_info": True,
                    "detection_reasoning": detection.reasoning,
                    "content_types": detection.content_types,
                    "llamaparse_data": parsed.llamaparse_data
                })
            else:
                # No content
                slide_results.append({
                    "slide_number": detection.slide_number,
                    "slide_path": detection.slide_path,
                    "has_info": False,
                    "detection_reasoning": detection.reasoning,
                    "content_types": detection.content_types,
                    "llamaparse_data": {}
                })
        
        # Get file metadata from context to pass to aggregation
        file_name = await ctx.get("file_name")
        file_hash = await ctx.get("file_hash")

        aggregated = self._build_aggregated_results(job_id, slide_results, file_name, file_hash)
        
        logger.info(f"[{job_id}] Step 5: Aggregation complete")
        
        return ResultsAggregatedEvent(
            job_id=job_id,
            aggregated_results=aggregated
        )

    @step
    async def store_in_database(self, ctx: Context, ev: ResultsAggregatedEvent) -> StopEvent:
        """Generate embeddings and persist results to MongoDB."""
        job_id = ev.job_id
        aggregated = ev.aggregated_results
        # File name and hash are now included in aggregated results from the previous step.

        logger.info(f"[{job_id}] Step 6: Generating embeddings and storing in MongoDB")

        try:
            embedding_gen = EmbeddingGenerator()
            embeddings_generated = 0

            for slide in aggregated.get("slide_results", []):
                if slide.get("has_info") and slide.get("llamaparse_data"):
                    await embedding_gen.generate_slide_embeddings(slide)
                    embeddings_generated += 1

            logger.info(f"[{job_id}] ✓ Generated {embeddings_generated} embeddings")

            aggregated.update({
                "embeddings_generated": embeddings_generated,
                "status": "completed",
            })

            logger.info(f"[{job_id}] Storing results in MongoDB...")
            
            try:
                success = mongodb.insert_job_results(aggregated)
                
                if success:
                    logger.info(f"[{job_id}] Results stored in MongoDB")
                else:
                    logger.error(f"[{job_id}] Failed to store in MongoDB")
                    aggregated["status"] = "failed"
                    
            except Exception as e:
                logger.error(f"[{job_id}] MongoDB operation failed: {e}")
                aggregated["status"] = "failed"
                aggregated["error"] = str(e)

            return StopEvent(result=aggregated)

        except Exception as e:
            logger.exception(f"[{job_id}] Database storage error: {e}")
            aggregated.update({
                "status": "failed",
                "error": str(e),
            })
            return StopEvent(result=aggregated)


    def _build_aggregated_results(self, job_id: str, slide_results: List[Dict], file_name: str, file_hash: str) -> Dict[str, Any]:
        """Build aggregated results structure."""
        slides_with_info = [r for r in slide_results if r.get("has_info")]
        
        aggregated = {
            "job_id": job_id,
            "file_name": file_name, # ADDED: File name from context
            "file_hash": file_hash, # ADDED: File hash from context
            "total_slides": len(slide_results),
            "slides_with_info": len(slides_with_info),
            "slides_without_info": len(slide_results) - len(slides_with_info),
            "Slides_NO": [r["slide_number"] for r in slides_with_info],
            "slide_results": slide_results
        }

        # Save to JSON file
        results_path = self.storage_base / job_id / "results.json"
        results_path.parent.mkdir(parents=True, exist_ok=True)
        results_path.write_text(json.dumps(aggregated, indent=2), encoding="utf-8")
        
        logger.info(
            f"[{job_id}] ✓ Results saved: {results_path} "
            f"({len(slides_with_info)}/{len(slide_results)} slides with info)"
        )
        
        return aggregated

    async def _detect_slide_content(self, slide_path: str) -> Dict[str, Any]:
        """Detect meaningful content using GPT-4o-mini Vision."""
        try:
            with open(slide_path, "rb") as f:
                base64_img = base64.b64encode(f.read()).decode("utf-8")

            response = self.openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": (
                            "Analyze this presentation slide and determine if it contains meaningful content.\n\n"
                            "Consider meaningful: text, bullet points, charts, tables, code, diagrams, equations, data.\n"
                            "Ignore: blank slides, decoration-only, or title-only.\n"
                            'Respond ONLY in JSON format: {"has_info": true/false, "reasoning": "...", "content_types": ["text", ...]}'
                        )},
                        {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{base64_img}"}}
                    ]
                }],
                max_tokens=300,
                temperature=0,
            )

            text = response.choices[0].message.content.strip()
            if text.startswith("```"):
                text = text.split("```", 2)[1].replace("json", "", 1).strip()
            return json.loads(text)

        except Exception as e:
            logger.error(f"Error detecting slide content: {e}")
            return {"has_info": True, "reasoning": f"Fallback due to error: {e}", "content_types": []}

    async def _parse_slide_content(self, slide_path: str) -> Dict[str, Any]:
        """Parse slide content with LlamaParse in a thread to avoid event loop conflicts."""
        
        def _parse_blocking():
            """Run LlamaParse in blocking mode with fresh instance."""
            try:
                llama_cloud_api_key = os.getenv("LLAMA_CLOUD_API_KEY", "")
                
                parser = LlamaParse(
                    api_key=llama_cloud_api_key,
                    result_type="markdown",
                    verbose=True,
                )
                
                documents = parser.load_data(slide_path)
                
                if not documents:
                    raise ValueError("No documents returned by LlamaParse")
                
                return documents
                
            except Exception as e:
                logger.error(f"LlamaParse blocking error: {e}")
                raise
        
        try:
            await asyncio.sleep(0.5)
            
            loop = asyncio.get_running_loop()
            documents = await loop.run_in_executor(None, _parse_blocking)
            await asyncio.sleep(0.1)
            return {
                "pages": [
                    {
                        "page": doc.metadata.get("page", 1),
                        "text": doc.text,
                        "md": doc.metadata.get("markdown", doc.text),
                        **(doc.extra_info or {}),
                    }
                    for doc in documents
                ]
            }

        except Exception as e:
            logger.error(f"LlamaParse error: {e}")
            return {"error": str(e), "pages": []}
    
    async def _extract_ppt(self, ppt_path: str, images_dir: Path) -> List[str]:
        """Extract slides from PPT/PPTX as images."""
        try:
            processor = PPTProcessor()
            result = processor.extract_slides_as_images(str(ppt_path), str(images_dir))
            return result.get("slide_paths", [])
        except Exception as e:
            logger.error(f"PPT extraction error: {e}")
            return []
    
    async def _extract_pdf(self, pdf_path: str, images_dir: Path) -> List[str]:
        try:
            processor = PDFProcessor()
            result = processor.extract_pdf_as_images(str(pdf_path), str(images_dir))
            return result.get("image_paths", [])
        except Exception as e:
            logger.error(f"PDF extraction error: {e}")
            return []


    async def _extract_xlsx(self, xlsx_path: str, images_dir: Path) -> List[str]:
        try:
            processor = XLSXProcessor()
            result = processor.extract_xlsx_as_images(str(xlsx_path), str(images_dir))
            return result.get("image_paths", [])
        except Exception as e:
            logger.error(f"XLSX extraction error: {e}")
            return []