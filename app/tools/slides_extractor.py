import logging
import subprocess
from pathlib import Path
import shutil
from pptx import Presentation
import fitz  # PyMuPDF

logger = logging.getLogger(__name__)

class PPTProcessor:
    def __init__(self):
        pass

    def extract_slides_as_images(self, ppt_path: str, output_dir: str) -> dict:
        """
        Convert PPTX → PDF (via LibreOffice) → PNG screenshots (one per slide, via PyMuPDF)
        Compatible with Linux/Docker via LibreOffice headless execution.
        """
        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        # The target path for the temporary PDF file
        pdf_path = output_path / "temp_slides.pdf"
        slide_paths = []

        try:
            # 1. Convert PPTX to PDF using LibreOffice
            self._convert_ppt_to_pdf(ppt_path, pdf_path)
            logger.info("PPT converted to PDF successfully via LibreOffice.")

            # 2. Read PDF and render each page as an image (PyMuPDF)
            doc = fitz.open(pdf_path)
            total_pages = len(doc)
            for i, page in enumerate(doc, start=1):
                # Matrix(2, 2) = 2x zoom for higher resolution output (approx 192 DPI)
                pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))
                
                slide_filename = f"slide_{i:03d}.png"
                slide_path = output_path / slide_filename
                
                # Save the image
                pix.save(slide_path)
                slide_paths.append(str(slide_path))
                logger.info(f"✓ Rendered slide {i}/{total_pages}")

            doc.close()
            logger.info("All slides converted successfully.")
            
            return {
                "total_slides": len(slide_paths),
                "slide_paths": slide_paths,
                "output_directory": str(output_path),
                "method": "LibreOffice -> PDF -> PNG"
            }

        except Exception as e:
            logger.error(f"Failed to process slides: {e}")
            raise

        finally:
            # 3. Cleanup: Optionally remove temp PDF
            if pdf_path.exists():
                pdf_path.unlink()

    def _convert_ppt_to_pdf(self, ppt_path: str, target_pdf_path: Path):
        """
        Converts PPTX to PDF using LibreOffice (headless).
        
        This method executes the 'libreoffice' binary and handles the resulting file renaming.
        """
        ppt_file = Path(ppt_path).resolve()
        output_dir = target_pdf_path.parent.resolve()
        
        # 1. Prepare and run the LibreOffice Headless Command
        cmd = [
            "libreoffice",
            "--headless",
            "--convert-to",
            "pdf",
            "--outdir",
            str(output_dir),
            str(ppt_file)
        ]

        try:
            # Execute the command with error checking and a timeout
            subprocess.run(
                cmd, 
                stdout=subprocess.PIPE, 
                stderr=subprocess.PIPE,
                check=True,  # Raise error on non-zero exit code
                timeout=520  # Max 2 minutes for conversion
            )
        except subprocess.CalledProcessError as e:
            logger.error(f"LibreOffice stderr: {e.stderr.decode()}")
            logger.error(f"LibreOffice stdout: {e.stdout.decode()}")
            raise RuntimeError("LibreOffice conversion failed. Check installation and path.") from e
        except FileNotFoundError:
            raise RuntimeError(
                "LibreOffice not found. Ensure it is installed and in your system PATH."
            )

        # 2. Identify the file LibreOffice created and rename it
        
        # LibreOffice outputs a file named after the input (e.g., input.pdf)
        generated_filename = ppt_file.with_suffix(".pdf").name
        generated_file = output_dir / generated_filename

        if generated_file.exists():
            # If the specific target filename already exists, remove it before rename
            if target_pdf_path.exists():
                target_pdf_path.unlink()
            
            # Atomically move/rename the generated PDF to the specific target path
            shutil.move(generated_file, target_pdf_path)
            
        else:
            raise FileNotFoundError(f"LibreOffice failed to create expected PDF output at: {generated_file}")


    @staticmethod
    def get_slide_count(ppt_path: str) -> int:
        """
        Gets the slide count using the dedicated python-pptx library.
        """
        try:
            prs = Presentation(ppt_path)
            return len(prs.slides)
        except Exception as e:
            logger.error(f"Failed to load presentation for slide count: {e}")
            # Re-raise or return 0 based on desired error handling
            raise

# import logging

# import time

# from pathlib import Path

# from pptx import Presentation

# from PIL import Image

# import fitz  # PyMuPDF



# logger = logging.getLogger(__name__)





# class PPTProcessor:

#     def __init__(self):

#         pass



#     def extract_slides_as_images(self, ppt_path: str, output_dir: str) -> dict:

#         """

#         Convert PPTX → PDF → PNG screenshots (one per slide)

#         """

#         output_path = Path(output_dir)

#         output_path.mkdir(parents=True, exist_ok=True)



#         pdf_path = output_path / "temp_slides.pdf"

#         slide_paths = []



#         try:

#             # Try converting PPT → PDF via COM (Windows)

#             try:

#                 self._convert_ppt_to_pdf(ppt_path, pdf_path)

#                 logger.info("PPT converted to PDF successfully via PowerPoint.")

#             except Exception as e:

#                 logger.warning(f"PowerPoint COM PDF export failed: {e}")

#                 raise



#             # Now read PDF and render each page as an image

#             doc = fitz.open(pdf_path)

#             for i, page in enumerate(doc, start=1):

#                 pix = page.get_pixmap(matrix=fitz.Matrix(2, 2))  # 2x for better quality

#                 slide_filename = f"slide_{i:03d}.png"

#                 slide_path = output_path / slide_filename

#                 pix.save(slide_path)

#                 slide_paths.append(str(slide_path))

#                 logger.info(f"✓ Rendered slide {i}/{len(doc)}")



#             doc.close()

#             logger.info("All slides converted successfully.")

#             return {

#                 "total_slides": len(slide_paths),

#                 "slide_paths": slide_paths,

#                 "output_directory": str(output_path),

#                 "method": "PDF screenshot method"

#             }



#         except Exception as e:

#             logger.error(f"Failed to process slides: {e}")

#             raise



#         finally:

#             # Optionally remove temp PDF

#             if pdf_path.exists():

#                 pdf_path.unlink()



#     def _convert_ppt_to_pdf(self, ppt_path: str, pdf_path: Path):



#         try:

#             import win32com.client

#             import pythoncom

#         except ImportError:

#             raise Exception("pywin32 not installed. Run: pip install pywin32")



#         pythoncom.CoInitialize()

#         powerpoint = None



#         try:

#             powerpoint = win32com.client.Dispatch("PowerPoint.Application")

#             powerpoint.Visible = 1



#             abs_in = str(Path(ppt_path).absolute())

#             abs_out = str(pdf_path.absolute())

#             deck = powerpoint.Presentations.Open(abs_in, ReadOnly=True)

#             deck.ExportAsFixedFormat(abs_out, 2, PrintRange=None)  # 2 = PDF

#             deck.Close()



#         except Exception as e:

#             raise Exception(f"PowerPoint PDF export failed: {e}")



#         finally:

#             if powerpoint:

#                 powerpoint.Quit()

#             pythoncom.CoUninitialize()



#     @staticmethod

#     def get_slide_count(ppt_path: str) -> int:

#         prs = Presentation(ppt_path)

#         return len(prs.slides)

