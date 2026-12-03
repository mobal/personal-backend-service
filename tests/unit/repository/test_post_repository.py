import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from random import randint

import pytest
from boto3.dynamodb.conditions import Attr, ConditionBase
from botocore.exceptions import ClientError

from app.models.post import Post
from app.repositories.post_repository import PostRepository, PostWriteConflictError

LARGE_SIZED_POST_MAX_LENGTH = 25_000
LARGE_SIZED_POST_MIN_LENGTH = 10_000
MAX_NUMBER_OF_LARGE_SIZED_POSTS = 100


class TestPostRepository:
    def test_concurrent_attachment_additions_are_preserved(
        self,
        posts: list[Post],
        post_repository: PostRepository,
        posts_table,
    ):
        post = posts[0]
        posts_table.update_item(
            Key={"id": post.id},
            UpdateExpression="SET attachments = :empty",
            ExpressionAttributeValues={":empty": []},
        )
        attachments = [
            {"id": str(uuid.uuid4()), "name": "first"},
            {"id": str(uuid.uuid4()), "name": "second"},
        ]

        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [
                executor.submit(post_repository.append_attachment, post.id, item)
                for item in attachments
            ]
            for future in futures:
                future.result()

        stored = posts_table.get_item(Key={"id": post.id})["Item"]["attachments"]
        assert {attachment["id"] for attachment in stored} == {
            attachment["id"] for attachment in attachments
        }

    def test_successfully_create_post(
        self,
        posts: list[Post],
        post_repository: PostRepository,
        posts_table,
    ):
        post_dict = posts[0].model_dump()
        post_dict["id"] = str(uuid.uuid4())

        post_repository.create_post(post_dict)

        response = posts_table.get_item(Key={"id": post_dict["id"]})

        assert response["Item"] == post_dict

    def test_failed_create_does_not_replace_post_or_reserve_its_new_keys(
        self, posts, post_repository, posts_table
    ):
        original = posts[0].model_dump()
        proposed = original | {
            "title": "Another title",
            "post_path": "2026/12/03/another-title",
        }

        with pytest.raises(PostWriteConflictError, match="id"):
            post_repository.create_post(proposed)

        assert posts_table.get_item(Key={"id": original["id"]})["Item"] == original
        post_repository.create_post(proposed | {"id": str(uuid.uuid4())})

    def test_successfully_get_all_posts(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        items = post_repository.get_all_posts(
            filter_expression, list(Post.model_fields.keys())
        )

        assert len(items) == len(posts)
        assert any(post.model_dump() == items[0] for post in posts)

    def test_successfully_get_all_posts_empty_result(
        self,
        post_repository: PostRepository,
    ):
        items = post_repository.get_all_posts(
            Attr("id").eq("non-existent"), list(Post.model_fields.keys())
        )

        assert items == []

    def test_successfully_get_all_posts_with_fields_filter(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        fields = ["id", "title", "meta", "published_at"]
        items = post_repository.get_all_posts(filter_expression, fields)

        assert len(items) == len(posts)
        for item in items:
            assert Counter(fields) == Counter(item.keys())

    def test_successfully_get_all_posts_with_using_last_evaluated_key(
        self,
        faker,
        filter_expression: ConditionBase,
        make_post,
        post_repository: PostRepository,
        posts: list[Post],
        posts_table,
    ):
        with posts_table.batch_writer() as batch:
            for _ in range(MAX_NUMBER_OF_LARGE_SIZED_POSTS):
                long_sized_post = make_post()
                long_sized_post.content = faker.text(
                    randint(LARGE_SIZED_POST_MIN_LENGTH, LARGE_SIZED_POST_MAX_LENGTH)
                )
                batch.put_item(Item=long_sized_post.model_dump())

        items = post_repository.get_all_posts(
            filter_expression, list(Post.model_fields.keys())
        )

        assert len(posts) + MAX_NUMBER_OF_LARGE_SIZED_POSTS == len(items)

    def test_successfully_get_post_by_uuid(
        self,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        item = post_repository.get_post_by_uuid(posts[0].id)

        assert posts[0].model_dump() == item

    def test_fail_to_get_post_by_uuid(
        self,
        post_repository: PostRepository,
    ):
        post_uuid = str(uuid.uuid4())

        assert post_repository.get_post_by_uuid(post_uuid) is None

    def test_successfully_update_post(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
        posts_table,
    ):
        now = datetime.now(UTC)
        data = {"content": "Updated content", "updated_at": now.isoformat()}

        post_repository.update_post(posts[0].id, data, filter_expression)

        response = posts_table.get_item(Key={"id": posts[0].id})
        assert response["Item"]["updated_at"] is not None
        assert (
            posts[0].model_dump(exclude={"content", "updated_at"}).items()
            <= response["Item"].items()
        )

    def test_fail_to_update_post_due_to_not_found(
        self,
        post_repository: PostRepository,
    ):
        non_existent_id = str(uuid.uuid4())
        with pytest.raises(ClientError) as exc_info:
            post_repository.update_post(
                non_existent_id,
                {"content": "test"},
                Attr("id").eq(non_existent_id),
            )

        assert (
            exc_info.value.response["Error"]["Code"]
            == "ConditionalCheckFailedException"
        )

    def test_successfully_get_item_count(
        self, posts: list[Post], post_repository: PostRepository
    ):
        assert len(posts) == post_repository.item_count()

    def test_successfully_count_all_posts(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        assert len(posts) == post_repository.count_all_posts(filter_expression)

    def test_successfully_count_all_posts_empty_result(
        self,
        post_repository: PostRepository,
    ):
        assert post_repository.count_all_posts(Attr("id").eq("non-existent")) == 0

    def test_successfully_count_all_posts_with_using_last_evaluated_key(
        self,
        faker,
        filter_expression: ConditionBase,
        make_post,
        posts: list[Post],
        post_repository: PostRepository,
        posts_table,
    ):
        with posts_table.batch_writer() as batch:
            for _ in range(MAX_NUMBER_OF_LARGE_SIZED_POSTS):
                long_sized_post = make_post()
                long_sized_post.content = faker.text(
                    randint(LARGE_SIZED_POST_MIN_LENGTH, LARGE_SIZED_POST_MAX_LENGTH)
                )
                batch.put_item(Item=long_sized_post.model_dump())

        assert len(
            posts
        ) + MAX_NUMBER_OF_LARGE_SIZED_POSTS == post_repository.count_all_posts(
            filter_expression
        )

    def test_successfully_get_post_by_path(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        item = post_repository.get_post_by_post_path(
            posts[0].post_path, filter_expression
        )

        assert item == posts[0].model_dump()

    def test_successfully_get_post_by_title(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        item = post_repository.get_post_by_title(posts[0].title, filter_expression)

        assert item == posts[0].model_dump()

    def test_successfully_get_post_by_title_returns_only_one_when_duplicates_exist(
        self,
        post_repository: PostRepository,
        posts_table,
    ):
        shared_title = "duplicate-title"
        first_id = str(uuid.uuid4())
        second_id = str(uuid.uuid4())
        posts_table.put_item(
            Item={"id": first_id, "title": shared_title, "deleted_at": None}
        )
        posts_table.put_item(
            Item={"id": second_id, "title": shared_title, "deleted_at": None}
        )

        item = post_repository.get_post_by_title(
            shared_title, Attr("deleted_at").eq(None)
        )

        assert item is not None
        assert item["id"] in (first_id, second_id)

    def test_successfully_get_posts(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        last_evaluated_key, response = post_repository.get_posts(
            filter_expression, None, list(Post.model_fields.keys())
        )

        assert last_evaluated_key is None
        assert len(response) == len(posts)

    def test_successfully_get_posts_empty_result(
        self,
        post_repository: PostRepository,
    ):
        last_evaluated_key, response = post_repository.get_posts(
            Attr("id").eq("non-existent"), None
        )

        assert last_evaluated_key is None
        assert response == []

    def test_successfully_get_posts_without_fields(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        last_evaluated_key, response = post_repository.get_posts(
            filter_expression, None
        )

        assert last_evaluated_key is None
        assert len(response) == len(posts)

    def test_successfully_get_posts_with_exclusive_start_key(
        self,
        filter_expression: ConditionBase,
        posts: list[Post],
        post_repository: PostRepository,
    ):
        last_evaluated_key, response = post_repository.get_posts(
            filter_expression, {"id": posts[0].id}
        )

        assert last_evaluated_key is None
        assert not any(post["id"] == posts[0].id for post in response)

    def test_successfully_get_posts_with_the_return_of_last_evaluated_key(
        self,
        faker,
        filter_expression: ConditionBase,
        make_post,
        posts: list[Post],
        post_repository: PostRepository,
        posts_table,
    ):
        with posts_table.batch_writer() as batch:
            for _ in range(MAX_NUMBER_OF_LARGE_SIZED_POSTS):
                long_sized_post = make_post()
                long_sized_post.content = faker.text(
                    randint(LARGE_SIZED_POST_MIN_LENGTH, LARGE_SIZED_POST_MAX_LENGTH)
                )
                batch.put_item(Item=long_sized_post.model_dump())

        last_evaluated_key, response = post_repository.get_posts(
            filter_expression, None
        )

        assert last_evaluated_key is not None
        assert response[-1]["id"] == last_evaluated_key
