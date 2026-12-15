
import types
import uuid

import strawberry
from uoishelpers.dataloaders.IDLoader import IDLoader

from src.DBDefinitions import FeedsModel
from src.ServiceDefinitions.BaseService import (
    BaseService,
    ServiceExceptionWithCode,
)
from src.ServiceDefinitions.ServiceContext import ServiceContext

from .errors import (
    FEED_NOT_FOUND,
    FEED_NOT_OWNER,
    FEED_STALE_LASTCHANGE,
    FEED_USER_REQUIRED,
    ERROR_MESSAGES,
)


class FeedsService(BaseService[IDLoader[FeedsModel]]):

    @classmethod
    async def getLoader(cls, ctx: ServiceContext) -> IDLoader[FeedsModel]:
        return ctx.loaders.FeedsModel

    @classmethod
    def _get_user_id(cls, ctx: ServiceContext):
        user_id = (
            ctx.user.get("id")
            if isinstance(ctx.user, dict)
            else getattr(ctx.user, "id", None)
        )

        if isinstance(user_id, str):
            user_id = uuid.UUID(user_id)

        if user_id is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_USER_REQUIRED],
                code=FEED_USER_REQUIRED,
                location="FeedsService",
            )

        return user_id

    @classmethod
    async def EnsureUserIsOwnerForFeed(cls, ctx, feed_id):
        user_id = cls._get_user_id(ctx)

        if isinstance(feed_id, str):
            feed_id = uuid.UUID(feed_id)

        loader = await cls.getLoader(ctx)
        feed = await loader.load(feed_id)

        if feed is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_NOT_FOUND],
                code=FEED_NOT_FOUND,
                location="EnsureUserIsOwnerForFeed",
            )

        if feed.owner_id != user_id:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_NOT_OWNER],
                code=FEED_NOT_OWNER,
                location="EnsureUserIsOwnerForFeed",
            )

        return feed

    
    @classmethod
    async def ReadById(cls, ctx, id, as_admin=False):
        """as_admin: the caller is a university administrator (decided by the GraphQL layer from gql_ug roles) and may read any feed."""
        user_id = cls._get_user_id(ctx)

        if isinstance(id, str):
            id = uuid.UUID(id)

        loader = await cls.getLoader(ctx)
        feed = await loader.load(id)

        if feed is None:
            return None

        if not as_admin and feed.owner_id != user_id:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_NOT_OWNER],
                code=FEED_NOT_OWNER,
                location="FeedsService.ReadById",
            )

        return feed    

    @classmethod
    async def Create(cls, ctx, entity, extraAttributes=None):
        user_id = cls._get_user_id(ctx)

        attributes = dict(extraAttributes or {})
        attributes["owner_id"] = user_id
        attributes["createdby_id"] = user_id
        # feeds are personal: the RBAC object ruling a feed is its owner
        attributes["rbacobject_id"] = user_id

        return await super().Create(
            ctx=ctx,
            entity=entity,
            extraAttributes=attributes,
        )

    @classmethod
    async def Update(cls, ctx, entity, extraValues=None):
        feed = await cls.EnsureUserIsOwnerForFeed(
            ctx=ctx,
            feed_id=entity.id,
        )

        values = dict(extraValues or {})
        values["owner_id"] = feed.owner_id
        values["rbacobject_id"] = feed.owner_id
        values["id"] = feed.id
        values["changedby_id"] = cls._get_user_id(ctx)

        result = await super().Update(
            ctx=ctx,
            entity=entity,
            extraValues=values,
        )
        # loader.update returns None when lastchange does not match (optimistic locking)
        if result is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_STALE_LASTCHANGE],
                code=FEED_STALE_LASTCHANGE,
                location="FeedsService.Update",
            )
        return result

    @classmethod
    async def UpdateByAdmin(cls, ctx, entity, extraValues=None):
        """Administrator update of any feed (who is an administrator is checked by the RBAC extensions of the mutation).

        Unlike Update, the owner may be changed; the feed's sources then move to the new owner too,
        because a source is visible only when it and its feed have the same owner.
        """
        admin_id = cls._get_user_id(ctx)
        loader = await cls.getLoader(ctx)
        # uoishelpers re-primes the row after update under a string key, not the UUID key load() uses; drop the stale copy
        loader.clear(entity.id)
        feed = await loader.load(entity.id)
        if feed is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_NOT_FOUND],
                code=FEED_NOT_FOUND,
                location="FeedsService.UpdateByAdmin",
            )

        requested_owner = getattr(entity, "owner_id", None)
        new_owner = feed.owner_id if requested_owner in (None, strawberry.UNSET) else requested_owner
        if isinstance(new_owner, str):
            new_owner = uuid.UUID(new_owner)

        values = dict(extraValues or {})
        values["id"] = feed.id
        values["owner_id"] = new_owner
        values["rbacobject_id"] = new_owner
        values["changedby_id"] = admin_id

        result = await super().Update(ctx=ctx, entity=entity, extraValues=values)
        if result is None:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_STALE_LASTCHANGE],
                code=FEED_STALE_LASTCHANGE,
                location="FeedsService.UpdateByAdmin",
            )

        source_loader = ctx.loaders.FeedSourceModel
        # page() always queries the DB; filter_by() may return a list cached for 20 s that misses new sources
        for source in await source_loader.page(limit=None, extendedfilter={"feed_id": feed.id}):
            if source.owner_id != new_owner:
                await source_loader.update(
                    entity=types.SimpleNamespace(id=source.id, lastchange=source.lastchange),
                    extraValues={"owner_id": new_owner, "rbacobject_id": new_owner, "changedby_id": admin_id},
                )

        return result

    @classmethod
    async def Delete(cls, ctx, entity):
        # uoishelpers re-primes the row after update under a string key, not the UUID key load() uses; drop the stale copy
        (await cls.getLoader(ctx)).clear(entity.id)
        feed = await cls.EnsureUserIsOwnerForFeed(
            ctx=ctx,
            feed_id=entity.id,
        )
        # the loader does not check lastchange on delete; the API always sends it, internal callers may omit it
        lastchange = getattr(entity, "lastchange", None)
        if lastchange is not None and lastchange != feed.lastchange:
            raise ServiceExceptionWithCode(
                ERROR_MESSAGES[FEED_STALE_LASTCHANGE],
                code=FEED_STALE_LASTCHANGE,
                location="FeedsService.Delete",
            )

        # sources belong to the feed (FK feed_sources.feed_id), so they go with it
        source_loader = ctx.loaders.FeedSourceModel
        # page() always queries the DB; filter_by() may return a list cached for 20 s that misses new sources
        for source in await source_loader.page(limit=None, extendedfilter={"feed_id": feed.id}):
            await source_loader.delete(source.id)

        return await super().Delete(
            ctx=ctx,
            entity=feed,
        )


    @classmethod
    async def ReadPage(
        cls,
        ctx,
        skip=0,
        limit=10,
        where=None,
        orderby=None,
        desc=None,
        extendedfilter=None,
        as_admin=False,
    ):
        user_id = cls._get_user_id(ctx)

        filters = dict(extendedfilter or {})
        if not as_admin:
            filters["owner_id"] = user_id

        return await super().ReadPage(
            ctx=ctx,
            skip=skip,
            limit=limit,
            where=where,
            orderby=orderby,
            desc=desc,
            extendedfilter=filters,
        )
