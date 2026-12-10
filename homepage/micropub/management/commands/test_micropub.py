"""
Management command to test micropub functionality.

It creates and publishes a real post (which sends webmentions to the links in
it), so outside of DEBUG it only does so when ``--publish`` is given.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

from ...handler import CastPostMicropubHandler


class Command(BaseCommand):
    help = (
        "Test the micropub handler by creating and publishing a sample post. "
        "Outside of DEBUG this needs --publish, because the post goes live and sends webmentions."
    )

    def add_arguments(self, parser):
        parser.add_argument("--username", type=str, default="admin", help="Username to create post as")
        parser.add_argument("--title", type=str, default="Test Micropub Post", help="Post title")
        parser.add_argument(
            "--content", type=str, default="This is a test post created via the micropub handler.", help="Post content"
        )
        parser.add_argument(
            "--blog", type=str, default="", help="Slug of the target blog (defaults to MICROPUB_DEFAULT_BLOG_SLUG)"
        )
        parser.add_argument(
            "--publish",
            action="store_true",
            help="Really publish the post outside of DEBUG (it goes live and sends webmentions)",
        )

    def handle(self, *args, **options):
        if not (options["publish"] or settings.DEBUG):
            raise CommandError(
                "Refusing to publish a test post without DEBUG: the post goes live and sends webmentions. "
                "Pass --publish to do it anyway."
            )

        User = get_user_model()
        try:
            user = User.objects.get(username=options["username"])
        except User.DoesNotExist:
            raise CommandError(f"User '{options['username']}' not found") from None

        properties = {
            "name": [options["title"]],
            "content": [options["content"]],
            "category": ["test", "micropub"],
        }
        if options["blog"]:
            properties["mp-channel"] = [options["blog"]]

        try:
            entry = CastPostMicropubHandler().create_entry(properties, user)
        except Exception as error:
            # The handler's errors carry fixed messages, never the submission.
            raise CommandError(f"Error creating post: {error}") from error
        self.stdout.write(self.style.SUCCESS(f"Successfully created post: {entry.url}"))
