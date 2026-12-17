from typing import ClassVar

from tortoise import fields, migrations
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies: ClassVar = [("models", "0008_system_theme")]
    initial = False
    operations: ClassVar = [
        ops.AddField(
            model_name="UserSettingsORM",
            name="email_opted_in_at",
            field=fields.DatetimeField(null=True),
        ),
        ops.AlterField(
            model_name="UserSettingsORM",
            name="email_notifications",
            field=fields.BooleanField(default=False),
        ),
    ]
