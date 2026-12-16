from tortoise import migrations
from tortoise.migrations import operations as ops
from tortoise import fields

class Migration(migrations.Migration):
    dependencies = [('models', '0001_initial')]

    initial = False

    operations = [
        ops.AddField(
            model_name='UserORM',
            name='token_version',
            field=fields.IntField(default=0),
        ),
        ops.DeleteModel(name='SessionORM'),
    ]
