from tortoise import migrations
from tortoise.migrations import operations as ops

class Migration(migrations.Migration):
    dependencies = [('models', '0002_jwt_auth')]

    initial = False

    operations = [
        ops.RemoveField(model_name='UserORM', name='login'),
    ]
