import inspect
from importlib import import_module

from django.apps import apps
from django.utils.functional import Promise
from django.utils.translation import gettext

_MENU_ITEMS_ATTR = "_league_manager_menu_items"


def display_menu_name(name):
    """The menu group's shown name: a plain code label is translated
    ("Analytics" -> "Auswertungen"), a lazy proxy is already translated and
    is returned unchanged (UI review #3146)."""
    return name if isinstance(name, Promise) else gettext(name)


def get_menu_items(request):
    """Collect the app menus, memoized on the request.

    The header context processor (``global_menu``) and the navigation
    catalogue (``nav_catalogue``) share one build per request."""
    if request is not None:
        cached = getattr(request, _MENU_ITEMS_ATTR, None)
        if cached is not None:
            return cached

    menus = {}

    for app_config in apps.get_app_configs():
        try:
            menu_module = import_module(f"{app_config.name}.menu")

            for name, obj in inspect.getmembers(menu_module, inspect.isclass):
                if name.startswith(app_config.name.capitalize() + "Menu"):
                    menu_instance = obj()

                    menu_name = display_menu_name(menu_instance.get_name())
                    try:
                        menu_items = menu_instance.get_menu_items(request)
                    except Exception:
                        # Skip this menu if it fails to retrieve items (e.g. DB connection error)
                        continue

                    if menu_name in menus:
                        menus[menu_name]["items"].extend(menu_items)
                    else:
                        menus[menu_name] = {
                            "name": menu_name,
                            "items": menu_items,
                        }
        except (ImportError, AttributeError):
            # Skip apps without a menu.py or with no matching menu classes
            continue

    if request is not None:
        setattr(request, _MENU_ITEMS_ATTR, menus)
    return menus
