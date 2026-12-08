import typing

import strawberry
from uoishelpers.gqlpermissions import OnlyForAuthentized
from uoishelpers.resolvers import VectorResolver, createInputs2

from src.GraphTypeDefinitions.ApplicationInfo import ApplicationInfo
from src.GraphTypeDefinitions.BaseGQLModel import BaseGQLModel, IDType, Relation

from .utils import read_via_service, where_to_dict


@createInputs2
class FeedTypeInputFilter:
    id: IDType
    name: str
    name_en: str
    parent_id: IDType


@strawberry.federation.type(
    keys=['id'],
    description=(
        'FeedType: catalog of feed types organised as a tree (e.g. "Pracovní feedy" -> "Projektové feedy"). '
        'Shared by all users.'
    ),
)
class FeedTypeGQLModel(BaseGQLModel):
    LoaderName = 'FeedsTypeModel'

    name: typing.Optional[str] = strawberry.field(default=None, description='Czech name of the feed type', permission_classes=[OnlyForAuthentized])
    name_en: typing.Optional[str] = strawberry.field(default=None, description='English name of the feed type', permission_classes=[OnlyForAuthentized])
    parent_id: typing.Optional[IDType] = strawberry.field(
        default=None,
        description='ID of the parent feed type (null for a root type)',
        permission_classes=[OnlyForAuthentized],
        directives=[Relation(to='FeedTypeGQLModel')],
    )

    @strawberry.field(description='Parent feed type in the tree', permission_classes=[OnlyForAuthentized])
    async def parent(self, info: ApplicationInfo) -> typing.Optional['FeedTypeGQLModel']:
        parent_id = self.get_db_value('parent_id')
        return None if parent_id is None else await FeedTypeGQLModel.load_with_loader(info=info, id=parent_id)

    children: typing.List['FeedTypeGQLModel'] = strawberry.field(
        description='Direct child feed types in the tree',
        permission_classes=[OnlyForAuthentized],
        resolver=VectorResolver['FeedTypeGQLModel'](fkey_field_name='parent_id', whereType=FeedTypeInputFilter),
    )


async def resolve_feed_type_by_id(info: ApplicationInfo, id: IDType) -> typing.Optional[FeedTypeGQLModel]:
    service = info.ServiceCtx.Services.FeedsTypeService
    row = await read_via_service(service.ReadById(ctx=info.ServiceCtx, id=id))
    return FeedTypeGQLModel.from_db(row)


async def resolve_feed_type_page(
    info: ApplicationInfo,
    skip: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many types to skip')] = 0,
    limit: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many types to return')] = 10,
    orderby: typing.Annotated[typing.Optional[str], strawberry.argument(description='name of the field to order by')] = None,
    where: typing.Annotated[typing.Optional[FeedTypeInputFilter], strawberry.argument(description='filter')] = None,
) -> typing.List[FeedTypeGQLModel]:
    service = info.ServiceCtx.Services.FeedsTypeService
    rows = await read_via_service(service.ReadPage(ctx=info.ServiceCtx, skip=skip, limit=limit, orderby=orderby, where=where_to_dict(where)))
    return [FeedTypeGQLModel.from_db(row) for row in rows]


@strawberry.interface(description='FeedType queries')
class FeedTypeQuery:
    feed_type_by_id: typing.Optional[FeedTypeGQLModel] = strawberry.field(
        description='Get one feed type by its id',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_type_by_id,
    )
    feed_type_page: typing.List[FeedTypeGQLModel] = strawberry.field(
        description='Get a page of feed types',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_type_page,
    )
