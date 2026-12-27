"""Pages in another language than ``LANGUAGE_CODE`` (docs/deploy.rst, "Page Language")."""

from django.conf import settings
from django.utils import translation


def path_language(get_response):
    """Answer requests below a path in ``PATH_LANGUAGES`` in the language of that path.

    The site has no ``LocaleMiddleware`` that sets the language of every request, so an
    active language would stay for the next page of the thread. ``deactivate`` returns
    to ``LANGUAGE_CODE``.
    """

    def middleware(request):
        for prefix, language in settings.PATH_LANGUAGES.items():
            if request.path_info.startswith(prefix):
                translation.activate(language)
                try:
                    return get_response(request)
                finally:
                    translation.deactivate()
        return get_response(request)

    return middleware
