import typing
import uuid

import strawberry
from graphql import GraphQLError
from uoishelpers.gqlpermissions.RbacProviderExtension import RbacProviderExtension

from src.ServiceDefinitions.BaseService import ServiceExceptionWithCode
from src.ServiceDefinitions.Domain_Social.rbac import ADMIN_ROLES, UNIVERSITY_RBACOBJECT_ID


async def read_via_service(coroutine: typing.Awaitable[typing.Any]) -> typing.Any:
    """Await a service read; a service error becomes a GraphQL error carrying its UUID code."""
    try:
        return await coroutine
    except ServiceExceptionWithCode as e:
        raise GraphQLError(str(e), extensions={"code": e.code, "location": e.location}) from e


def where_to_dict(where) -> typing.Optional[dict]:
    """Convert a createInputs2 filter input into the dict the loaders expect."""
    return None if where is None else strawberry.asdict(where)


class UniversityRbacProviderExtension(RbacProviderExtension):
    """RbacProviderExtension that always rules by the "Univerzita" RBAC object.

    Used where the row itself cannot say who may act: inserting into the shared feed type
    catalog (no row yet) and administrator operations on any user's feed.
    """

    async def provide_rbac_object_id(self, source, info, *args, **kwargs):
        return uuid.UUID(UNIVERSITY_RBACOBJECT_ID)


def is_admin(user_roles) -> bool:
    """True when the user's roles on the university (from UserRoleProviderExtension) include an administrator role."""
    return any((role.get("roletype") or {}).get("name") in ADMIN_ROLES for role in user_roles or [])


def admin_read_extensions(GQLModel):
    """Extensions that give a read resolver the user's roles on the university (as user_roles); nobody is refused here."""
    from uoishelpers.gqlpermissions.UserRoleProviderExtension import UserRoleProviderExtension
    from uoishelpers.resolvers import UpdateError
    # UpdateError only types the extensions' internal error path (missing rbacobject), which the constant rbacobject never hits
    return [
        UserRoleProviderExtension[UpdateError, GQLModel](),
        UniversityRbacProviderExtension[UpdateError, GQLModel](),
    ]
