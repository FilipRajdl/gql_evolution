import datetime
import typing

import strawberry
from uoishelpers.gqlpermissions import OnlyForAuthentized
from uoishelpers.gqlpermissions.LoadDataExtension import LoadDataExtension
from uoishelpers.gqlpermissions.UserAccessControlExtension import UserAccessControlExtension
from uoishelpers.gqlpermissions.UserRoleProviderExtension import UserRoleProviderExtension
from uoishelpers.resolvers import DeleteError, InputModelMixin, InsertError, UpdateError, VectorResolver, createInputs2

from src.GraphTypeDefinitions.ApplicationInfo import ApplicationInfo
from src.GraphTypeDefinitions.BaseGQLModel import BaseGQLModel, IDType, Relation

from src.ServiceDefinitions.Domain_Social.rbac import ADMIN_ROLES

from .utils import UniversityRbacProviderExtension, read_via_service, where_to_dict


@createInputs2
class FeedTypeInputFilter:
    id: IDType
    name: str
    name_en: str
    parent_id: IDType
    created: datetime.datetime
    lastchange: datetime.datetime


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


@strawberry.input(description='Input for creating a feed type in the shared catalog (administrators only). Leave parentId empty for a root type.')
class FeedTypeInsertGQLModel(InputModelMixin):
    getLoader = FeedTypeGQLModel.getLoader

    id: typing.Optional[IDType] = strawberry.field(description='Client generated id of the new type (optional)', default=None)
    name: typing.Optional[str] = strawberry.field(description='Czech name of the feed type', default=None)
    name_en: typing.Optional[str] = strawberry.field(description='English name of the feed type', default=None)
    parent_id: typing.Optional[IDType] = strawberry.field(description='ID of the parent feed type (null for a root type)', default=None)
    createdby_id: strawberry.Private[IDType] = None
    rbacobject_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for renaming a feed type (administrators only). Fields left out are not changed; the position in the tree cannot be changed.')
class FeedTypeUpdateGQLModel:
    id: IDType = strawberry.field(description='ID of the feed type to update')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the type (optimistic concurrency token)')
    name: typing.Optional[str] = strawberry.field(description='New Czech name', default=strawberry.UNSET)
    name_en: typing.Optional[str] = strawberry.field(description='New English name', default=strawberry.UNSET)
    changedby_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for deleting a feed type without child types (administrators only); lastchange must be the value you last read.')
class FeedTypeDeleteGQLModel:
    id: IDType = strawberry.field(description='ID of the feed type to delete')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the type (optimistic concurrency token)')


@strawberry.interface(description='FeedType mutations: the shared catalog is managed by administrators of the university')
class FeedTypeMutation:
    @strawberry.mutation(
        description='Create a feed type. Requires the role "administrátor" on the university.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            UserAccessControlExtension[InsertError, FeedTypeGQLModel](roles=ADMIN_ROLES),
            UserRoleProviderExtension[InsertError, FeedTypeGQLModel](),
            UniversityRbacProviderExtension[InsertError, FeedTypeGQLModel](),
        ],
    )
    async def feed_type_insert(
        self,
        info: ApplicationInfo,
        feed_type: FeedTypeInsertGQLModel,
        rbacobject_id: IDType,
        user_roles: typing.List[dict],
    ) -> typing.Union[FeedTypeGQLModel, InsertError[FeedTypeGQLModel]]:
        feed_type.rbacobject_id = rbacobject_id
        service = info.ServiceCtx.Services.FeedsTypeService
        return await service.ExecuteServiceMethod(
            service.Create(ctx=info.ServiceCtx, entity=feed_type),
            Error=service.CreateErrorCallback(
                ErrorClass=InsertError[FeedTypeGQLModel],
                code='d09343f1-93c9-4e67-b758-a531c4a9f734',
                location='feed_type_insert',
                _input=feed_type,
            ),
            OK=FeedTypeGQLModel.from_dataclass,
        )

    @strawberry.mutation(
        description='Rename a feed type. Requires the role "administrátor" on the university; fails when lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            UserAccessControlExtension[UpdateError, FeedTypeGQLModel](roles=ADMIN_ROLES),
            UserRoleProviderExtension[UpdateError, FeedTypeGQLModel](),
            UniversityRbacProviderExtension[UpdateError, FeedTypeGQLModel](),
            LoadDataExtension[UpdateError, FeedTypeGQLModel](),
        ],
    )
    async def feed_type_update(
        self,
        info: ApplicationInfo,
        feed_type: FeedTypeUpdateGQLModel,
        db_row: typing.Any,
        rbacobject_id: IDType,
        user_roles: typing.List[dict],
    ) -> typing.Union[FeedTypeGQLModel, UpdateError[FeedTypeGQLModel]]:
        service = info.ServiceCtx.Services.FeedsTypeService
        return await service.ExecuteServiceMethod(
            service.Update(ctx=info.ServiceCtx, entity=feed_type),
            Error=service.CreateErrorCallback(
                ErrorClass=UpdateError[FeedTypeGQLModel],
                code='37316707-a6c1-4a17-ab1b-2c3ebca2814a',
                location='feed_type_update',
                _input=feed_type,
                _entity=FeedTypeGQLModel.from_dataclass(db_row),
            ),
            OK=FeedTypeGQLModel.from_dataclass,
        )

    @strawberry.mutation(
        description='Delete a feed type that has no child types. Requires the role "administrátor" on the university; fails when lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            UserAccessControlExtension[DeleteError, FeedTypeGQLModel](roles=ADMIN_ROLES),
            UserRoleProviderExtension[DeleteError, FeedTypeGQLModel](),
            UniversityRbacProviderExtension[DeleteError, FeedTypeGQLModel](),
            LoadDataExtension[DeleteError, FeedTypeGQLModel](),
        ],
    )
    async def feed_type_delete(
        self,
        info: ApplicationInfo,
        feed_type: FeedTypeDeleteGQLModel,
        db_row: typing.Any,
        rbacobject_id: IDType,
        user_roles: typing.List[dict],
    ) -> typing.Optional[DeleteError[FeedTypeGQLModel]]:
        service = info.ServiceCtx.Services.FeedsTypeService
        return await service.ExecuteServiceMethod(
            service.Delete(ctx=info.ServiceCtx, entity=feed_type),
            Error=service.CreateErrorCallback(
                ErrorClass=DeleteError[FeedTypeGQLModel],
                code='9a5ee4a5-84c3-45a9-a0ee-c2d5f6c60e94',
                location='feed_type_delete',
                _input=feed_type,
                _entity=FeedTypeGQLModel.from_dataclass(db_row),
            ),
            OK=lambda result: None,
        )
