import pytest
import pytest_asyncio
from pathlib import Path
from brainmarks.db.sqlite import SQLiteStore


@pytest_asyncio.fixture
async def temp_db(tmp_path):
    db_file = tmp_path / "test_brainmarks.db"
    store = SQLiteStore(db_file)
    await store.init_db()
    yield store
    await store.close()


@pytest.mark.asyncio
async def test_bookmark_crud(temp_db):
    # Add bookmark
    bm = await temp_db.add_bookmark(url="https://example.com", title="Example Domain")
    assert bm["id"] is not None
    assert bm["url"] == "https://example.com"
    assert bm["status"] == "pending"

    # Get bookmark by ID
    fetched = await temp_db.get_bookmark(bm["id"])
    assert fetched is not None
    assert fetched["url"] == "https://example.com"

    # Get bookmark by URL
    fetched_url = await temp_db.get_bookmark_by_url("https://example.com")
    assert fetched_url["id"] == bm["id"]

    # Update bookmark status
    await temp_db.update_bookmark_status(
        bm["id"],
        status="active",
        http_status=200,
        title="Updated Example Title"
    )
    updated = await temp_db.get_bookmark(bm["id"])
    assert updated["status"] == "active"
    assert updated["http_status"] == 200
    assert updated["title"] == "Updated Example Title"


@pytest.mark.asyncio
async def test_source_storage(temp_db):
    bm = await temp_db.add_bookmark(url="https://example.org/article")

    await temp_db.save_source(
        bookmark_id=bm["id"],
        url="https://example.org/article",
        raw_html="<html><body><h1>Test</h1></body></html>",
        extracted_text="Test",
        is_truncated=False
    )

    source = await temp_db.get_source(bm["id"])
    assert source is not None
    assert source["extracted_text"] == "Test"
    assert source["is_truncated"] is False
    assert source["char_count"] == 4


@pytest.mark.asyncio
async def test_system_metadata(temp_db):
    assert await temp_db.get_system_metadata("embedding_model") is None

    await temp_db.set_system_metadata("embedding_model", "all-MiniLM-L6-v2")
    assert await temp_db.get_system_metadata("embedding_model") == "all-MiniLM-L6-v2"

    await temp_db.set_system_metadata("embedding_model", "bge-small-en-v1.5")
    assert await temp_db.get_system_metadata("embedding_model") == "bge-small-en-v1.5"
