import typing

import strawberry
from graphql import GraphQLError

from src.ServiceDefinitions.BaseService import ServiceExceptionWithCode


async def read_via_service(coroutine: typing.Awaitable[typing.Any]) -> typing.Any:
    """Await a service read; a service error becomes a GraphQL error carrying its UUID code."""
    try:
        return await coroutine
    except ServiceExceptionWithCode as e:
        raise GraphQLError(str(e), extensions={"code": e.code, "location": e.location}) from e


def where_to_dict(where) -> typing.Optional[dict]:
    """Convert a createInputs2 filter input into the dict the loaders expect."""
    return None if where is None else strawberry.asdict(where)
