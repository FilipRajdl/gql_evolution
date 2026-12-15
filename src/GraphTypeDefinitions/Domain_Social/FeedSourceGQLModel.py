import datetime
import typing

import strawberry
from uoishelpers.gqlpermissions import OnlyForAuthentized
from uoishelpers.gqlpermissions.LoadDataExtension import LoadDataExtension
from uoishelpers.resolvers import DeleteError, InputModelMixin, InsertError, UpdateError, createInputs2

from src.GraphTypeDefinitions.ApplicationInfo import ApplicationInfo
from src.GraphTypeDefinitions.BaseGQLModel import BaseGQLModel, IDType, Relation

from .utils import admin_read_extensions, is_admin, read_via_service, where_to_dict

FeedGQLModel = typing.Annotated['FeedGQLModel', strawberry.lazy('.FeedGQLModel')]


@createInputs2
class FeedSourceInputFilter:
    id: IDType
    feed_id: IDType
    entity_id: IDType
    entity_type_id: IDType
    owner_id: IDType
    created: datetime.datetime
    lastchange: datetime.datetime


@strawberry.federation.type(
    keys=['id'],
    description=(
        'FeedSource: one entity followed by a feed, e.g. "feed Moje projekty follows Project A". '
        'The feed shows activities of the entity identified by entityId and entityTypeId. '
        'A user can read only sources of feeds they own; a university administrator can read all.'
    ),
)
class FeedSourceGQLModel(BaseGQLModel):
    LoaderName = 'FeedSourceModel'

    feed_id: typing.Optional[IDType] = strawberry.field(
        default=None,
        description='ID of the feed this source belongs to',
        permission_classes=[OnlyForAuthentized],
        directives=[Relation(to='FeedGQLModel')],
    )
    entity_id: typing.Optional[IDType] = strawberry.field(default=None, description='ID of the followed entity (project, grant, ...) from any subgraph', permission_classes=[OnlyForAuthentized])
    entity_type_id: typing.Optional[IDType] = strawberry.field(default=None, description='ID of the type of the followed entity', permission_classes=[OnlyForAuthentized])
    owner_id: typing.Optional[IDType] = strawberry.field(
        default=None,
        description='ID of the user who owns this source setting',
        permission_classes=[OnlyForAuthentized],
        directives=[Relation(to='UserGQLModel')],
    )

    @strawberry.field(description='Feed this source belongs to', permission_classes=[OnlyForAuthentized])
    async def feed(self, info: ApplicationInfo) -> typing.Optional[FeedGQLModel]:
        from .FeedGQLModel import FeedGQLModel as Feed
        feed_id = self.get_db_value('feed_id')
        return None if feed_id is None else await Feed.load_with_loader(info=info, id=feed_id)


async def resolve_feed_source_by_id(info: ApplicationInfo, id: IDType, rbacobject_id: IDType, user_roles: typing.List[dict]) -> typing.Optional[FeedSourceGQLModel]:
    service = info.ServiceCtx.Services.FeedSourceService
    row = await read_via_service(service.ReadById(ctx=info.ServiceCtx, id=id, as_admin=is_admin(user_roles)))
    return FeedSourceGQLModel.from_db(row)


async def resolve_feed_source_page(
    info: ApplicationInfo,
    rbacobject_id: IDType,
    user_roles: typing.List[dict],
    skip: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many sources to skip')] = 0,
    limit: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many sources to return')] = 10,
    orderby: typing.Annotated[typing.Optional[str], strawberry.argument(description='name of the field to order by')] = None,
    where: typing.Annotated[typing.Optional[FeedSourceInputFilter], strawberry.argument(description='filter')] = None,
) -> typing.List[FeedSourceGQLModel]:
    service = info.ServiceCtx.Services.FeedSourceService
    rows = await read_via_service(service.ReadPage(ctx=info.ServiceCtx, skip=skip, limit=limit, orderby=orderby, where=where_to_dict(where), as_admin=is_admin(user_roles)))
    return [FeedSourceGQLModel.from_db(row) for row in rows]


@strawberry.interface(description='FeedSource queries')
class FeedSourceQuery:
    feed_source_by_id: typing.Optional[FeedSourceGQLModel] = strawberry.field(
        description='Get one feed source by its id: own sources for everybody, any source for a university administrator (otherwise a foreign source returns an error)',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_source_by_id,
        extensions=admin_read_extensions(FeedSourceGQLModel),
    )
    feed_source_page: typing.List[FeedSourceGQLModel] = strawberry.field(
        description='Get a page of feed sources: sources of own feeds for everybody, all sources for a university administrator',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_source_page,
        extensions=admin_read_extensions(FeedSourceGQLModel),
    )


@strawberry.input(description='Input for updating a feed source: which entity it follows. Feed and owner cannot be changed; lastchange must be the value you last read.')
class FeedSourceUpdateGQLModel:
    id: IDType = strawberry.field(description='ID of the feed source to update')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the source (optimistic concurrency token)')
    entity_id: typing.Optional[IDType] = strawberry.field(description='ID of the newly followed entity', default=strawberry.UNSET)
    entity_type_id: typing.Optional[IDType] = strawberry.field(description='ID of the type of the newly followed entity', default=strawberry.UNSET)
    changedby_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for adding a source to one of your feeds: which entity the feed should follow. The owner is taken from the feed.')
class FeedSourceInsertGQLModel(InputModelMixin):
    getLoader = FeedSourceGQLModel.getLoader

    id: typing.Optional[IDType] = strawberry.field(description='Client generated id of the new source (optional)', default=None)
    feed_id: IDType = strawberry.field(description='ID of your feed the source is added to')
    entity_id: IDType = strawberry.field(description='ID of the followed entity (project, grant, ...)')
    entity_type_id: IDType = strawberry.field(description='ID of the type of the followed entity')
    createdby_id: strawberry.Private[IDType] = None
    rbacobject_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for removing a source from a feed; lastchange must be the value you last read.')
class FeedSourceDeleteGQLModel:
    id: IDType = strawberry.field(description='ID of the feed source to delete')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the source (optimistic concurrency token)')


@strawberry.interface(description='FeedSource mutations')
class FeedSourceMutation:
    @strawberry.mutation(
        description='Add a source to a feed of the current user. Fails with an error when the feed belongs to someone else.',
        permission_classes=[OnlyForAuthentized],
    )
    async def feed_source_insert(
        self,
        info: ApplicationInfo,
        feed_source: FeedSourceInsertGQLModel,
    ) -> typing.Union[FeedSourceGQLModel, InsertError[FeedSourceGQLModel]]:
        service = info.ServiceCtx.Services.FeedSourceService
        return await service.ExecuteServiceMethod(
            service.Create(ctx=info.ServiceCtx, entity=feed_source),
            Error=service.CreateErrorCallback(
                ErrorClass=InsertError[FeedSourceGQLModel],
                code='f3c85a20-7d1e-4b94-a6f2-1e9d4b07c83e',
                location='feed_source_insert',
                _input=feed_source,
            ),
            OK=FeedSourceGQLModel.from_dataclass,
        )

    # shortcut: ownership is checked in FeedSourceService, no RBAC roles yet; add the RBAC extensions once the teacher confirms the model
    @strawberry.mutation(
        description='Update a feed source of the current user. Fails with an error when the source belongs to someone else or lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            LoadDataExtension[UpdateError, FeedSourceGQLModel](),
        ],
    )
    async def feed_source_update(
        self,
        info: ApplicationInfo,
        feed_source: FeedSourceUpdateGQLModel,
        db_row: typing.Any,
    ) -> typing.Union[FeedSourceGQLModel, UpdateError[FeedSourceGQLModel]]:
        service = info.ServiceCtx.Services.FeedSourceService
        return await service.ExecuteServiceMethod(
            service.Update(ctx=info.ServiceCtx, entity=feed_source),
            Error=service.CreateErrorCallback(
                ErrorClass=UpdateError[FeedSourceGQLModel],
                code='e5a07c38-91d4-4b26-8f3e-6d2b8a1c4f75',
                location='feed_source_update',
                _input=feed_source,
                _entity=FeedSourceGQLModel.from_dataclass(db_row),
            ),
            OK=FeedSourceGQLModel.from_dataclass,
        )

    @strawberry.mutation(
        description='Remove a source from a feed of the current user. Fails with an error when the source belongs to someone else or lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            LoadDataExtension[DeleteError, FeedSourceGQLModel](),
        ],
    )
    async def feed_source_delete(
        self,
        info: ApplicationInfo,
        feed_source: FeedSourceDeleteGQLModel,
        db_row: typing.Any,
    ) -> typing.Optional[DeleteError[FeedSourceGQLModel]]:
        service = info.ServiceCtx.Services.FeedSourceService
        return await service.ExecuteServiceMethod(
            service.Delete(ctx=info.ServiceCtx, entity=feed_source),
            Error=service.CreateErrorCallback(
                ErrorClass=DeleteError[FeedSourceGQLModel],
                code='6d0b3f91-a84c-4e27-9c15-72e8f4a1b5d6',
                location='feed_source_delete',
                _input=feed_source,
                _entity=FeedSourceGQLModel.from_dataclass(db_row),
            ),
            OK=lambda result: None,
        )
