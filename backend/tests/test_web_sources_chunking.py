import pytest

from app.web_sources.chunking import (
    WebChunkingConfig,
    WebChunkingError,
    chunk_page,
)
from app.web_sources.extraction import ExtractedPage, ExtractedSection


_CONTENT_HASH = "a" * 64


def _page(
    text,
    *,
    title=None,
    sections=(),
):
    return ExtractedPage(
        canonical_url="https://iit.tn/programs",
        title=title,
        text=text,
        headings=tuple(section.heading for section in sections if section.heading),
        internal_links=(),
        pdf_links=(),
        sections=tuple(sections),
    )


def _e5_like_count(text):
    return len(("passage: " + text).split()) + 2


def test_empty_page_returns_no_chunks():
    assert chunk_page(
        _page(""),
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
    ) == []


def test_one_section_fits_and_preserves_title_heading_and_text():
    page = _page(
        "Baccalauréat nécessaire.",
        title="Admissions",
        sections=(ExtractedSection("Requirements", "Baccalauréat nécessaire."),),
    )

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
    )

    assert len(chunks) == 1
    assert chunks[0].content == (
        "Title: Admissions\nSection: Requirements\n\nBaccalauréat nécessaire."
    )
    assert chunks[0].section_title == "Requirements"
    assert chunks[0].metadata["canonical_url"] == page.canonical_url
    assert _e5_like_count(chunks[0].content) <= 512


def test_populated_sections_are_chunked_in_order_without_repeating_the_page_title():
    page = _page(
        "Page flat text",
        title="Overview",
        sections=(
            ExtractedSection("Overview", "First section body."),
            ExtractedSection("Details", "Second section body."),
        ),
    )

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
    )

    assert len(chunks) == 2
    assert [chunk.section_title for chunk in chunks] == ["Overview", "Details"]
    assert chunks[0].content.count("Overview") == 1
    assert chunks[0].content.index("Overview") < chunks[0].content.index(
        "First section body."
    )
    assert chunks[1].content.index("Details") < chunks[1].content.index(
        "Second section body."
    )


def test_populated_and_heading_only_sections_keep_source_order_without_duplicates():
    page = _page(
        "Overview\nIntro text\nDeadlines\nRequirements\nRequired documents",
        title="Study",
        sections=(
            ExtractedSection("Overview", "Intro text"),
            ExtractedSection("Deadlines", ""),
            ExtractedSection("Requirements", ""),
            ExtractedSection("Required documents", "Submit a transcript."),
        ),
    )

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
    )

    assert [chunk.section_title for chunk in chunks] == [
        "Overview",
        "Deadlines",
        "Requirements",
        "Required documents",
    ]
    assert all(
        chunk.content.count(f"Section: {section}") == 1
        for chunk, section in zip(
            chunks,
            ("Overview", "Deadlines", "Requirements", "Required documents"),
        )
    )
    assert chunks[1].content.count("Deadlines") == 1
    assert chunks[2].content.count("Requirements") == 1
    assert "Submit a transcript." in chunks[3].content


def test_consecutive_heading_only_sections_produce_only_meaningful_heading_chunks():
    page = _page(
        "Admissions Eligibility Documents",
        sections=(
            ExtractedSection("Admissions", ""),
            ExtractedSection("Eligibility", ""),
            ExtractedSection("Documents", ""),
        ),
    )

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
    )

    assert [chunk.content for chunk in chunks] == [
        "Section: Admissions\n\n",
        "Section: Eligibility\n\n",
        "Section: Documents\n\n",
    ]
    assert all(chunk.content.strip() for chunk in chunks)


def test_pages_without_structured_sections_keep_the_flat_text_fallback():
    page = _page(
        "Admissions\nRequirements and application details.",
    )

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
    )

    assert len(chunks) == 1
    assert chunks[0].section_title is None
    assert chunks[0].content == "Admissions\nRequirements and application details."


def test_multilingual_content_is_chunked_deterministically_under_the_full_budget():
    page = _page(
        "Admission requirements شروط القبول Conditions d'admission "
        "documents nécessaires وثائق مطلوبة study programme البرنامج الدراسي",
        title="Guide",
    )
    config = WebChunkingConfig(max_tokens=10, overlap_tokens=3)

    first = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
        config=config,
    )
    second = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
        config=config,
    )

    assert len(first) > 1
    assert [(chunk.chunk_id, chunk.content) for chunk in first] == [
        (chunk.chunk_id, chunk.content) for chunk in second
    ]
    assert all(_e5_like_count(chunk.content) <= config.max_tokens for chunk in first)
    combined_words = " ".join(
        chunk.content.split("\n\n", 1)[-1] for chunk in first
    ).split()
    assert {"Admission", "شروط", "القبول", "Conditions", "وثائق"} <= set(combined_words)


def test_chunk_overlap_is_retained_and_included_in_the_token_budget():
    page = _page("one two three four five six seven eight nine ten eleven twelve")
    config = WebChunkingConfig(max_tokens=8, overlap_tokens=5)

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
        config=config,
    )

    assert len(chunks) > 1
    first_words = chunks[0].content.split()
    second_words = chunks[1].content.split()
    assert second_words[:2] == first_words[-2:]
    assert all(_e5_like_count(chunk.content) <= config.max_tokens for chunk in chunks)


def test_full_512_token_input_fits_and_the_next_token_moves_to_another_chunk():
    exact_limit_page = _page(" ".join(["word"] * 509))
    over_limit_page = _page(" ".join(["word"] * 510))
    config = WebChunkingConfig(max_tokens=512, overlap_tokens=0)

    exact_chunks = chunk_page(
        exact_limit_page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
        config=config,
    )
    over_limit_chunks = chunk_page(
        over_limit_page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
        config=config,
    )

    assert len(exact_chunks) == 1
    assert _e5_like_count(exact_chunks[0].content) == 512
    assert len(over_limit_chunks) == 2
    assert all(_e5_like_count(chunk.content) <= 512 for chunk in over_limit_chunks)


def test_heading_only_chunks_are_also_checked_against_the_complete_token_budget():
    page = _page(
        "Overview Intro Deadlines Requirements",
        title="Study",
        sections=(
            ExtractedSection("Overview", "Introduction text."),
            ExtractedSection("Deadlines and important application dates", ""),
            ExtractedSection("Requirements", "Required documents."),
        ),
    )
    config = WebChunkingConfig(max_tokens=12, overlap_tokens=2)

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=_e5_like_count,
        config=config,
    )

    assert len(chunks) >= 3
    assert all(_e5_like_count(chunk.content) <= config.max_tokens for chunk in chunks)


def test_long_unbroken_text_is_split_without_truncation():
    original = "م" * 90
    page = _page(original)

    chunks = chunk_page(
        page,
        content_sha256=_CONTENT_HASH,
        token_counter=lambda text: len(text) + 10,
        config=WebChunkingConfig(max_tokens=28, overlap_tokens=0),
    )

    assert len(chunks) > 1
    assert "".join(chunk.content for chunk in chunks) == original
    assert all(len(chunk.content) + 10 <= 28 for chunk in chunks)


def test_title_and_section_context_are_counted_and_too_large_context_fails_explicitly():
    page = _page(
        "text",
        title="very long title",
        sections=(ExtractedSection("long heading", "text"),),
    )

    with pytest.raises(WebChunkingError, match="no room for content"):
        chunk_page(
            page,
            content_sha256=_CONTENT_HASH,
            token_counter=lambda text: len(text),
            config=WebChunkingConfig(max_tokens=12, overlap_tokens=0),
        )


@pytest.mark.parametrize(
    "config",
    [
        {"max_tokens": 0},
        {"max_tokens": 513},
        {"max_tokens": 10, "overlap_tokens": 10},
        {"max_tokens": 10, "overlap_tokens": -1},
    ],
)
def test_invalid_chunking_budgets_are_rejected(config):
    with pytest.raises(ValueError):
        WebChunkingConfig(**config)


def test_invalid_token_counter_result_is_rejected():
    with pytest.raises(WebChunkingError, match="invalid token count"):
        chunk_page(
            _page("content"),
            content_sha256=_CONTENT_HASH,
            token_counter=lambda _text: True,
        )
