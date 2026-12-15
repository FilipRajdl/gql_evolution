import uuid
from uoishelpers.dataloaders.IDLoader import IDLoader

from src.DBDefinitions import FeedsTypeModel
from src.ServiceDefinitions.BaseService import BaseService, ServiceExceptionWithCode
from src.ServiceDefinitions.ServiceContext import ServiceContext

from .errors import (
    ERROR_MESSAGES,
    FEED_TYPE_HAS_CHILDREN,
    FEED_TYPE_NOT_FOUND,
    FEED_TYPE_PARENT_NOT_FOUND,
    FEED_TYPE_STALE_LASTCHANGE,
)
from .rbac import UNIVERSITY_RBACOBJECT_ID


def _user_id(ctx):
    user = getattr(ctx, "user", None)
    user_id = user.get("id") if isinstance(user, dict) else getattr(user, "id", None)
    return uuid.UUID(user_id) if isinstance(user_id, str) else user_id


class FeedsTypeService(BaseService[IDLoader[FeedsTypeModel]]):
    """Sluzba pro spravu stromoveho ciselniku typu feedu.

    Ciselnik je spolecny pro celou univerzitu, proto ho ridi RBAC objekt Univerzita
    (kdo smi zapisovat, kontroluji RBAC extensions mutaci - role administrator).
    """

    @classmethod
    async def getLoader(cls, ctx: ServiceContext) -> IDLoader[FeedsTypeModel]:
        return ctx.loaders.FeedsTypeModel

    
    @classmethod
    async def GetChildrenForType(cls, ctx: ServiceContext, parent_id):
        loader = await cls.getLoader(ctx)

        if isinstance(parent_id, str):
            parent_id = uuid.UUID(parent_id)

        children = await loader.filter_by(parent_id=parent_id)
        return list(children)

    @classmethod
    async def Create(cls, ctx: ServiceContext, entity, extraAttributes=None):
        parent_id = getattr(entity, "parent_id", None)
        if parent_id is not None:
            loader = await cls.getLoader(ctx)
            if await loader.load(parent_id) is None:
                raise ServiceExceptionWithCode(
                    ERROR_MESSAGES[FEED_TYPE_PARENT_NOT_FOUND],
                    code=FEED_TYPE_PARENT_NOT_FOUND,
                    location="FeedsTypeService.Create",
                )

        attributes = dict(extraAttributes or {})
        attributes["rbacobject_id"] = uuid.UUID(UNIVERSITY_RBACOBJECT_ID)
        attributes["createdby_id"] = _user_id(ctx)

        return await super().Create(ctx=ctx, entity=entity, extraAttributes=attributes)

    @classmethod
    async def Update(cls, ctx: ServiceContext, entity, extraValues=None):
        values = dict(extraValues or {})
        values["rbacobject_id"] = uuid.UUID(UNIVERSITY_RBACOBJECT_ID)
        values["changedby_id"] = _user_id(ctx)

        result = await super().Update(ctx=ctx, entity=entity, extraValues=values)
        # loader.update returns None when the row is missing or lastchange does not match
        if result is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_TYPE_STALE_LASTCHANGE],
                code=FEED_TYPE_STALE_LASTCHANGE,
                location="FeedsTypeService.Update",
            )
        return result

    @classmethod
    async def Delete(cls, ctx: ServiceContext, entity):
        loader = await cls.getLoader(ctx)
        # uoishelpers re-primes the row after update under a string key, not the UUID key load() uses; drop the stale copy
        loader.clear(entity.id)
        row = await loader.load(entity.id)
        if row is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_TYPE_NOT_FOUND],
                code=FEED_TYPE_NOT_FOUND,
                location="FeedsTypeService.Delete",
            )

        # the loader does not check lastchange on delete; the API always sends it, internal callers may omit it
        lastchange = getattr(entity, "lastchange", None)
        if lastchange is not None and lastchange != row.lastchange:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_TYPE_STALE_LASTCHANGE],
                code=FEED_TYPE_STALE_LASTCHANGE,
                location="FeedsTypeService.Delete",
            )

        # deleting a whole subtree of the shared catalog by accident is worse than an extra step
        # page() always queries the DB; filter_by() may return a list cached for 20 s that still has deleted children
        if await loader.page(limit=1, extendedfilter={"parent_id": row.id}):
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_TYPE_HAS_CHILDREN],
                code=FEED_TYPE_HAS_CHILDREN,
                location="FeedsTypeService.Delete",
            )

        return await super().Delete(ctx=ctx, entity=row)
