import pytest

from app.web_sources.extraction import (
    ExtractedPage,
    ExtractedSection,
    canonical_page_url,
    extract_html_page,
    normalize_url,
)


def test_extracts_public_page_content_and_discovers_internal_and_pdf_links():
    html = """
    <html>
      <head><title>Admissions | IIT</title></head>
      <body>
        <nav><a href="/menu">Menu item</a></nav>
        <main>
          <h1>Admissions</h1>
          <p>Public information about admissions.</p>
          <a href="/programs/">Programs</a>
          <a href="/files/guide.PDF">Guide</a>
          <a href="https://outside.example/private">External</a>
          <a href="https://isb.tn/">ISB</a>
          <script>document.write("not page text")</script>
          <style>.hidden { display: none; }</style>
        </main>
        <footer><a href="/contact-address">Contact address</a></footer>
      </body>
    </html>
    """

    page = extract_html_page(html, "https://www.iit.tn/admissions/")

    assert page.canonical_url == "https://iit.tn/admissions"
    assert page.title == "Admissions | IIT"
    assert page.headings == ("Admissions",)
    assert "Public information about admissions." in page.text
    assert "Menu item" not in page.text
    assert "not page text" not in page.text
    assert "display: none" not in page.text
    assert page.internal_links == (
        "https://iit.tn/programs",
        "https://isb.tn/",
    )
    assert page.pdf_links == ("https://iit.tn/files/guide.PDF",)
    assert page.sections[0].heading == "Admissions"
    assert "Public information about admissions." in page.sections[0].text


def test_malformed_html_is_parsed_without_losing_available_text():
    page = extract_html_page(
        "<html><title>ISB<title><main><h2>Programs<p>Available",
        "https://isb.tn/programs",
    )

    assert page.title == "ISB"
    assert page.headings == ("Programs",)
    assert "Available" in page.text
    assert page.sections[0].heading == "Programs"
    assert "Available" in page.sections[0].text


def test_extracted_sections_associate_each_heading_with_its_body_without_changing_flat_fields():
    page = extract_html_page(
        "<title>Study</title><main><h1>Admissions</h1><p>First paragraph.</p>"
        "<h2>Requirements</h2><p>Second paragraph.</p></main>",
        "https://iit.tn/admissions",
    )

    assert page.text == (
        "Study\nAdmissions\nFirst paragraph.\nRequirements\nSecond paragraph."
    )
    assert page.headings == ("Admissions", "Requirements")
    assert page.sections == (
        ExtractedSection(heading="Admissions", text="First paragraph."),
        ExtractedSection(heading="Requirements", text="Second paragraph."),
    )


def test_extraction_preserves_consecutive_heading_only_sections_in_order():
    page = extract_html_page(
        "<main><h1>Admissions</h1><p>Intro text.</p><h2>Deadlines</h2>"
        "<h3>Requirements</h3><p>Required documents.</p></main>",
        "https://iit.tn/admissions",
    )

    assert page.text == (
        "Admissions\nIntro text.\nDeadlines\nRequirements\nRequired documents."
    )
    assert page.headings == ("Admissions", "Deadlines", "Requirements")
    assert page.sections == (
        ExtractedSection(heading="Admissions", text="Intro text."),
        ExtractedSection(heading="Deadlines", text=""),
        ExtractedSection(heading="Requirements", text="Required documents."),
    )


def test_legacy_extracted_page_construction_keeps_sections_optional():
    page = ExtractedPage(
        "https://iit.tn/",
        "IIT",
        "Public content",
        ("Home",),
        (),
        (),
    )

    assert page.text == "Public content"
    assert page.headings == ("Home",)
    assert page.sections == ()


def test_uses_only_an_allowed_same_site_canonical_link():
    page = extract_html_page(
        '<link rel="canonical" href="/official/">'
        '<title>Official</title>',
        "https://www.isb.tn/duplicate",
    )
    external_canonical = extract_html_page(
        '<link rel="canonical" href="https://outside.example/page">'
        '<title>Public</title>',
        "https://isb.tn/page",
    )

    assert page.canonical_url == "https://isb.tn/official"
    assert external_canonical.canonical_url == "https://isb.tn/page"


def test_url_normalization_deduplicates_tracking_and_rejects_unsafe_urls():
    first = normalize_url("https://www.iit.tn/programs/?utm_source=menu#top")
    second = normalize_url("https://iit.tn/programs")

    assert first == "https://www.iit.tn/programs"
    assert second == "https://iit.tn/programs"
    assert canonical_page_url(first) == canonical_page_url(second)
    assert normalize_url("https://outside.example/") is None
    assert normalize_url("http://127.0.0.1/") is None
    assert normalize_url("https://iit.tn/account") is None
    assert normalize_url("https://iit.tn/public/%2e%2e/login") is None
    assert normalize_url("https://iit.tn/%61ccount") is None
    assert normalize_url("https://iit.tn/search?q=student") is None


@pytest.mark.parametrize(
    "url",
    [
        "javascript:alert(1)",
        "file:///etc/passwd",
        "ftp://iit.tn/document",
        "mailto:admin@iit.tn",
    ],
)
def test_dangerous_or_non_http_schemes_are_rejected(url):
    assert normalize_url(url, base_url="https://iit.tn/") is None
