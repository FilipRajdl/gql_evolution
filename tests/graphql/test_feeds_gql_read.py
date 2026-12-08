"""
GraphQL read tests for the Feeds domain (feed, feedSource, feedType queries).

Self-contained: each test gets its own temporary SQLite database, so no
PostgreSQL is needed and nothing is written to a shared database.
"""

import uuid

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from src.DBDefinitions import BaseDBModel, FeedSourceModel, FeedsModel, FeedsTypeModel
from src.GraphTypeDefinitions.GraphQLContext import GraphQLContext
from src.ServiceDefinitions.Domain_Social.errors import FEED_NOT_OWNER
from tests.support.explicit_schema import create_explicit_test_schema
from tests.support.fake_permissions_extension import FakeRolePermissionSchemaExtension
from tests.support.fake_whoami_extension import FakeWhoAmIExtension

ME = uuid.uuid4()
OTHER = uuid.uuid4()
MY_FEED = uuid.uuid4()
OTHER_FEED = uuid.uuid4()
MY_SOURCE = uuid.uuid4()
OTHER_SOURCE = uuid.uuid4()
PARENT_TYPE = uuid.uuid4()
CHILD_TYPE = uuid.uuid4()


@pytest_asyncio.fixture
async def execute(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'feeds.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(BaseDBModel.metadata.create_all)
    session_maker = async_sessionmaker(engine, expire_on_commit=False)

    async with session_maker() as session:
        session.add_all([
            FeedsModel(id=MY_FEED, name="Moje projekty", color="#3498db", owner_id=ME),
            FeedsModel(id=OTHER_FEED, name="Cizi feed", owner_id=OTHER),
            FeedSourceModel(id=MY_SOURCE, feed_id=MY_FEED, entity_id=uuid.uuid4(), entity_type_id=uuid.uuid4(), owner_id=ME),
            FeedSourceModel(id=OTHER_SOURCE, feed_id=OTHER_FEED, entity_id=uuid.uuid4(), entity_type_id=uuid.uuid4(), owner_id=OTHER),
            FeedsTypeModel(id=PARENT_TYPE, name="Pracovni feedy", name_en="Work feeds"),
            FeedsTypeModel(id=CHILD_TYPE, name="Projektove feedy", parent_id=PARENT_TYPE),
        ])
        await session.commit()

    schema = create_explicit_test_schema()
    user = {"id": str(ME), "roles": []}
    FakeWhoAmIExtension.set_user(user)
    FakeRolePermissionSchemaExtension.reset()

    async def run(query, variables=None):
        context = GraphQLContext(session_maker_factory=lambda: session_maker)
        context["user"] = user
        return await schema.execute(query, variable_values=variables or {}, context_value=context)

    yield run

    FakeWhoAmIExtension.reset()
    await engine.dispose()


@pytest.mark.asyncio
async def test_feed_page_returns_only_own_feeds_with_sources(execute):
    result = await execute("""
        { feedPage(limit: 100) { id name color ownerId owner { id } sources { id feedId } } }
    """)
    assert result.errors is None
    feeds = result.data["feedPage"]
    assert [f["id"] for f in feeds] == [str(MY_FEED)]
    assert feeds[0]["name"] == "Moje projekty"
    assert feeds[0]["owner"] == {"id": str(ME)}
    assert feeds[0]["sources"] == [{"id": str(MY_SOURCE), "feedId": str(MY_FEED)}]


@pytest.mark.asyncio
async def test_feed_page_filter(execute):
    result = await execute("""
        { feedPage(where: {name: {_eq: "neexistuje"}}) { id } }
    """)
    assert result.errors is None
    assert result.data["feedPage"] == []


@pytest.mark.asyncio
async def test_feed_by_id_own_and_foreign(execute):
    query = "query($id: UUID!) { feedById(id: $id) { id name } }"

    own = await execute(query, {"id": str(MY_FEED)})
    assert own.errors is None
    assert own.data["feedById"]["name"] == "Moje projekty"

    foreign = await execute(query, {"id": str(OTHER_FEED)})
    assert foreign.data["feedById"] is None
    assert foreign.errors[0].extensions["code"] == FEED_NOT_OWNER


@pytest.mark.asyncio
async def test_feed_source_page_and_feed(execute):
    result = await execute("""
        { feedSourcePage(limit: 100) { id feed { id name } } }
    """)
    assert result.errors is None
    assert result.data["feedSourcePage"] == [
        {"id": str(MY_SOURCE), "feed": {"id": str(MY_FEED), "name": "Moje projekty"}}
    ]


@pytest.mark.asyncio
async def test_feed_source_by_id_foreign_is_error(execute):
    result = await execute(
        "query($id: UUID!) { feedSourceById(id: $id) { id } }",
        {"id": str(OTHER_SOURCE)},
    )
    assert result.data["feedSourceById"] is None
    assert result.errors[0].extensions["code"] is not None


@pytest.mark.asyncio
async def test_feed_type_tree(execute):
    result = await execute(
        "query($id: UUID!) { feedTypeById(id: $id) { name nameEn parent { id } children { id name parent { name } } } }",
        {"id": str(PARENT_TYPE)},
    )
    assert result.errors is None
    parent = result.data["feedTypeById"]
    assert parent["name"] == "Pracovni feedy"
    assert parent["parent"] is None
    assert parent["children"] == [{"id": str(CHILD_TYPE), "name": "Projektove feedy", "parent": {"name": "Pracovni feedy"}}]

    page = await execute("{ feedTypePage(limit: 100) { id } }")
    assert page.errors is None
    assert {t["id"] for t in page.data["feedTypePage"]} == {str(PARENT_TYPE), str(CHILD_TYPE)}
