import strawberry
from src.GraphTypeDefinitions.Domain_Events import Mutation_Domain_Events
from src.GraphTypeDefinitions.Domain_Social import Mutation_Domain_Social


@strawberry.type(description='Root mutation')
class Mutation(Mutation_Domain_Events, Mutation_Domain_Social):
    pass
