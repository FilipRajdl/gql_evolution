import strawberry
from src.GraphTypeDefinitions.Domain_Events import Query_Domain_Events
from src.GraphTypeDefinitions.Domain_Social import Query_Domain_Social


@strawberry.type(description='Root query')
class Query(Query_Domain_Events, Query_Domain_Social):
    pass
