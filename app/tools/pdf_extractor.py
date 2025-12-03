import logging
from pathlib import Path
import fitz  # PyMuPDF

logger = logging.getLogger(__name__)


class PDFProcessor:
    def __init__(self):
        pass

    def extract_pdf_as_images(self, pdf_path: str, output_dir: str) -> dict:
        """
        Convert PDF → PNG (one per page)
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        try:
            doc = fitz.open(pdf_path)
            image_paths = []

            for i, page in enumerate(doc, start=1):
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))  # HD render
                image_filename = f"page_{i:03d}.png"
                image_path = output_path / image_filename

                pix.save(str(image_path))
                image_paths.append(str(image_path))

                logger.info(f"✓ Rendered PDF page {i}/{len(doc)}")

            doc.close()
            logger.info("All PDF pages converted successfully.")

            return {
                "total_pages": len(image_paths),
                "image_paths": image_paths,
                "output_directory": str(output_path),
                "method": "PDF to PNG screenshot method"
            }

        except Exception as e:
            logger.error(f"PDF processing failed: {e}")
            raise
