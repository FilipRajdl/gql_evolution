import strawberry

from .FeedGQLModel import FeedGQLModel, FeedInputFilter, FeedMutation, FeedQuery
from .FeedSourceGQLModel import FeedSourceGQLModel, FeedSourceInputFilter, FeedSourceMutation, FeedSourceQuery
from .FeedTypeGQLModel import FeedTypeGQLModel, FeedTypeInputFilter, FeedTypeMutation, FeedTypeQuery


@strawberry.interface(description='Social domain queries')
class Query_Domain_Social(FeedQuery, FeedSourceQuery, FeedTypeQuery):
    pass


@strawberry.interface(description='Social domain mutations')
class Mutation_Domain_Social(FeedMutation, FeedSourceMutation, FeedTypeMutation):
    pass


__all__ = [
    'FeedGQLModel', 'FeedInputFilter',
    'FeedSourceGQLModel', 'FeedSourceInputFilter',
    'FeedTypeGQLModel', 'FeedTypeInputFilter',
    'Query_Domain_Social', 'Mutation_Domain_Social',
]
