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


def search_help_topics(query, user=None):
    """Return only visible help topics, ranked by meaningful query words."""
    terms = {
        word
        for word in query.lower().split()
        if len(word) > 2 and word not in STOPWORDS
    }
    language = loader.normalize_language(get_language())
    matches = []
    for topic in HELP_TOPICS:
        if topic.staff_only and not getattr(user, "is_staff", False):
            continue
        title = localized(topic.title, language).lower()
        summary = localized(topic.summary, language).lower()
        body = loader.read_topic_markdown(topic, language).lower()
        # A title or summary hit means the topic is about the query; a body hit
        # only means it mentions it. Weight accordingly so dedicated topics win.
        score = sum(
            3 * (term in title) + 2 * (term in summary) + (term in body)
            for term in terms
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
    return [item for _, item in matches]
