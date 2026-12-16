from src.database.task_models import TaskORM
from src.schema.task_schema import TaskCreateSchema, TaskUpdateSchema
from src.utils.exception import TaskNotFoundException


def _serialize_task(task: TaskORM) -> dict:
    """Преобразовать ORM-объект в JSON-совместимый словарь."""
    return {
        "id": task.id,
        "title": task.title,
        "description": task.description,
        "is_completed": task.is_completed,
        "is_deleted": task.is_deleted,
        "version": task.version,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


class TaskService:
    """Пример слоя бизнес-логики для работы с моделью TaskORM."""

    @staticmethod
    async def create(schema: TaskCreateSchema) -> dict:
        task = await TaskORM.create(**schema.model_dump())
        return _serialize_task(task)

    @staticmethod
    async def list_all(*, offset: int, limit: int) -> list[dict]:
        tasks = await TaskORM.filter(is_deleted=False).offset(offset).limit(limit).all()
        return [_serialize_task(task) for task in tasks]

    @staticmethod
    async def get(task_id: int) -> dict:
        task = await TaskORM.get_or_none(id=task_id, is_deleted=False)
        if task is None:
            raise TaskNotFoundException
        return _serialize_task(task)

    @staticmethod
    async def update(task_id: int, schema: TaskUpdateSchema) -> dict:
        task = await TaskORM.get_or_none(id=task_id, is_deleted=False)
        if task is None:
            raise TaskNotFoundException

        values = schema.model_dump(exclude_unset=True)
        for field_name, value in values.items():
            setattr(task, field_name, value)
        if values:
            await task.save()
        return _serialize_task(task)

    @staticmethod
    async def delete(task_id: int) -> dict[str, str]:
        task = await TaskORM.get_or_none(id=task_id, is_deleted=False)
        if task is None:
            raise TaskNotFoundException
        task.is_deleted = True
        await task.save(update_fields=["is_deleted", "updated_at"])
        return {"message": "Задача помечена как удалённая"}
