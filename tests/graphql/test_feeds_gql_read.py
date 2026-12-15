"""
GraphQL read tests for the Feeds domain (feed, feedSource, feedType queries).

Self-contained: each test gets its own temporary SQLite database, so no
PostgreSQL is needed and nothing is written to a shared database.
"""

import uuid

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from uoishelpers.dataloaders.IDLoader import GLOBAL_ENTITY_CACHE

from src.DBDefinitions import BaseDBModel, FeedSourceModel, FeedsModel, FeedsTypeModel
from src.GraphTypeDefinitions.GraphQLContext import GraphQLContext
from src.ServiceDefinitions.Domain_Social.errors import (
    FEED_NOT_OWNER,
    FEED_SOURCE_NOT_OWNER,
    FEED_SOURCE_STALE_LASTCHANGE,
    FEED_STALE_LASTCHANGE,
    FEED_TYPE_HAS_CHILDREN,
    FEED_TYPE_PARENT_NOT_FOUND,
    FEED_TYPE_STALE_LASTCHANGE,
)
from src.ServiceDefinitions.Domain_Social.rbac import UNIVERSITY_RBACOBJECT_ID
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
    # every test has its own DB but the same ids; the process-wide 20 s entity cache would leak rows between tests
    GLOBAL_ENTITY_CACHE._data.clear()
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
    FakeRolePermissionSchemaExtension.reset()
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


FEED_UPDATE = """
mutation($feed: FeedUpdateGQLModel!) {
  feedUpdate(feed: $feed) {
    __typename
    ... on FeedGQLModel { id name color lastchange }
    ... on FeedGQLModelUpdateError { msg code location }
  }
}
"""
READ_FEED = "query($id: UUID!) { feedById(id: $id) { id name color lastchange } }"


@pytest.mark.asyncio
async def test_feed_update_own_feed(execute):
    before = (await execute(READ_FEED, {"id": str(MY_FEED)})).data["feedById"]

    result = await execute(FEED_UPDATE, {"feed": {"id": str(MY_FEED), "lastchange": before["lastchange"], "name": "Prejmenovany"}})
    assert result.errors is None
    updated = result.data["feedUpdate"]
    assert updated["__typename"] == "FeedGQLModel"
    assert updated["name"] == "Prejmenovany"
    assert updated["color"] == "#3498db"  # not sent -> unchanged
    assert updated["lastchange"] != before["lastchange"]

    after = (await execute(READ_FEED, {"id": str(MY_FEED)})).data["feedById"]
    assert after["name"] == "Prejmenovany"


@pytest.mark.asyncio
async def test_feed_update_stale_lastchange_is_error(execute):
    before = (await execute(READ_FEED, {"id": str(MY_FEED)})).data["feedById"]
    first = await execute(FEED_UPDATE, {"feed": {"id": str(MY_FEED), "lastchange": before["lastchange"], "name": "Prvni"}})
    assert first.data["feedUpdate"]["__typename"] == "FeedGQLModel"

    second = await execute(FEED_UPDATE, {"feed": {"id": str(MY_FEED), "lastchange": before["lastchange"], "name": "Druha"}})
    assert second.errors is None
    error = second.data["feedUpdate"]
    assert error["__typename"] == "FeedGQLModelUpdateError"
    assert error["code"] == FEED_STALE_LASTCHANGE

    after = (await execute(READ_FEED, {"id": str(MY_FEED)})).data["feedById"]
    assert after["name"] == "Prvni"


@pytest.mark.asyncio
async def test_feed_update_foreign_feed_is_error(execute):
    result = await execute(FEED_UPDATE, {"feed": {"id": str(OTHER_FEED), "lastchange": "2020-01-01T00:00:00", "name": "Ukradeny"}})
    assert result.errors is None
    error = result.data["feedUpdate"]
    assert error["__typename"] == "FeedGQLModelUpdateError"
    assert error["code"] == FEED_NOT_OWNER


SOURCE_UPDATE = """
mutation($source: FeedSourceUpdateGQLModel!) {
  feedSourceUpdate(feedSource: $source) {
    __typename
    ... on FeedSourceGQLModel { id entityId entityTypeId feedId ownerId lastchange }
    ... on FeedSourceGQLModelUpdateError { msg code location }
  }
}
"""
READ_SOURCE = "query($id: UUID!) { feedSourceById(id: $id) { id entityId entityTypeId lastchange } }"


@pytest.mark.asyncio
async def test_feed_source_update_own_source(execute):
    before = (await execute(READ_SOURCE, {"id": str(MY_SOURCE)})).data["feedSourceById"]
    new_entity = str(uuid.uuid4())

    result = await execute(SOURCE_UPDATE, {"source": {"id": str(MY_SOURCE), "lastchange": before["lastchange"], "entityId": new_entity}})
    assert result.errors is None
    updated = result.data["feedSourceUpdate"]
    assert updated["__typename"] == "FeedSourceGQLModel"
    assert updated["entityId"] == new_entity
    assert updated["entityTypeId"] == before["entityTypeId"]  # not sent -> unchanged
    assert updated["feedId"] == str(MY_FEED)
    assert updated["ownerId"] == str(ME)

    stale = await execute(SOURCE_UPDATE, {"source": {"id": str(MY_SOURCE), "lastchange": before["lastchange"], "entityId": str(uuid.uuid4())}})
    assert stale.data["feedSourceUpdate"]["__typename"] == "FeedSourceGQLModelUpdateError"
    assert stale.data["feedSourceUpdate"]["code"] == FEED_SOURCE_STALE_LASTCHANGE

    after = (await execute(READ_SOURCE, {"id": str(MY_SOURCE)})).data["feedSourceById"]
    assert after["entityId"] == new_entity


@pytest.mark.asyncio
async def test_feed_source_update_foreign_source_is_error(execute):
    result = await execute(SOURCE_UPDATE, {"source": {"id": str(OTHER_SOURCE), "lastchange": "2020-01-01T00:00:00", "entityId": str(uuid.uuid4())}})
    assert result.errors is None
    error = result.data["feedSourceUpdate"]
    assert error["__typename"] == "FeedSourceGQLModelUpdateError"
    assert error["code"] == FEED_SOURCE_NOT_OWNER


@pytest.mark.asyncio
async def test_feed_source_update_cannot_move_to_other_feed(execute):
    # feedId / ownerId are not in the input type at all, so GraphQL rejects them
    result = await execute(SOURCE_UPDATE, {"source": {"id": str(MY_SOURCE), "lastchange": "2020-01-01T00:00:00", "feedId": str(OTHER_FEED)}})
    assert result.errors is not None


FEED_INSERT = """
mutation($feed: FeedInsertGQLModel!) {
  feedInsert(feed: $feed) {
    __typename
    ... on FeedGQLModel { id name color ownerId lastchange }
    ... on FeedGQLModelInsertError { msg code }
  }
}
"""
FEED_DELETE = """
mutation($feed: FeedDeleteGQLModel!) {
  feedDelete(feed: $feed) { __typename msg code }
}
"""
SOURCE_INSERT = """
mutation($source: FeedSourceInsertGQLModel!) {
  feedSourceInsert(feedSource: $source) {
    __typename
    ... on FeedSourceGQLModel { id feedId entityId ownerId lastchange }
    ... on FeedSourceGQLModelInsertError { msg code }
  }
}
"""
SOURCE_DELETE = """
mutation($source: FeedSourceDeleteGQLModel!) {
  feedSourceDelete(feedSource: $source) { __typename msg code }
}
"""


@pytest.mark.asyncio
async def test_feed_insert_owner_is_current_user(execute):
    result = await execute(FEED_INSERT, {"feed": {"name": "Novy feed", "color": "#ff0000"}})
    assert result.errors is None
    feed = result.data["feedInsert"]
    assert feed["__typename"] == "FeedGQLModel"
    assert feed["ownerId"] == str(ME)

    page = await execute("{ feedPage(limit: 100) { id } }")
    assert feed["id"] in {f["id"] for f in page.data["feedPage"]}


@pytest.mark.asyncio
async def test_feed_source_insert_and_delete(execute):
    entity = str(uuid.uuid4())
    result = await execute(SOURCE_INSERT, {"source": {"feedId": str(MY_FEED), "entityId": entity, "entityTypeId": str(uuid.uuid4())}})
    assert result.errors is None
    source = result.data["feedSourceInsert"]
    assert source["__typename"] == "FeedSourceGQLModel"
    assert source["ownerId"] == str(ME)
    assert source["entityId"] == entity

    stale = await execute(SOURCE_DELETE, {"source": {"id": source["id"], "lastchange": "2020-01-01T00:00:00"}})
    assert stale.data["feedSourceDelete"]["code"] == FEED_SOURCE_STALE_LASTCHANGE

    deleted = await execute(SOURCE_DELETE, {"source": {"id": source["id"], "lastchange": source["lastchange"]}})
    assert deleted.errors is None
    assert deleted.data["feedSourceDelete"] is None

    gone = await execute(READ_SOURCE, {"id": source["id"]})
    assert gone.data["feedSourceById"] is None


@pytest.mark.asyncio
async def test_feed_source_insert_into_foreign_feed_is_error(execute):
    result = await execute(SOURCE_INSERT, {"source": {"feedId": str(OTHER_FEED), "entityId": str(uuid.uuid4()), "entityTypeId": str(uuid.uuid4())}})
    assert result.errors is None
    error = result.data["feedSourceInsert"]
    assert error["__typename"] == "FeedSourceGQLModelInsertError"
    assert error["code"] == FEED_NOT_OWNER


@pytest.mark.asyncio
async def test_feed_delete_removes_feed_and_its_sources(execute):
    before = (await execute(READ_FEED, {"id": str(MY_FEED)})).data["feedById"]

    stale = await execute(FEED_DELETE, {"feed": {"id": str(MY_FEED), "lastchange": "2020-01-01T00:00:00"}})
    assert stale.data["feedDelete"]["code"] == FEED_STALE_LASTCHANGE

    deleted = await execute(FEED_DELETE, {"feed": {"id": str(MY_FEED), "lastchange": before["lastchange"]}})
    assert deleted.errors is None
    assert deleted.data["feedDelete"] is None

    assert (await execute(READ_FEED, {"id": str(MY_FEED)})).data["feedById"] is None
    assert (await execute("{ feedSourcePage(limit: 100) { id } }")).data["feedSourcePage"] == []


@pytest.mark.asyncio
async def test_feed_delete_foreign_feed_is_error(execute):
    result = await execute(FEED_DELETE, {"feed": {"id": str(OTHER_FEED), "lastchange": "2020-01-01T00:00:00"}})
    assert result.data["feedDelete"]["__typename"] == "FeedGQLModelDeleteError"
    assert result.data["feedDelete"]["code"] == FEED_NOT_OWNER


@pytest.mark.asyncio
async def test_rbacobject_is_owner_for_inserted_feed_and_source(execute):
    feed = (await execute(
        "mutation { feedInsert(feed: {name: \"RBAC feed\"}) { ... on FeedGQLModel { id rbacobjectId } } }"
    )).data["feedInsert"]
    assert feed["rbacobjectId"] == str(ME)

    source = (await execute(
        "mutation($s: FeedSourceInsertGQLModel!) { feedSourceInsert(feedSource: $s) { ... on FeedSourceGQLModel { lastchange id rbacobjectId } } }",
        {"s": {"feedId": feed["id"], "entityId": str(uuid.uuid4()), "entityTypeId": str(uuid.uuid4())}},
    )).data["feedSourceInsert"]
    assert source["rbacobjectId"] == str(ME)

    updated = (await execute(
        "mutation($s: FeedSourceUpdateGQLModel!) { feedSourceUpdate(feedSource: $s) { ... on FeedSourceGQLModel { rbacobjectId } } }",
        {"s": {"id": source["id"], "lastchange": source["lastchange"], "entityId": str(uuid.uuid4())}},
    )).data["feedSourceUpdate"]
    assert updated["rbacobjectId"] == str(ME)


def test_systemdata_feeds_have_rbacobject_equal_to_owner():
    import json
    from pathlib import Path
    data = json.loads((Path(__file__).resolve().parents[2] / "systemdata.json").read_text(encoding="utf-8"))
    for table in ("feeds", "feed_sources"):
        for row in data[table]:
            assert row["rbacobject_id"] == row["owner_id"], (table, row["id"])


NOT_AUTHORIZED = "468e8391-06a7-468e-a659-3d07bb83c977"  # UserAccessControlExtension (uoishelpers)


def _as_admin():
    FakeRolePermissionSchemaExtension.set_response({"result": [{"roletype": {"name": "administrátor"}}]})


TYPE_INSERT = """
mutation($t: FeedTypeInsertGQLModel!) {
  feedTypeInsert(feedType: $t) {
    __typename
    ... on FeedTypeGQLModel { id name parentId rbacobjectId lastchange }
    ... on FeedTypeGQLModelInsertError { msg code }
  }
}
"""
TYPE_UPDATE = """
mutation($t: FeedTypeUpdateGQLModel!) {
  feedTypeUpdate(feedType: $t) {
    __typename
    ... on FeedTypeGQLModel { id name nameEn lastchange }
    ... on FeedTypeGQLModelUpdateError { msg code }
  }
}
"""
TYPE_DELETE = """
mutation($t: FeedTypeDeleteGQLModel!) {
  feedTypeDelete(feedType: $t) { __typename msg code }
}
"""
FEED_ADMIN_UPDATE = """
mutation($f: FeedAdminUpdateGQLModel!) {
  feedAdminUpdate(feed: $f) {
    __typename
    ... on FeedGQLModel { id name ownerId rbacobjectId lastchange }
    ... on FeedGQLModelUpdateError { msg code }
  }
}
"""


@pytest.mark.asyncio
async def test_feed_type_insert_requires_administrator(execute):
    result = await execute(TYPE_INSERT, {"t": {"name": "Bez role"}})
    assert result.data["feedTypeInsert"]["__typename"] == "FeedTypeGQLModelInsertError"
    assert result.data["feedTypeInsert"]["code"] == NOT_AUTHORIZED


@pytest.mark.asyncio
async def test_feed_type_crud_as_administrator(execute):
    _as_admin()
    root = (await execute(TYPE_INSERT, {"t": {"name": "Korenovy typ"}})).data["feedTypeInsert"]
    assert root["__typename"] == "FeedTypeGQLModel"
    assert root["rbacobjectId"] == UNIVERSITY_RBACOBJECT_ID
    child = (await execute(TYPE_INSERT, {"t": {"name": "Podtyp", "parentId": root["id"]}})).data["feedTypeInsert"]
    assert child["parentId"] == root["id"]

    renamed = (await execute(TYPE_UPDATE, {"t": {"id": root["id"], "lastchange": root["lastchange"], "nameEn": "Root type"}})).data["feedTypeUpdate"]
    assert renamed["__typename"] == "FeedTypeGQLModel"
    assert renamed["name"] == "Korenovy typ"  # not sent -> unchanged
    assert renamed["nameEn"] == "Root type"

    stale = (await execute(TYPE_UPDATE, {"t": {"id": root["id"], "lastchange": root["lastchange"], "name": "X"}})).data["feedTypeUpdate"]
    assert stale["code"] == FEED_TYPE_STALE_LASTCHANGE

    has_children = (await execute(TYPE_DELETE, {"t": {"id": root["id"], "lastchange": renamed["lastchange"]}})).data["feedTypeDelete"]
    assert has_children["code"] == FEED_TYPE_HAS_CHILDREN

    assert (await execute(TYPE_DELETE, {"t": {"id": child["id"], "lastchange": child["lastchange"]}})).data["feedTypeDelete"] is None
    assert (await execute(TYPE_DELETE, {"t": {"id": root["id"], "lastchange": renamed["lastchange"]}})).data["feedTypeDelete"] is None
    assert (await execute("query($id: UUID!) { feedTypeById(id: $id) { id } }", {"id": root["id"]})).data["feedTypeById"] is None


@pytest.mark.asyncio
async def test_feed_type_insert_with_unknown_parent_is_error(execute):
    _as_admin()
    result = (await execute(TYPE_INSERT, {"t": {"name": "Sirotek", "parentId": str(uuid.uuid4())}})).data["feedTypeInsert"]
    assert result["code"] == FEED_TYPE_PARENT_NOT_FOUND


@pytest.mark.asyncio
async def test_feed_admin_update_requires_administrator(execute):
    result = await execute(FEED_ADMIN_UPDATE, {"f": {"id": str(OTHER_FEED), "lastchange": "2020-01-01T00:00:00", "name": "X"}})
    assert result.data["feedAdminUpdate"]["code"] == NOT_AUTHORIZED


@pytest.mark.asyncio
async def test_feed_admin_update_moves_foreign_feed_with_sources_to_new_owner(execute):
    _as_admin()
    lastchange = (await execute(READ_FEED, {"id": str(OTHER_FEED)})).data["feedById"]["lastchange"]

    moved = (await execute(FEED_ADMIN_UPDATE, {"f": {"id": str(OTHER_FEED), "lastchange": lastchange, "name": "Prevzaty feed", "ownerId": str(ME)}})).data["feedAdminUpdate"]
    assert moved["__typename"] == "FeedGQLModel"
    assert moved["ownerId"] == str(ME)
    assert moved["rbacobjectId"] == str(ME)

    # the feed and its source are now visible to the new owner
    feeds = (await execute("{ feedPage(limit: 100) { id } }")).data["feedPage"]
    assert str(OTHER_FEED) in {f["id"] for f in feeds}
    sources = (await execute("{ feedSourcePage(limit: 100) { id ownerId } }")).data["feedSourcePage"]
    assert {"id": str(OTHER_SOURCE), "ownerId": str(ME)} in sources


@pytest.mark.asyncio
async def test_feed_page_date_filter(execute):
    recent = (await execute('{ feedPage(where: {created: {_gt: "2000-01-01T00:00:00"}}) { id } }')).data["feedPage"]
    assert [f["id"] for f in recent] == [str(MY_FEED)]
    old = await execute('{ feedPage(where: {lastchange: {_lt: "2000-01-01T00:00:00"}}) { id } }')
    assert old.errors is None
    assert old.data["feedPage"] == []


@pytest.mark.asyncio
async def test_administrator_reads_all_feeds_and_sources(execute):
    _as_admin()
    foreign = await execute(READ_FEED, {"id": str(OTHER_FEED)})
    assert foreign.errors is None
    assert foreign.data["feedById"]["id"] == str(OTHER_FEED)

    feeds = (await execute("{ feedPage(limit: 100) { id } }")).data["feedPage"]
    assert {f["id"] for f in feeds} == {str(MY_FEED), str(OTHER_FEED)}

    sources = (await execute("{ feedSourcePage(limit: 100) { id } }")).data["feedSourcePage"]
    assert {s["id"] for s in sources} == {str(MY_SOURCE), str(OTHER_SOURCE)}

    source = await execute(READ_SOURCE, {"id": str(OTHER_SOURCE)})
    assert source.errors is None
    assert source.data["feedSourceById"]["id"] == str(OTHER_SOURCE)
