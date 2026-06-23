from django.core.management.base import BaseCommand

from apps.documents.services import reset_to_initial


class Command(BaseCommand):
    help = "Reset all document data to the freshly-imported baseline (for testing)."

    def add_arguments(self, parser):
        parser.add_argument("--source", default=None)

    def handle(self, *args, **options):
        result = reset_to_initial(source=options["source"])
        self.stdout.write(self.style.SUCCESS(f"Reset complete: {result}"))
