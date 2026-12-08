"""The docs link only to what exists, and every screenshot is shown with alt text, its light variant and the dark one
where the reader's colour scheme cannot choose."""

from pathlib import Path

from check_docs import REPOSITORY, problems, slug, targets


def test_docs_are_consistent() -> None:
    assert problems() == []


def test_slug_matches_github() -> None:
    assert slug("Send to …") == "send-to-"
    assert slug("The card says *Sent*") == "the-card-says-sent"
    assert slug("`notification_journal.query`") == "notification_journalquery"
    assert slug("The _Sent_ status") == "the-sent-status"


def test_problems_are_reported(tmp_path: Path) -> None:
    (tmp_path / "docs" / "screenshots").mkdir(parents=True)
    (tmp_path / "docs" / "screenshots" / "orphan-light.png").write_bytes(b"")
    (tmp_path / "docs" / "page.md").write_text("[Gone](gone.md) [Anchor](#nowhere)\n\n## Here\n\n[Fine](#here)\n")
    absolute = f"{REPOSITORY}blob/main/docs/page.md#here"
    (tmp_path / "README.md").write_text(f"[Relative](docs/page.md) [Absolute]({absolute})\n")
    assert problems(tmp_path) == [
        f"README.md: docs/page.md is relative; the Marketplace needs {REPOSITORY}blob/main/…",
        "docs/page.md: gone.md does not exist",
        "docs/page.md: #nowhere names no heading",
        "docs/screenshots/orphan-light.png is shown on no page",
    ]


def test_a_linked_badge_gives_its_picture_and_its_link() -> None:
    assert targets("[![Badge](https://x/y.svg)](docs/page.md)") == [("https://x/y.svg", True), ("docs/page.md", False)]


def test_a_picture_shows_its_light_variant_as_source_and_its_dark_one_as_image(tmp_path: Path) -> None:
    (tmp_path / "docs" / "screenshots").mkdir(parents=True)
    for shot in ("view-light.png", "view-dark.png"):
        (tmp_path / "docs" / "screenshots" / shot).write_bytes(b"")
    light = '<source media="(prefers-color-scheme: light)" srcset="screenshots/view-light.png">'
    dark = '<source media="(prefers-color-scheme: dark)" srcset="screenshots/view-dark.png">'
    (tmp_path / "docs" / "right.md").write_text(
        f'<picture>{light}<img src="screenshots/view-dark.png" alt="A view"></picture>\n'
    )
    (tmp_path / "docs" / "turned.md").write_text(
        f'<picture>{dark}<img src="screenshots/view-light.png" alt="A view"></picture>\n'
    )
    assert problems(tmp_path) == ["docs/turned.md: a picture without its light variant and the dark one as its image"]
