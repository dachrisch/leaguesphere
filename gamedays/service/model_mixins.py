"""Shared model mixins and helpers."""

from django.db import models
from django.utils.text import slugify

from gamedays.service.fan_display import normalize_display_name


def unique_slug(instance, name) -> str:
    """A free slug for ``name``, never empty.

    A name without Latin letters slugifies to nothing, and every page that
    links the object then fails to build the URL; two names may also slugify
    to the same text. The first gets the model's name, the second a number.
    """
    model = type(instance)
    base = slugify(name) or model._meta.model_name
    taken = set(
        model.objects.filter(slug__startswith=base)
        .exclude(pk=instance.pk)
        .values_list("slug", flat=True)
    )
    slug, counter = base, 2
    while slug in taken:
        slug = f"{base}-{counter}"
        counter += 1
    return slug


class BumpUpdatedAtOnSaveMixin(models.Model):
    """Bump auto_now updated_at even on partial save(update_fields=[...]).

    Plain auto_now only fires for fields Django actually writes: a partial
    save skips any field not listed (proven empirically -- Gameday.save
    documents the same trap). The snapshot ETag's freshness depends on
    Max(updated_at), so every save must bump it.
    NOTE: queryset .update() calls bypass save() entirely -- those call
    sites set updated_at=timezone.now() explicitly.
    """

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            kwargs["update_fields"] = set(update_fields) | {"updated_at"}
        if hasattr(self, "display_name"):
            self.display_name = normalize_display_name(self.display_name)
        super().save(*args, **kwargs)
