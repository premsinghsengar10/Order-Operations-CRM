import pytest

from app.api.order_routes import MAX_BILL_PDF_BYTES, validate_bill_pdf


def test_accepts_pdf_and_strips_path_components():
    assert validate_bill_pdf("folder\\invoice.PDF", b"%PDF-1.7\nexample\n%%EOF") == "invoice.PDF"


@pytest.mark.parametrize("filename,content,message", [
    pytest.param("invoice.png", b"%PDF-1.7\n%%EOF", "PDF file", id="wrong-extension"),
    pytest.param("invoice.pdf", b"not a pdf", "valid PDF", id="invalid-signature"),
    pytest.param("invoice.pdf", b"%PDF-" + b"x" * (MAX_BILL_PDF_BYTES - 6) + b"%%EOF",
                 "10 MB", id="oversized-file"),
])
def test_rejects_invalid_bill_files(filename, content, message):
    with pytest.raises(ValueError, match=message):
        validate_bill_pdf(filename, content)
