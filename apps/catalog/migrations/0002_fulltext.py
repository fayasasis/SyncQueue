from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            "ALTER TABLE catalog_track ADD FULLTEXT INDEX ft_tracks (title, artist, album, mood_tags)",
            reverse_sql="ALTER TABLE catalog_track DROP INDEX ft_tracks",
        ),
    ]
