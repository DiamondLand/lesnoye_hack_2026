from typing import Annotated

from fastapi import Depends

from src.database.auth_models import UserORM
from src.utils.auth import get_current_active_user

CurrentUser = Annotated[UserORM, Depends(get_current_active_user)]
