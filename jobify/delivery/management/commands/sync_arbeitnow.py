from django.core.management.base import BaseCommand, CommandError

from delivery.services import sync_arbeitnow_jobs


class Command(BaseCommand):
    help = "Sync job listings from the Arbeitnow public Job Board API into Jobify."

    def add_arguments(self, parser):
        parser.add_argument(
            "--page",
            type=int,
            default=1,
            help="Arbeitnow API page number to fetch (default: 1).",
        )
        parser.add_argument(
            "--limit",
            type=int,
            default=None,
            help="Maximum number of jobs from the page to import (default: all on page).",
        )

    def handle(self, *args, **options):
        page = options["page"]
        limit = options["limit"]
        created_count, updated_count, error = sync_arbeitnow_jobs(
            page=page, limit=limit
        )
        if error:
            raise CommandError(error)

        self.stdout.write(
            self.style.SUCCESS(
                f"Arbeitnow sync complete (page {page}): "
                f"{created_count} created, {updated_count} updated."
            )
        )
