from typing import ClassVar

from tortoise import fields, migrations
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies: ClassVar = [("models", "0007_trip_transport")]
    initial = False
    operations: ClassVar = [
        ops.AlterField(
            model_name="UserSettingsORM",
            name="map_theme",
            field=fields.CharField(default="system", max_length=16),
        ),
        # BaseORM выставляет версию 1 при создании и увеличивает при каждом сохранении.
        # Если настройки уже меняли, сохраняем выбор пользователя.
        ops.RunSQL(
            "UPDATE user_settings SET map_theme = 'system' WHERE version = 1 AND map_theme = 'light'",
            reverse_sql="UPDATE user_settings SET map_theme = 'light' WHERE version = 1 AND map_theme = 'system'",
        ),
    ]
