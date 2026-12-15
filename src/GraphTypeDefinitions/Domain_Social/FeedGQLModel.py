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

from .utils import UniversityRbacProviderExtension, admin_read_extensions, is_admin, read_via_service, where_to_dict

FeedSourceGQLModel = typing.Annotated['FeedSourceGQLModel', strawberry.lazy('.FeedSourceGQLModel')]
FeedSourceInputFilter = typing.Annotated['FeedSourceInputFilter', strawberry.lazy('.FeedSourceGQLModel')]
UserGQLModel = typing.Annotated['UserGQLModel', strawberry.lazy('src.GraphTypeDefinitions.Domain_UG.UserGQLModel')]


@createInputs2
class FeedInputFilter:
    id: IDType
    name: str
    description: str
    color: str
    owner_id: IDType
    created: datetime.datetime
    lastchange: datetime.datetime


@strawberry.federation.type(
    keys=['id'],
    description=(
        'Feed: a named, user-owned overview of activities in the information system '
        '(e.g. "Moje projekty", "Grantové výzvy"). Which entities it follows is defined by its sources. '
        'A user can read only feeds they own; a university administrator can read all feeds.'
    ),
)
class FeedGQLModel(BaseGQLModel):
    LoaderName = 'FeedsModel'

    name: typing.Optional[str] = strawberry.field(default=None, description='Name of the feed shown to the user', permission_classes=[OnlyForAuthentized])
    description: typing.Optional[str] = strawberry.field(default=None, description='What the feed is about', permission_classes=[OnlyForAuthentized])
    color: typing.Optional[str] = strawberry.field(default=None, description='Color used when displaying the feed, e.g. "#3498db"', permission_classes=[OnlyForAuthentized])
    owner_id: typing.Optional[IDType] = strawberry.field(
        default=None,
        description='ID of the user who owns the feed',
        permission_classes=[OnlyForAuthentized],
        directives=[Relation(to='UserGQLModel')],
    )

    @strawberry.field(description='User who owns the feed (federated entity from gql_ug)', permission_classes=[OnlyForAuthentized])
    def owner(self) -> typing.Optional[UserGQLModel]:
        from src.GraphTypeDefinitions.Domain_UG.UserGQLModel import UserGQLModel as User
        owner_id = self.get_db_value('owner_id')
        return None if owner_id is None else User(id=owner_id)

    sources: typing.List[FeedSourceGQLModel] = strawberry.field(
        description='Sources of the feed: the entities (projects, grants, ...) whose activities the feed shows',
        permission_classes=[OnlyForAuthentized],
        resolver=VectorResolver[FeedSourceGQLModel](fkey_field_name='feed_id', whereType=FeedSourceInputFilter),
    )


async def resolve_feed_by_id(info: ApplicationInfo, id: IDType, rbacobject_id: IDType, user_roles: typing.List[dict]) -> typing.Optional[FeedGQLModel]:
    service = info.ServiceCtx.Services.FeedsService
    row = await read_via_service(service.ReadById(ctx=info.ServiceCtx, id=id, as_admin=is_admin(user_roles)))
    return FeedGQLModel.from_db(row)


async def resolve_feed_page(
    info: ApplicationInfo,
    rbacobject_id: IDType,
    user_roles: typing.List[dict],
    skip: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many feeds to skip')] = 0,
    limit: typing.Annotated[typing.Optional[int], strawberry.argument(description='how many feeds to return')] = 10,
    orderby: typing.Annotated[typing.Optional[str], strawberry.argument(description='name of the field to order by')] = None,
    where: typing.Annotated[typing.Optional[FeedInputFilter], strawberry.argument(description='filter')] = None,
) -> typing.List[FeedGQLModel]:
    service = info.ServiceCtx.Services.FeedsService
    rows = await read_via_service(service.ReadPage(ctx=info.ServiceCtx, skip=skip, limit=limit, orderby=orderby, where=where_to_dict(where), as_admin=is_admin(user_roles)))
    return [FeedGQLModel.from_db(row) for row in rows]


@strawberry.interface(description='Feed queries')
class FeedQuery:
    feed_by_id: typing.Optional[FeedGQLModel] = strawberry.field(
        description='Get one feed by its id: own feeds for everybody, any feed for a university administrator (otherwise a foreign feed returns an error)',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_by_id,
        extensions=admin_read_extensions(FeedGQLModel),
    )
    feed_page: typing.List[FeedGQLModel] = strawberry.field(
        description='Get a page of feeds: own feeds for everybody, all feeds for a university administrator',
        permission_classes=[OnlyForAuthentized],
        resolver=resolve_feed_page,
        extensions=admin_read_extensions(FeedGQLModel),
    )


@strawberry.input(description='Input for updating a feed. Fields left out are not changed; lastchange must be the value you last read.')
class FeedUpdateGQLModel:
    id: IDType = strawberry.field(description='ID of the feed to update')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the feed (optimistic concurrency token)')
    name: typing.Optional[str] = strawberry.field(description='New name of the feed', default=strawberry.UNSET)
    description: typing.Optional[str] = strawberry.field(description='New description of the feed', default=strawberry.UNSET)
    color: typing.Optional[str] = strawberry.field(description='New color of the feed, e.g. "#3498db"', default=strawberry.UNSET)
    changedby_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for creating a feed. The owner is always the current user.')
class FeedInsertGQLModel(InputModelMixin):
    getLoader = FeedGQLModel.getLoader

    id: typing.Optional[IDType] = strawberry.field(description='Client generated id of the new feed (optional)', default=None)
    name: typing.Optional[str] = strawberry.field(description='Name of the feed', default=None)
    description: typing.Optional[str] = strawberry.field(description='What the feed is about', default=None)
    color: typing.Optional[str] = strawberry.field(description='Color of the feed, e.g. "#3498db"', default=None)
    createdby_id: strawberry.Private[IDType] = None
    rbacobject_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for an administrator update of any feed. Fields left out are not changed; changing ownerId moves the feed with its sources to another user.')
class FeedAdminUpdateGQLModel:
    id: IDType = strawberry.field(description='ID of the feed to update')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the feed (optimistic concurrency token)')
    name: typing.Optional[str] = strawberry.field(description='New name of the feed', default=strawberry.UNSET)
    description: typing.Optional[str] = strawberry.field(description='New description of the feed', default=strawberry.UNSET)
    color: typing.Optional[str] = strawberry.field(description='New color of the feed, e.g. "#3498db"', default=strawberry.UNSET)
    owner_id: typing.Optional[IDType] = strawberry.field(description='ID of the user who becomes the new owner', default=strawberry.UNSET)
    changedby_id: strawberry.Private[IDType] = None


@strawberry.input(description='Input for deleting a feed (its sources are deleted too); lastchange must be the value you last read.')
class FeedDeleteGQLModel:
    id: IDType = strawberry.field(description='ID of the feed to delete')
    lastchange: datetime.datetime = strawberry.field(description='lastchange read together with the feed (optimistic concurrency token)')


@strawberry.interface(description='Feed mutations')
class FeedMutation:
    @strawberry.mutation(
        description='Create a new feed owned by the current user.',
        permission_classes=[OnlyForAuthentized],
    )
    async def feed_insert(
        self,
        info: ApplicationInfo,
        feed: FeedInsertGQLModel,
    ) -> typing.Union[FeedGQLModel, InsertError[FeedGQLModel]]:
        service = info.ServiceCtx.Services.FeedsService
        return await service.ExecuteServiceMethod(
            service.Create(ctx=info.ServiceCtx, entity=feed),
            Error=service.CreateErrorCallback(
                ErrorClass=InsertError[FeedGQLModel],
                code='2c7b9e14-5f08-4a63-b1d9-e8a43f60c25d',
                location='feed_insert',
                _input=feed,
            ),
            OK=FeedGQLModel.from_dataclass,
        )

    # shortcut: ownership is checked in FeedsService, no RBAC roles yet; add the RBAC extensions once the teacher confirms the model
    @strawberry.mutation(
        description='Update a feed of the current user. Fails with an error when the feed belongs to someone else or lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            LoadDataExtension[UpdateError, FeedGQLModel](),
        ],
    )
    async def feed_update(
        self,
        info: ApplicationInfo,
        feed: FeedUpdateGQLModel,
        db_row: typing.Any,
    ) -> typing.Union[FeedGQLModel, UpdateError[FeedGQLModel]]:
        service = info.ServiceCtx.Services.FeedsService
        return await service.ExecuteServiceMethod(
            service.Update(ctx=info.ServiceCtx, entity=feed),
            Error=service.CreateErrorCallback(
                ErrorClass=UpdateError[FeedGQLModel],
                code='8f2d4c61-0b7a-4e93-a5d8-c41e7f2b9063',
                location='feed_update',
                _input=feed,
                _entity=FeedGQLModel.from_dataclass(db_row),
            ),
            OK=FeedGQLModel.from_dataclass,
        )

    @strawberry.mutation(
        description='Administrator update of any user\'s feed, including a change of owner. Requires the role "administrátor" on the university; fails when lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            UserAccessControlExtension[UpdateError, FeedGQLModel](roles=ADMIN_ROLES),
            UserRoleProviderExtension[UpdateError, FeedGQLModel](),
            UniversityRbacProviderExtension[UpdateError, FeedGQLModel](),
            LoadDataExtension[UpdateError, FeedGQLModel](),
        ],
    )
    async def feed_admin_update(
        self,
        info: ApplicationInfo,
        feed: FeedAdminUpdateGQLModel,
        db_row: typing.Any,
        rbacobject_id: IDType,
        user_roles: typing.List[dict],
    ) -> typing.Union[FeedGQLModel, UpdateError[FeedGQLModel]]:
        service = info.ServiceCtx.Services.FeedsService
        return await service.ExecuteServiceMethod(
            service.UpdateByAdmin(ctx=info.ServiceCtx, entity=feed),
            Error=service.CreateErrorCallback(
                ErrorClass=UpdateError[FeedGQLModel],
                code='20e35d6c-99e8-40c9-853c-6ed54b6987d1',
                location='feed_admin_update',
                _input=feed,
                _entity=FeedGQLModel.from_dataclass(db_row),
            ),
            OK=FeedGQLModel.from_dataclass,
        )

    @strawberry.mutation(
        description='Delete a feed of the current user together with its sources. Fails with an error when the feed belongs to someone else or lastchange is outdated.',
        permission_classes=[OnlyForAuthentized],
        extensions=[
            LoadDataExtension[DeleteError, FeedGQLModel](),
        ],
    )
    async def feed_delete(
        self,
        info: ApplicationInfo,
        feed: FeedDeleteGQLModel,
        db_row: typing.Any,
    ) -> typing.Optional[DeleteError[FeedGQLModel]]:
        service = info.ServiceCtx.Services.FeedsService
        return await service.ExecuteServiceMethod(
            service.Delete(ctx=info.ServiceCtx, entity=feed),
            Error=service.CreateErrorCallback(
                ErrorClass=DeleteError[FeedGQLModel],
                code='9a4e1d73-c62b-4f80-8e57-3b0f2d9c6a14',
                location='feed_delete',
                _input=feed,
                _entity=FeedGQLModel.from_dataclass(db_row),
            ),
            OK=lambda result: None,
        )
