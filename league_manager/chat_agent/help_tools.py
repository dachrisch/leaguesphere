from django.utils.translation import get_language

from league_manager.help import loader
from league_manager.help.registry import HELP_TOPICS, localized


def search_help_topics(query, user=None):
    """Return only visible help topics, ranked by query word overlap."""
    terms = {word for word in query.lower().split() if len(word) > 2}
    language = loader.normalize_language(get_language())
    matches = []
    for topic in HELP_TOPICS:
        if topic.staff_only and not getattr(user, "is_staff", False):
            continue
        text = " ".join(
            (
                localized(topic.title, language),
                localized(topic.summary, language),
                loader.read_topic_markdown(topic, language),
            )
        ).lower()
        score = sum(term in text for term in terms)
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
