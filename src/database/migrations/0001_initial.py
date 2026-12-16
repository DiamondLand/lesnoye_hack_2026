from tortoise import migrations
from tortoise.migrations import operations as ops
import functools
from json import dumps, loads
from tortoise.fields.base import OnDelete
from tortoise import fields
from tortoise.indexes import Index

class Migration(migrations.Migration):
    initial = True

    operations = [
        ops.CreateModel(
            name='EmailCodeORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('email', fields.CharField(max_length=254)),
                ('purpose', fields.CharField(max_length=16)),
                ('code_hash', fields.CharField(max_length=255)),
                ('attempts', fields.IntField(default=0)),
                ('expires_at', fields.DatetimeField(auto_now=False, auto_now_add=False)),
            ],
            options={'table': 'email_code', 'app': 'models', 'unique_together': (('email', 'purpose'),), 'pk_attr': 'id', 'table_description': 'Для каждого действия на один адрес действует только последний код.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='UserORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('email', fields.CharField(unique=True, max_length=254)),
                ('login', fields.CharField(null=True, unique=True, max_length=40)),
                ('password_hash', fields.CharField(null=True, max_length=255)),
                ('telegram_id', fields.BigIntField(null=True, unique=True)),
            ],
            options={'table': 'traveler', 'app': 'models', 'pk_attr': 'id', 'table_description': 'Единый профиль для браузера и Telegram Mini App.'},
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
                ('token_hash', fields.CharField(unique=True, max_length=64)),
                ('expires_at', fields.DatetimeField(db_index=True, auto_now=False, auto_now_add=False)),
            ],
            options={'table': 'auth_session', 'app': 'models', 'pk_attr': 'id', 'table_description': 'Храним только отпечаток выданного токена.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='TripORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.ForeignKeyField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='trips', on_delete=OnDelete.CASCADE)),
                ('title', fields.CharField(max_length=150)),
                ('description', fields.TextField(null=True, unique=False)),
            ],
            options={'table': 'trip', 'app': 'models', 'pk_attr': 'id', 'table_description': 'Поездка объединяет посещения одного путешественника.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='VisitORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.ForeignKeyField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='visits', on_delete=OnDelete.CASCADE)),
                ('trip', fields.ForeignKeyField('models.TripORM', source_field='trip_id', null=True, db_constraint=True, to_field='id', related_name='visits', on_delete=OnDelete.CASCADE)),
                ('place_id', fields.CharField(null=True, max_length=64)),
                ('region_code', fields.CharField(max_length=8)),
                ('city_id', fields.CharField(null=True, max_length=64)),
                ('kind', fields.CharField(max_length=16)),
                ('name', fields.CharField(max_length=200)),
                ('latitude', fields.FloatField()),
                ('longitude', fields.FloatField()),
                ('visited_on', fields.DateField()),
                ('position', fields.IntField(default=0)),
                ('memory', fields.TextField(null=True, unique=False)),
                ('emotions', fields.JSONField(default=list, encoder=functools.partial(dumps, separators=(',', ':')), decoder=loads)),
                ('rating', fields.SmallIntField(null=True)),
            ],
            options={'table': 'visit', 'app': 'models', 'indexes': [Index(fields=['user', 'visited_on']), Index(fields=['trip', 'visited_on'])], 'pk_attr': 'id', 'table_description': 'Запись дневника. Одно место можно посетить несколько раз.'},
            bases=['BaseORM'],
        ),
        ops.CreateModel(
            name='PhotoORM',
            fields=[
                ('id', fields.IntField(generated=True, primary_key=True, unique=True, db_index=True)),
                ('created_at', fields.DatetimeField(auto_now=False, auto_now_add=True)),
                ('updated_at', fields.DatetimeField(auto_now=True, auto_now_add=False)),
                ('is_deleted', fields.BooleanField(default=False)),
                ('version', fields.IntField(default=0)),
                ('user', fields.ForeignKeyField('models.UserORM', source_field='user_id', db_constraint=True, to_field='id', related_name='photos', on_delete=OnDelete.CASCADE)),
                ('visit', fields.ForeignKeyField('models.VisitORM', source_field='visit_id', null=True, db_constraint=True, to_field='id', related_name='photos', on_delete=OnDelete.CASCADE)),
                ('latitude', fields.FloatField(null=True)),
                ('longitude', fields.FloatField(null=True)),
                ('taken_at', fields.CharField(null=True, max_length=32)),
                ('image', fields.BinaryField()),
            ],
            options={'table': 'photo', 'app': 'models', 'indexes': [Index(fields=['user', 'visit'])], 'pk_attr': 'id', 'table_description': 'Снимок остаётся черновиком, пока пользователь не выберет посещение.'},
            bases=['BaseORM'],
        ),
    ]
