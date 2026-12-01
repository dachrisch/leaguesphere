import difflib
import re

from django.utils.translation import get_language

from league_manager.help import loader
from league_manager.help.registry import HELP_TOPICS, localized

STOPWORDS = {
    "was",
    "ist",
    "die",
    "der",
    "das",
    "den",
    "dem",
    "wie",
    "bitte",
    "the",
    "what",
    "whats",
    "mein",
    "meine",
    "unsere",
    "ein",
    "eine",
}

# Curated aliases: common words and frequent misspellings for a help topic slug.
TOPIC_ALIASES = {
    "scorecard": "spieltag-v2",
    "ergebnisse": "ergebnisse-erfassen",
    "ergebnis": "ergebnisse-erfassen",
    "ergebnisser": "ergebnisse-erfassen",
    "liveticker": "liveticker",
    "spieltage": "spieltage",
    "gameday": "spieltage",
    "tabelle": "ligatabellen",
    "tabellen": "ligatabellen",
    "widget": "share-widget",
}
ALIAS_CUTOFF = 0.82
FUZZY_CUTOFF = 0.86


def _terms(query):
    """Meaningful query words plus curated aliases and close alias matches."""
    raw = [
        word
        for word in query.lower().split()
        if len(word) > 2 and word not in STOPWORDS
    ]
    terms = set(raw)
    for word in raw:
        close = difflib.get_close_matches(
            word, TOPIC_ALIASES.keys(), n=1, cutoff=ALIAS_CUTOFF
        )
        if close:
            terms.add(close[0])
    return terms


def _fuzzy_hit(term, text):
    words = re.findall(r"[a-zäöüß0-9]+", text.lower())
    return bool(difflib.get_close_matches(term, words, n=1, cutoff=FUZZY_CUTOFF))


def search_help_topics(query, user=None, limit=None):
    """Return visible help topics ranked by meaningful words, aliases and typos."""
    terms = _terms(query)
    alias_slugs = {TOPIC_ALIASES[term] for term in terms if term in TOPIC_ALIASES}
    language = loader.normalize_language(get_language())
    matches = []
    for topic in HELP_TOPICS:
        if topic.staff_only and not getattr(user, "is_staff", False):
            continue
        title = localized(topic.title, language).lower()
        summary = localized(topic.summary, language).lower()
        body = loader.read_topic_markdown(topic, language).lower()
        # A title or summary hit means the topic is about the query; a body hit
        # only means it mentions it. Curated aliases and close spellings get a
        # bounded boost without giving the model control over retrieval.
        score = sum(
            3 * (term in title) + 2 * (term in summary) + (term in body)
            for term in terms
        )
        if topic.slug in alias_slugs:
            score += 4
        score += sum(
            _fuzzy_hit(term, title + " " + summary)
            for term in terms
            if len(term) >= 5 and term not in title and term not in summary
        )
        if score:
            matches.append(
                (
                    score,
                    {
                        "slug": topic.slug,
                        "title": localized(topic.title, language),
                        "summary": localized(topic.summary, language),
                        "url": f"/help/{topic.slug}/",
                    },
                )
            )
    matches.sort(key=lambda item: (-item[0], item[1]["slug"]))
    results = [item for _, item in matches]
    return results[:limit] if limit is not None else results
