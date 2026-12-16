from fastapi import APIRouter, Path, Query, status

from src.schema.task_schema import (
    TaskCreateSchema,
    TaskSchema,
    TaskUpdateSchema,
)
from src.service.task_service import TaskService

router = APIRouter()


@router.post(
    "create",
    response_model=TaskSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Создать задачу",
)
async def create_task(
    schema: TaskCreateSchema,
):
    return await TaskService.create(schema)


@router.get("get", response_model=list[TaskSchema], summary="Получить задачи")
async def list_tasks(
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
):
    return await TaskService.list_all(offset=offset, limit=limit)


@router.get(
    "get/{task_id}",
    response_model=TaskSchema,
    summary="Получить задачу",
)
async def get_task(
    task_id: int = Path(..., ge=1),
):
    return await TaskService.get(task_id)


@router.patch(
    "update/{task_id}",
    response_model=TaskSchema,
    summary="Изменить задачу",
)
async def update_task(
    schema: TaskUpdateSchema,
    task_id: int = Path(..., ge=1),
):
    return await TaskService.update(task_id, schema)


@router.delete("delete/{task_id}", summary="Мягко удалить задачу")
async def delete_task(
    task_id: int = Path(..., ge=1),
):
    return await TaskService.delete(task_id)
