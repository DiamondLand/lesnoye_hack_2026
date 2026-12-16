from tortoise import migrations
from tortoise.migrations import operations as ops
from tortoise.fields.base import OnDelete
from tortoise import fields
from tortoise.indexes import Index

class Migration(migrations.Migration):
    dependencies = [('models', '0003_email_auth')]

    initial = False

    operations = [
        ops.CreateModel(
            name='AvatarORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.OneToOneField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='avatar', on_delete=OnDelete.CASCADE)),
                ('image', fields.BinaryField()),
            ],
            options={'table': 'user_avatar', 'app': 'models', 'pk_attr': 'id', 'table_description': 'Аватар пользователя храним отдельно от профиля, чтобы не грузить его каждый раз.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='SessionORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.ForeignKeyField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='sessions', on_delete=OnDelete.CASCADE)),
                ('user_agent', fields.CharField(null=True, max_length=512)),
                ('ip', fields.CharField(null=True, max_length=64)),
                ('last_used_at', fields.DatetimeField(null=True, auto_now=False, auto_now_add=False)),
                ('expires_at', fields.DatetimeField(auto_now=False, auto_now_add=False)),
                ('revoked_at', fields.DatetimeField(null=True, auto_now=False, auto_now_add=False)),
            ],
            options={'table': 'auth_session', 'app': 'models', 'indexes': [Index(fields=['user', 'revoked_at']), Index(fields=['expires_at'])], 'pk_attr': 'id', 'table_description': 'Активная сессия пользователя. JWT ссылается на неё через claim sid.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='UserAchievementORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.ForeignKeyField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='achievements', on_delete=OnDelete.CASCADE)),
                ('key', fields.CharField(max_length=64)),
                ('unlocked_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('seen_at', fields.DatetimeField(null=True, auto_now=False, auto_now_add=False)),
            ],
            options={'table': 'user_achievement', 'app': 'models', 'unique_together': (('user', 'key'),), 'pk_attr': 'id', 'table_description': 'Полученное пользователем достижение с датой открытия.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='UserSettingsORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.OneToOneField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='settings', on_delete=OnDelete.CASCADE)),
                ('language', fields.CharField(default='ru', max_length=8)),
                ('map_theme', fields.CharField(default='light', max_length=16)),
                ('email_notifications', fields.BooleanField(default=True)),
                ('private_profile', fields.BooleanField(default=False)),
            ],
            options={'table': 'user_settings', 'app': 'models', 'pk_attr': 'id', 'table_description': 'Настройки личного кабинета.'},
            bases=['BaseORM'],
        ),
        ops.AddField(
            model_name='UserORM',
            name='avatar_updated_at',
            field=fields.DatetimeField(null=True, auto_now=False, auto_now_add=False),
        ),
        ops.AddField(
            model_name='UserORM',
            name='bio',
            field=fields.TextField(null=True, unique=False),
        ),
        ops.AddField(
            model_name='UserORM',
            name='display_name',
            field=fields.CharField(null=True, max_length=100),
        ),
        ops.AddField(
            model_name='UserORM',
            name='home_region_code',
            field=fields.CharField(null=True, max_length=8),
        ),
    ]
