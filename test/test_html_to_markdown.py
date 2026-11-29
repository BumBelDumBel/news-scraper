"""ArticleExtractor: container scoping, heading levels, junk and text rules."""

import pytest
from bs4 import BeautifulSoup

from src.html_to_markdown import ArticleExtractor

PAGE = """
<html><body>
  <nav class="main"><p>Navigationsgetext, das nie im Artikel stehen darf.</p></nav>
  <article id="body">
    <p>Wichtiges <strong>mit</strong> Betonung und <a href="#">einem Link</a>.</p>
    <h2>Zwischenüberschrift</h2>
    <h3>Dritte Ebene</h3>
    <h4>Vierte Ebene wird Text</h4>
    <ul><li>Aufzaehlung ist kein Artikeltext</li></ul>
    <table><tr><td>Tabelle</td></td></tr></table>
    <blockquote><p>Zitat in einem Block</p></blockquote>
    <div class="teaser"><p>Teaser-Überschrift</p><h2>Fremde Geschichte</h2></div>
    <p class="lead">Vortext tiefer verschachtelt</p>
    <p>   </p>
    <p>Michael Mayer, Sicherheitsexperte</p>
    <p>Sendung: Heute, 20 Uhr</p>
    <p>Weich&#173;trennung und<br>Umbruch</p>
    <script type="application/ld+json">{"@context": "schema.org"}</script>
  </article>
</body></html>
"""


@pytest.fixture
def extractor() -> ArticleExtractor:
    return ArticleExtractor(
        container_selector="article#body",
        extra_selectors=("p.lead",),
        drop_selectors=("div.teaser",),
        drop_text_patterns=(r"[\wä-ü]+ [\wä-ü]+, [^,]{2,40}", r"sendung:.*"),
    )


def markdown(extractor: ArticleExtractor) -> str:
    soup = BeautifulSoup(PAGE, "html.parser")
    container = extractor.find_container(soup)
    assert container is not None
    return ArticleExtractor.to_markdown(extractor.blocks(container), "  Titel   mit  Lücken ")


class TestBlocks:
    def test_heading_of_the_document_uses_the_given_title(self, extractor):
        assert markdown(extractor).startswith("# Titel mit Lücken\n")

    def test_page_chrome_outside_the_container_is_ignored(self, extractor):
        assert "Navigationsgetext" not in markdown(extractor)

    def test_direct_children_are_kept_in_document_order(self, extractor):
        body = markdown(extractor)
        assert body.index("Wichtiges mit") < body.index("## Zwischenüberschrift")
        assert body.index("## Zwischenüberschrift") < body.index("### Dritte Ebene")

    def test_headings_map_to_markdown_levels(self, extractor):
        assert "## Zwischenüberschrift" in markdown(extractor)
        assert "### Dritte Ebene" in markdown(extractor)

    def test_h4_is_flattened_to_plain_text(self, extractor):
        body = markdown(extractor)
        assert "Vierte Ebene wird Text" in body
        assert "#### Vierte Ebene" not in body

    def test_lists_tables_and_quotes_are_dropped(self, extractor):
        body = markdown(extractor)
        assert "Aufzaehlung" not in body
        assert "Tabelle" not in body
        assert "Zitat in einem Block" not in body

    def test_dropped_subtrees_take_their_children_with_them(self, extractor):
        body = markdown(extractor)
        assert "Teaser-Überschrift" not in body
        assert "Fremde Geschichte" not in body

    def test_extra_selectors_rescue_nested_body_paragraphs(self, extractor):
        assert "Vortext tiefer verschachtelt" in markdown(extractor)

    def test_inline_markup_is_flattened_without_breaking_words(self, extractor):
        assert "Wichtiges mit Betonung und einem Link." in markdown(extractor)

    def test_empty_paragraphs_are_skipped(self, extractor):
        assert "\n\n\n" not in markdown(extractor)

    def test_text_patterns_drop_metadata_blocks(self, extractor):
        body = markdown(extractor)
        assert "Michael Mayer, Sicherheitsexperte" not in body
        assert "Sendung: Heute" not in body

    def test_line_breaks_become_spaces_and_soft_hyphens_disappear(self, extractor):
        assert "Weichtrennung und Umbruch" in markdown(extractor)

    def test_scripts_inside_the_container_never_leak(self, extractor):
        assert "@context" not in markdown(extractor)

    def test_blocks_are_separated_by_exactly_one_blank_line(self, extractor):
        assert "\n\n" in markdown(extractor) and "\n\n\n" not in markdown(extractor)


class TestContainer:
    def test_a_missing_container_is_reported(self):
        extractor = ArticleExtractor(container_selector="article#nope")
        assert extractor.find_container(BeautifulSoup(PAGE, "html.parser")) is None
