from django.core.management.base import BaseCommand

from apps.ai_dj.models import SessionRecap
from apps.ai_dj.service import safe_generate_final
from apps.rooms.models import Room


def finalize() -> int:
    finalized = SessionRecap.objects.filter(is_final=True).values("room_id")
    rooms = list(Room.objects.filter(state=Room.State.ENDED).exclude(pk__in=finalized))
    for room in rooms:
        safe_generate_final(room)
    return len(rooms)


class Command(BaseCommand):
    help = "Generate final recaps for ENDED rooms that do not have one yet."

    def handle(self, *args, **options):
        self.stdout.write(f"finalized={finalize()}")
