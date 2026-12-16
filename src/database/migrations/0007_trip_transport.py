from tortoise import fields, migrations
from tortoise.migrations import operations as ops


class Migration(migrations.Migration):
    dependencies = [('models', '0006_trip_planning')]
    initial = False
    operations = [
        ops.AddField(
            model_name='TripORM',
            name='transport_modes',
            field=fields.JSONField(default=dict, db_default={}),
        ),
    ]
