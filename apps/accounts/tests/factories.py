import factory

from apps.accounts.models import User


class UserFactory(factory.django.DjangoModelFactory):
    username = factory.Sequence(lambda n: f"listener{n}")
    email = factory.Sequence(lambda n: f"listener{n}@example.com")
    display_name = factory.LazyAttribute(lambda user: user.username)
    password = "StrongPassword!93"

    class Meta:
        model = User

    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        return model_class._default_manager.create_user(*args, **kwargs)
