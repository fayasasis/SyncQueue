import factory

from apps.accounts.tests.factories import UserFactory
from apps.core.timeutils import now
from apps.rooms.models import Room, RoomMembership
from apps.rooms.services import codes


class RoomFactory(factory.django.DjangoModelFactory):
    code = factory.LazyFunction(codes.allocate)
    name = factory.Sequence(lambda n: f"Room {n}")
    host = factory.SubFactory(UserFactory)

    class Meta:
        model = Room
        skip_postgeneration_save = True

    @factory.post_generation
    def host_membership(room, create, extracted, **kwargs):
        if create:
            RoomMembership.objects.get_or_create(
                room=room,
                user=room.host,
                defaults={"role": RoomMembership.Role.HOST, "last_seen_at": now()},
            )


class MembershipFactory(factory.django.DjangoModelFactory):
    room = factory.SubFactory(RoomFactory)
    user = factory.SubFactory(UserFactory)
    role = RoomMembership.Role.LISTENER
    last_seen_at = factory.LazyFunction(now)

    class Meta:
        model = RoomMembership
