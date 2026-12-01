"""Reads a PDF from stdin and prints its text (used by the payslip PDF checks)."""
import io
import sys

from pypdf import PdfReader

reader = PdfReader(io.BytesIO(sys.stdin.buffer.read()))
print("\n".join(page.extract_text() or "" for page in reader.pages))
