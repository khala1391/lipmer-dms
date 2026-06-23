from django.core.management.base import BaseCommand

from apps.documents.services import seed_demo_data


class Command(BaseCommand):
    help = "Generate demo documents stuck in each workflow step (cleared by reset_demo)."

    def handle(self, *args, **options):
        result = seed_demo_data()
        self.stdout.write(self.style.SUCCESS(f"Demo data: {result}"))
