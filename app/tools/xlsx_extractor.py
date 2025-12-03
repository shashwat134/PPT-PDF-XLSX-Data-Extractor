import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class XLSXProcessor:
    def __init__(self):
        pass

    def extract_xlsx_as_images(self, xlsx_path: str, output_dir: str) -> dict:
        """
        Convert XLSX sheets into table PNG images
        """
        from openpyxl import load_workbook
        import matplotlib.pyplot as plt

        output_path = Path(output_dir)
        output_path.mkdir(parents=True, exist_ok=True)

        try:
            wb = load_workbook(xlsx_path, data_only=True)
            image_paths = []

            for idx, sheet_name in enumerate(wb.sheetnames, start=1):
                sheet = wb[sheet_name]

                # Extract sheet rows
                data = []
                max_cols = 0
                for row in sheet.iter_rows(values_only=True):
                    row_vals = [str(v) if v is not None else "" for v in row]
                    data.append(row_vals)
                    max_cols = max(max_cols, len(row_vals))

                # Normalize rows
                data = [row + [""] * (max_cols - len(row)) for row in data]

                if not data:
                    logger.warning(f"Sheet '{sheet_name}' empty - skipped")
                    continue

                # Render table using matplotlib
                fig, ax = plt.subplots(figsize=(max_cols * 1.5, len(data) * 0.5))
                ax.axis("off")

                table = ax.table(
                    cellText=data,
                    loc="center",
                    cellLoc="left",
                    bbox=[0, 0, 1, 1]
                )

                table.auto_set_font_size(False)
                table.set_fontsize(9)
                table.scale(1, 1.4)

                # Header formatting
                for col in range(max_cols):
                    cell = table[(0, col)]
                    cell.set_facecolor("#4472C4")
                    cell.set_text_props(weight="bold", color="white")

                plt.title(f"Sheet: {sheet_name}", fontsize=14, pad=20)

                image_path = output_path / f"sheet_{idx:03d}_{sheet_name}.png"
                plt.savefig(str(image_path), dpi=150, bbox_inches="tight")
                plt.close()

                image_paths.append(str(image_path))
                logger.info(f"✓ Extracted XLSX sheet {sheet_name}")

            wb.close()

            return {
                "total_sheets": len(image_paths),
                "image_paths": image_paths,
                "output_directory": str(output_path),
                "method": "XLSX sheet rendering method"
            }

        except Exception as e:
            logger.error(f"XLSX processing failed: {e}")
            raise
