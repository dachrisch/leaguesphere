"""The brand theme's colour pairs stay readable (WCAG AA, 4.5:1).

The colours are read from ``brand.css`` itself: a token that changes there is
checked here without touching this file.
"""

import re
from pathlib import Path

import pytest
from django.template.loader import get_template

BRAND_CSS = (
    Path(__file__).resolve().parents[1] / "static/league_manager/css/brand.css"
).read_text(encoding="utf-8")

# (text, background) as the theme pairs them.
PAIRS = [
    ("--ls-navy", "--ls-ground"),
    ("--ls-navy", "--ls-surface"),
    ("--ls-navy", "--ls-soft"),
    ("--ls-navy", "--ls-orange"),
    ("--ls-navy", "--ls-orange-hover"),
    ("--ls-surface", "--ls-navy"),
    ("--ls-surface", "--ls-navy-ink"),
    ("--ls-surface", "--ls-danger"),
    ("--ls-surface", "--ls-danger-ink"),
    ("--ls-muted", "--ls-ground"),
    ("--ls-muted", "--ls-surface"),
    ("--ls-muted", "--ls-soft"),
    ("--ls-danger", "--ls-ground"),
    ("--ls-danger", "--ls-surface"),
    ("--ls-danger", "--ls-soft"),
    ("--ls-danger", "--ls-danger-hover"),
    ("--ls-success-ink", "--ls-success-bg"),
    ("--ls-success-ink", "--ls-ground"),
    ("--ls-warning-ink", "--ls-warning-bg"),
    ("--ls-warning-ink", "--ls-ground"),
    ("--ls-danger-ink", "--ls-danger-bg"),
    ("--ls-neutral-ink", "--ls-neutral-bg"),
    ("--ls-neutral-ink", "--ls-ground"),
]

# Bootstrap wants these colours a second time, as bare RGB channels.
RGB_TWINS = {
    "--bs-body-color-rgb": "--ls-navy",
    "--bs-primary-rgb": "--ls-navy",
    "--bs-link-color-rgb": "--ls-navy",
    "--bs-link-hover-color-rgb": "--ls-danger",
    "--bs-secondary-color-rgb": "--ls-muted",
    "--bs-secondary-rgb": "--ls-neutral-ink",
    "--bs-success-rgb": "--ls-success-ink",
    "--bs-warning-rgb": "--ls-warning-ink",
    "--bs-danger-rgb": "--ls-danger",
    "--bs-light-rgb": "--ls-ground",
    "--bs-dark-rgb": "--ls-navy",
}


def declared(name: str) -> str:
    """The value of the token's first declaration, which is the :root one."""
    match = re.search(rf"^\s*{re.escape(name)}:\s*([^;]+);", BRAND_CSS, re.MULTILINE)
    assert match, f"{name} is not declared in brand.css"
    return match.group(1).strip()


def channels(name: str) -> tuple[int, ...]:
    value = declared(name)
    assert re.fullmatch(r"#[0-9A-Fa-f]{6}", value), f"{name} is not a hex colour"
    return tuple(int(value[i : i + 2], 16) for i in (1, 3, 5))


def luminance(rgb: tuple[int, ...]) -> float:
    linear = [
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
        for c in (value / 255 for value in rgb)
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast(one: str, other: str) -> float:
    high, low = sorted((luminance(channels(one)), luminance(channels(other))))[::-1]
    return (high + 0.05) / (low + 0.05)


@pytest.mark.parametrize("text, background", PAIRS)
def test_text_is_readable_on_its_background(text, background):
    assert contrast(text, background) >= 4.5


@pytest.mark.parametrize("rgb_token, brand_token", RGB_TWINS.items())
def test_bootstrap_rgb_channels_match_the_brand_token(rgb_token, brand_token):
    written = tuple(int(part) for part in declared(rgb_token).split(","))
    assert written == channels(brand_token)


@pytest.mark.parametrize(
    "template, submits",
    [
        ("officials/selfservice/unassign_confirm.html", 1),
        ("officials/selfservice/delete_confirm.html", 2),
        ("roster/pass_number_decide.html", 1),
    ],
)
def test_destructive_submit_is_paired_with_a_neutral_cancel(template, submits):
    source = get_template(template).template.source
    red = re.findall(
        r'<(?:a|button)[^>]*class="[^"]*btn-(?:outline-)?danger[^>]*>', source
    )
    links = re.findall(r'<a[^>]*class="btn [^"]*"', source)

    assert len(red) == submits
    assert all("btn btn-danger" in tag and 'type="submit"' in tag for tag in red)
    assert len(links) == submits
    assert all("btn-outline-secondary" in tag for tag in links)
