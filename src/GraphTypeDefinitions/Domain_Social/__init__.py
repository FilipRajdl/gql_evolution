import strawberry

from .FeedGQLModel import FeedGQLModel, FeedInputFilter, FeedQuery
from .FeedSourceGQLModel import FeedSourceGQLModel, FeedSourceInputFilter, FeedSourceQuery
from .FeedTypeGQLModel import FeedTypeGQLModel, FeedTypeInputFilter, FeedTypeQuery


@strawberry.interface(description='Social domain queries')
class Query_Domain_Social(FeedQuery, FeedSourceQuery, FeedTypeQuery):
    pass


__all__ = [
    'FeedGQLModel', 'FeedInputFilter',
    'FeedSourceGQLModel', 'FeedSourceInputFilter',
    'FeedTypeGQLModel', 'FeedTypeInputFilter',
    'Query_Domain_Social',
]
