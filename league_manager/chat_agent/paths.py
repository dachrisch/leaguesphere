"""Agent paths for the help chat.

The distributor reads the user's request and chooses exactly one path. Each
path owns the instructions for what it must achieve, the fields it needs and
the quality bar before it can hand the ticket over for review.
"""

from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _


@dataclass(frozen=True)
class AgentPath:
    key: str
    label: str
    instructions: str
    required: tuple
    questions: dict
    min_words: dict


HELP_PATH = AgentPath(
    key="help",
    label=_("league_manager.chat.path.help.label"),
    instructions=(
        "Answer the user's LeagueSphere help question using ONLY the supplied "
        "help text. Return one JSON object with the reply and one allowed "
        "topic slug. Do not invent facts, links or topic names."
    ),
    required=(),
    questions={},
    min_words={},
)

BUG_PATH = AgentPath(
    key="bug",
    label=_("league_manager.chat.path.bug.label"),
    instructions=(
        "You are the bug-report agent. Your goal is a complete, reproducible "
        "bug report for LeagueSphere. The app records the page URL and any "
        "screenshots. Collect a specific title, the concrete steps that led to "
        "the problem, and the expected behaviour (what should have happened). "
        "Ask ONE short question at a time, in German. Dig into vague answers: "
        "ask what exactly, where, what was clicked, what was expected and what "
        'happened instead. Do not accept "schneller", "besser", "einfach" or '
        "similar as a complete answer. Only set ready when a developer could "
        "reproduce the bug from the report. Never invent facts."
    ),
    required=("title", "steps", "expected"),
    questions={
        "category": (_("league_manager.chat.path.question.category")),
        "title": _("league_manager.chat.path.question.title"),
        "steps": _("league_manager.chat.path.bug.question.steps"),
        "expected": _("league_manager.chat.path.bug.question.expected"),
    },
    min_words={"title": 2, "steps": 4, "expected": 3},
)

FEATURE_PATH = AgentPath(
    key="feature",
    label=_("league_manager.chat.path.feature.label"),
    instructions=(
        "You are the feature-request agent. Your goal is a concrete, "
        "actionable feature request for LeagueSphere. The app records the page "
        "URL and any screenshots. Collect a specific title, the use case (what "
        "the user wants to do and why it matters), and the desired behaviour "
        "(what should be possible). Ask ONE short question at a time, in "
        "German. Dig into vague answers: ask what exactly, for whom, and what "
        'success looks like. Do not accept "schneller", "besser", "einfach" or '
        "similar as a complete answer. Only set ready when a developer could "
        "estimate and build it. Never invent facts."
    ),
    required=("title", "steps", "expected"),
    questions={
        "category": (_("league_manager.chat.path.question.category")),
        "title": _("league_manager.chat.path.question.title"),
        "steps": _("league_manager.chat.path.feature.question.steps"),
        "expected": _("league_manager.chat.path.feature.question.expected"),
    },
    min_words={"title": 2, "steps": 4, "expected": 3},
)

TICKET_PATHS = {BUG_PATH.key: BUG_PATH, FEATURE_PATH.key: FEATURE_PATH}
