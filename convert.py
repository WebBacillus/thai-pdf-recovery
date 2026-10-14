"""Convert a text-layer PDF to Markdown with Thai repairs."""
import argparse
import os
from pathlib import Path

os.environ.setdefault("HF_HUB_OFFLINE", "1")

from docling.datamodel.accelerator_options import AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import DoclingDocument

import thai_cells
from thai_text import fix_thai


def convert_document(source: Path) -> DoclingDocument:
    thai_cells.install()
    opts = PdfPipelineOptions()
    opts.do_ocr = False
    opts.do_table_structure = True
    opts.table_structure_options.do_cell_matching = True
    opts.table_structure_options.mode = TableFormerMode.ACCURATE
    opts.accelerator_options = AcceleratorOptions(
        num_threads=max(1, (os.cpu_count() or 2) // 2), device="cpu"
    )
    converter = DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=opts)
    })
    doc = converter.convert(str(source), raises_on_error=True).document
    data = doc.export_to_dict()
    if not any((item.get("text") or "").strip() for item in data.get("texts", [])):
        raise ValueError("PDF has no extracted text; OCR is disabled")

    def repair(value):
        if isinstance(value, dict):
            for key, item in value.items():
                if key in {"text", "orig"} and isinstance(item, str):
                    value[key] = fix_thai(item)
                else:
                    repair(item)
        elif isinstance(value, list):
            for item in value:
                repair(item)

    repair(data)
    return DoclingDocument.model_validate(data)


def convert(source: Path) -> str:
    return convert_document(source).export_to_markdown()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Output already exists; choose a new Markdown path")
    markdown = convert(args.source)
    with args.output.open("x", encoding="utf-8") as stream:
        stream.write(markdown)
