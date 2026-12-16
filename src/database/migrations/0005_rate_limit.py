from tortoise import migrations
from tortoise.migrations import operations as ops
from tortoise import fields

class Migration(migrations.Migration):
    dependencies = [('models', '0004_account_features')]

    initial = False

    operations = [
        ops.CreateModel(
            name='RateLimitORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('key', fields.CharField(unique=True, max_length=64)),
                ('hits', fields.IntField(default=0)),
                ('window_started_at', fields.DatetimeField(auto_now=False, auto_now_add=False)),
            ],
            options={'table': 'rate_limit', 'app': 'models', 'pk_attr': 'id', 'table_description': 'Счётчик запросов в скользящем окне (коды на почту, попытки входа).'},
            bases=['BaseORM'],
        ),
    ]
