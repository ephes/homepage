import json
from datetime import date

from cast.models import Blog, Post
from django.core.management.base import BaseCommand, CommandError
from django.urls import reverse


def audit_post(post, blog):
    missing = []
    images = {image.pk: (image, {"direct"}) for image in post.images.all()}
    for gallery in post.galleries.all():
        for image in gallery.images.all():
            images.setdefault(image.pk, (image, set()))[1].add("gallery")
    for image_id, (image, roles) in sorted(images.items()):
        if not image.description.strip():
            missing.append({"id": image_id, "roles": sorted(roles), "empty_alt": not image.default_alt_text.strip()})

    cover_owner = post if post.cover_image_id else blog
    if cover_owner.cover_image_id and not cover_owner.cover_alt_text.strip():
        role = "post cover" if cover_owner is post else "blog cover"
        missing.append({"id": cover_owner.cover_image_id, "roles": [role], "empty_alt": True})

    checked = len(images) + int(bool(cover_owner.cover_image_id))
    return checked, {
        "id": post.pk,
        "title": post.title,
        "edit_url": reverse("wagtailadmin_pages:edit", args=[post.pk]),
        "missing_search_description": not post.search_description.strip(),
        "missing_images": missing,
    }


def audit_blog(blog, since, limit):
    posts = Post.objects.child_of(blog).live().public().order_by("-visible_date", "-pk")
    if since:
        posts = posts.filter(visible_date__date__gte=since)
    posts = posts.prefetch_related("images", "galleries__images")[:limit]
    findings = []
    counts = dict(posts=0, images=0, missing_images=0, missing_search_descriptions=0)
    for post in posts.iterator(chunk_size=100):
        checked, row = audit_post(post, blog)
        counts["posts"] += 1
        counts["images"] += checked
        counts["missing_images"] += len(row["missing_images"])
        counts["missing_search_descriptions"] += int(row["missing_search_description"])
        if row["missing_images"] or row["missing_search_description"]:
            findings.append(row)
    return {"id": blog.pk, "slug": blog.slug, "counts": counts, "findings": findings}


def image_tasks(reports):
    groups = {}
    for report in reports:
        for post in report["findings"]:
            for image in post["missing_images"]:
                roles = image["roles"]
                owner_type, owner_id = "image", image["id"]
                if "post cover" in roles:
                    owner_type, owner_id = "post", post["id"]
                elif "blog cover" in roles:
                    owner_type, owner_id = "blog", report["id"]
                key = (owner_type, owner_id)
                if key not in groups:
                    groups[key] = {
                        "image_id": image["id"],
                        "owner_type": owner_type,
                        "owner_id": owner_id,
                        "empty_alt": image["empty_alt"],
                        "roles": set(),
                        "post_ids": set(),
                    }
                groups[key]["roles"].update(roles)
                groups[key]["post_ids"].add(post["id"])
    return [{**task, "roles": sorted(task["roles"]), "post_ids": sorted(task["post_ids"])} for task in groups.values()]


class Command(BaseCommand):
    help = "Audit public posts for missing image descriptions, cover alt text and search descriptions."

    def add_arguments(self, parser):
        parser.add_argument("--blog", metavar="SLUG", help="Audit one public blog (default: all).")
        parser.add_argument("--since", type=date.fromisoformat, metavar="YYYY-MM-DD", help="Inclusive visible date.")
        parser.add_argument("--limit", type=int, help="Check at most this many newest posts per blog.")
        parser.add_argument(
            "--by-image", action="store_true", help="List one task per image description or cover owner."
        )
        parser.add_argument("--json", action="store_true", help="Emit a JSON report.")

    def handle(self, *args, **options):
        limit = options["limit"]
        if limit is not None and limit < 1:
            raise CommandError("--limit must be a positive number")
        blogs = Blog.objects.live().public().order_by("path")
        if options["blog"] is not None:
            try:
                blogs = [blogs.get(slug=options["blog"])]
            except Blog.DoesNotExist as error:
                raise CommandError("No public blog with that slug") from error
            except Blog.MultipleObjectsReturned as error:
                raise CommandError("Ambiguous public blog slug") from error

        reports = [audit_blog(blog, options["since"], limit) for blog in blogs]
        if options["by_image"]:
            tasks = image_tasks(reports)
            if options["json"]:
                self.stdout.write(json.dumps({"image_tasks": tasks}))
            elif tasks:
                for task in tasks:
                    alt = "empty alt" if task["empty_alt"] else "title fallback"
                    posts = ", ".join(map(str, task["post_ids"]))
                    self.stdout.write(
                        f"Image {task['image_id']} ({', '.join(task['roles'])}): {alt}; "
                        f"edit {task['owner_type']} {task['owner_id']}; posts: {posts}"
                    )
            else:
                self.stdout.write("No missing image descriptions or cover alt text.")
            return
        if options["json"]:
            self.stdout.write(json.dumps({"blogs": reports}, ensure_ascii=False))
            return
        for report in reports:
            self.stdout.write(f"Blog {report['slug']} (page {report['id']})")
            for row in report["findings"]:
                self.stdout.write(f"  {row['title']}  {row['edit_url']}")
                if row["missing_search_description"]:
                    self.stdout.write("    Missing search_description")
                for image in row["missing_images"]:
                    alt = "empty alt" if image["empty_alt"] else "title fallback"
                    self.stdout.write(f"    Image {image['id']} ({', '.join(image['roles'])}): {alt}")
            counts = report["counts"]
            self.stdout.write(
                f"  Checked {counts['posts']} posts and {counts['images']} images; "
                f"{counts['missing_images']} missing image descriptions, "
                f"{counts['missing_search_descriptions']} missing search descriptions."
            )
