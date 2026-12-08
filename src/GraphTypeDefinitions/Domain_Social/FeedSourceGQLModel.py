import typing

import strawberry
from uoishelpers.gqlpermissions import OnlyForAuthentized
from uoishelpers.resolvers import createInputs2

from src.GraphTypeDefinitions.ApplicationInfo import ApplicationInfo
from src.GraphTypeDefinitions.BaseGQLModel import BaseGQLModel, IDType, Relation

from .utils import read_via_service, where_to_dict

FeedGQLModel = typing.Annotated['FeedGQLModel', strawberry.lazy('.FeedGQLModel')]


@createInputs2
class FeedSourceInputFilter:
    id: IDType
    feed_id: IDType
    entity_id: IDType
    entity_type_id: IDType
    owner_id: IDType


@strawberry.federation.type(
    keys=['id'],
    description=(
        'FeedSource: one entity followed by a feed, e.g. "feed Moje projekty follows Project A". '
        'The feed shows activities of the entity identified by entityId and entityTypeId. '
        'A user can read only sources of feeds they own.'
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


async def resolve_feed_source_by_id(info: ApplicationInfo, id: IDType) -> typing.Optional[FeedSourceGQLModel]:
    service = info.ServiceCtx.Services.FeedSourceService
    row = await read_via_service(service.ReadById(ctx=info.ServiceCtx, id=id))
    return FeedSourceGQLModel.from_db(row)


async def resolve_feed_source_page(
    info: ApplicationInfo,
    skip: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many sources to skip')] = 0,
    limit: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many sources to return')] = 10,
    orderby: typing.Annotated[typing.Optional[str], strawberry.argument(description='name of the field to order by')] = None,
    where: typing.Annotated[typing.Optional[FeedSourceInputFilter], strawberry.argument(description='filter')] = None,
) -> typing.List[FeedSourceGQLModel]:
    service = info.ServiceCtx.Services.FeedSourceService
    rows = await read_via_service(service.ReadPage(ctx=info.ServiceCtx, skip=skip, limit=limit, orderby=orderby, where=where_to_dict(where)))
    return [FeedSourceGQLModel.from_db(row) for row in rows]


@strawberry.interface(description='FeedSource queries')
class FeedSourceQuery:
    feed_source_by_id: typing.Optional[FeedSourceGQLModel] = strawberry.field(
        description='Get one feed source of the current user by its id (a foreign source returns an error)',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_source_by_id,
    )
    feed_source_page: typing.List[FeedSourceGQLModel] = strawberry.field(
        description='Get a page of feed sources that belong to feeds of the current user',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_source_page,
    )
