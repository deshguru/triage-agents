import pytest

from docs_triage.urlmap import DOCS_HOST, repo_dir, url_to_repo_path

URL = "https://docs.acme.example/analytics/reports/schedule-reports"


def test_maps_page_url_to_repo_path():
    assert DOCS_HOST == "docs.acme.example"
    assert url_to_repo_path(URL) == "analytics/reports/schedule-reports.md"


def test_nested_sections_are_kept():
    assert (
        url_to_repo_path("https://docs.acme.example/data-platform/datasets/refresh/intervals")
        == "data-platform/datasets/refresh/intervals.md"
    )


def test_repo_dir_is_the_section_folder():
    assert repo_dir("analytics/reports/schedule-reports.md") == "analytics/reports"


@pytest.mark.parametrize(
    "bad",
    [
        "https://docs.other.example/analytics/reports/x",  # wrong host
        "https://docs.acme.example/analytics",  # too short
        "https://docs.acme.example/analytics/reports",  # still too short
        "ftp://docs.acme.example/analytics/reports/x",  # wrong scheme
        "https://docs.acme.example/analytics/../../secrets",  # would leave the docs folder
        "https://docs.acme.example/analytics/reports/x.pdf",  # not a page
        "https://[broken/analytics/reports/x",  # urlsplit itself refuses it
        "not a url",
        "",
    ],
)
def test_rejects_bad_urls(bad):
    with pytest.raises(ValueError):
        url_to_repo_path(bad)


def test_trailing_slash_and_query_ignored():
    url = "https://docs.acme.example/billing/invoices/enable-invoice-overrides/?ref=nav"
    assert url_to_repo_path(url) == "billing/invoices/enable-invoice-overrides.md"


def test_fragment_and_surrounding_whitespace_ignored():
    assert url_to_repo_path(f"  {URL}#step-4 ") == url_to_repo_path(URL)
