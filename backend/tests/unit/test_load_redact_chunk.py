import pytest

from app.contracts import PipelineFailure
from app.ingestion.chunk import chunk_text
from app.ingestion.load import load_document, sanitize_filename
from app.ingestion.redact import luhn_valid, redact


def test_path_traversal_in_filename_keeps_only_the_safe_leaf():
    assert sanitize_filename("../../etc/notes.md") == "notes.md"
    assert sanitize_filename("C:\\docs\\plan.txt") == "plan.txt"


@pytest.mark.parametrize("name", ["script.exe", "noextension", "..md"])
def test_unsupported_or_empty_names_are_rejected(name):
    with pytest.raises(PipelineFailure) as raised:
        sanitize_filename(name)
    assert raised.value.code in {"UNSUPPORTED_FILE_TYPE", "FILENAME_INVALID"}


def test_size_limit_boundary_accepts_exact_limit_and_rejects_one_more():
    text = b"x" * 100
    assert load_document("a.md", text, 100).kind == "markdown"
    with pytest.raises(PipelineFailure) as raised:
        load_document("a.md", text + b"x", 100)
    assert raised.value.code == "DOCUMENT_TOO_LARGE"


def test_binary_invalid_utf8_and_empty_documents_fail_with_stable_codes():
    with pytest.raises(PipelineFailure) as binary:
        load_document("a.txt", b"abc\x00def", 1000)
    assert binary.value.code == "BINARY_CONTENT_REJECTED"
    with pytest.raises(PipelineFailure) as encoding:
        load_document("a.txt", b"\xff\xfe\xfa", 1000)
    assert encoding.value.code == "ENCODING_INVALID"
    with pytest.raises(PipelineFailure) as empty:
        load_document("a.txt", b"   \n  ", 1000)
    assert empty.value.code == "EMPTY_DOCUMENT"


def test_html_keeps_visible_text_and_drops_scripts_and_styles():
    html = (
        b"<html><style>p{}</style><body><h1>Title</h1><p>Northwind uses PostgreSQL.</p>"
        b"<script>alert('x')</script></body></html>"
    )
    loaded = load_document("page.html", html, 10_000)
    assert "Northwind uses PostgreSQL." in loaded.text
    assert "alert" not in loaded.text and "p{}" not in loaded.text


def test_redaction_removes_email_ssn_phone_and_luhn_valid_cards():
    result = redact("Mail ana@example.com, SSN 123-45-6789, call +1 415 555 0199, card 4111 1111 1111 1111.")
    assert "[EMAIL]" in result.text and "[SSN]" in result.text and "[PHONE]" in result.text
    assert "[CARD]" in result.text
    assert set(result.kinds) == {"EMAIL", "SSN", "PHONE", "CARD"}


def test_redaction_keeps_numbers_that_fail_the_luhn_check():
    result = redact("Order 4111 1111 1111 1112 shipped.")
    assert "4111" in result.text and "CARD" not in result.kinds
    assert luhn_valid("4111111111111111") and not luhn_valid("4111111111111112")


def test_chunks_cover_the_text_without_overlap_and_offsets_reproduce_chunks():
    text = "\n\n".join(f"Paragraph {i} says something about vendor {i}." for i in range(30))
    chunks = chunk_text(text, max_chars=200)
    assert len(chunks) > 1
    for chunk in chunks:
        assert text[chunk.start : chunk.end] == chunk.text
        assert len(chunk.text) <= 200
    for previous, current in zip(chunks, chunks[1:], strict=False):
        assert previous.end <= current.start


def test_short_document_is_one_chunk_and_last_paragraph_is_never_dropped():
    text = "First paragraph.\n\nSecond paragraph.\n"
    chunks = chunk_text(text, max_chars=800)
    assert len(chunks) == 1 and "Second paragraph." in chunks[0].text


def test_long_paragraph_is_split_and_minimum_chunk_size_is_enforced():
    long = "word " * 300
    chunks = chunk_text(long, max_chars=120)
    assert all(len(chunk.text) <= 120 for chunk in chunks) and len(chunks) >= 10
    with pytest.raises(ValueError):
        chunk_text("abc", max_chars=40)
