from hashlib import sha256
from typing import Any

from boto3.dynamodb.conditions import (
    Attr,
    ConditionBase,
    ConditionExpressionBuilder,
    Key,
)
from botocore.exceptions import ClientError

UNIQUE_POST_FIELDS = ("title", "post_path")


class PostWriteConflictError(Exception):
    def __init__(self, field: str):
        self.field = field
        super().__init__(field)


class PostRepository:
    def __init__(
        self,
        table_name: str,
        db: Any,
    ):
        self._table = db.Table(table_name)

    def create_post(self, data: dict):
        writes = [
            (
                "id",
                {"Put": {"Item": data, "ConditionExpression": Attr("id").not_exists()}},
            ),
            *(
                (field, self._claim_post_key(field, data[field], data["id"]))
                for field in UNIQUE_POST_FIELDS
            ),
        ]
        self._write_post_transaction(writes)

    @staticmethod
    def _post_key_id(field: str, value: str) -> str:
        return f"post-unique#{field}#{sha256(value.encode()).hexdigest()}"

    def _claim_post_key(self, field: str, value: str, post_uuid: str) -> dict:
        return {
            "Put": {
                "Item": {
                    "id": self._post_key_id(field, value),
                    "post_uuid": post_uuid,
                    # Reservations are excluded by the existing live-post filters.
                    "deleted_at": "reserved",
                },
                "ConditionExpression": Attr("id").not_exists(),
            }
        }

    def _release_post_key(self, field: str, value: str, post_uuid: str) -> dict:
        return {
            "Delete": {
                "Key": {"id": self._post_key_id(field, value)},
                "ConditionExpression": (
                    Attr("id").not_exists() | Attr("post_uuid").eq(post_uuid)
                ),
            }
        }

    def _write_post_transaction(self, writes: list[tuple[str, dict]]) -> None:
        items = []
        for _, item in writes:
            action, request = next(iter(item.items()))
            request = {"TableName": self._table.name, **request}
            condition = ConditionExpressionBuilder().build_expression(
                request["ConditionExpression"]
            )
            request["ConditionExpression"] = condition.condition_expression
            request["ExpressionAttributeNames"] = (
                request.get("ExpressionAttributeNames", {})
                | condition.attribute_name_placeholders
            )
            if condition.attribute_value_placeholders:
                request["ExpressionAttributeValues"] = (
                    request.get("ExpressionAttributeValues", {})
                    | condition.attribute_value_placeholders
                )
            items.append({action: request})
        try:
            self._table.meta.client.transact_write_items(TransactItems=items)
        except ClientError as error:
            if error.response["Error"]["Code"] != "TransactionCanceledException":
                raise
            for (field, _), reason in zip(
                writes, error.response.get("CancellationReasons", []), strict=False
            ):
                if reason.get("Code") in {
                    "ConditionalCheckFailed",
                    "TransactionConflict",
                }:
                    raise PostWriteConflictError(field) from error
            raise

    def get_all_posts(
        self, filter_expression: ConditionBase, fields: list[str]
    ) -> list[dict[str, Any]]:
        items = []
        last_key = None
        while True:
            exclusive_start_key = {"id": last_key} if last_key else None
            last_key, page = self.get_posts(
                filter_expression, exclusive_start_key, fields
            )
            items.extend(page)
            if last_key is None:
                break
        return items

    def count_all_posts(self, filter_expression: ConditionBase) -> int:
        count = 0
        response = self._table.scan(Select="COUNT", FilterExpression=filter_expression)
        count += response["Count"]
        while "LastEvaluatedKey" in response:
            response = self._table.scan(
                Select="COUNT",
                ExclusiveStartKey=response["LastEvaluatedKey"],
                FilterExpression=filter_expression,
            )
            count += response["Count"]
        return count

    def item_count(self) -> int:
        return self._table.item_count

    def get_post_by_post_path(
        self, post_path: str, filter_expression: ConditionBase
    ) -> dict | None:
        response = self._table.query(
            IndexName="PostPathIndex",
            KeyConditionExpression=Key("post_path").eq(post_path),
            FilterExpression=filter_expression,
        )
        return response["Items"][0] if response["Items"] else None

    def get_post_by_title(
        self, title: str, filter_expression: ConditionBase
    ) -> dict | None:
        response = self._table.query(
            IndexName="TitleIndex",
            KeyConditionExpression=Key("title").eq(title),
            FilterExpression=filter_expression,
        )
        return response["Items"][0] if response["Items"] else None

    def get_post_by_uuid(self, post_uuid: str) -> dict | None:
        response = self._table.get_item(Key={"id": post_uuid})
        return response.get("Item")

    def get_posts(
        self,
        filter_expression: ConditionBase,
        exclusive_start_key: dict[str, str] | None = None,
        fields: list[str] | None = None,
    ) -> tuple[str | None, list[dict[str, Any]]]:
        kwargs = {
            "FilterExpression": filter_expression,
            "ExclusiveStartKey": exclusive_start_key,
            "ProjectionExpression": ",".join(fields) if fields else None,
        }
        response = self._table.scan(
            **{k: v for k, v in kwargs.items() if v is not None}
        )
        last_key = response.get("LastEvaluatedKey", {}).get("id")
        return last_key, response["Items"]

    def update_post(
        self,
        post_uuid: str,
        data: dict,
        condition_expression: ConditionBase,
    ):
        attr_names = {f"#{k}": k for k in data}
        attr_values = {f":{k}": v for k, v in data.items()}
        update_expr = ", ".join(f"#{k}=:{k}" for k in data)
        update_kwargs = {
            "Key": {"id": post_uuid},
            "ConditionExpression": condition_expression,
            "UpdateExpression": f"SET {update_expr}",
            "ExpressionAttributeNames": attr_names,
            "ExpressionAttributeValues": attr_values,
        }

        if not (data.keys() & {"title", "published_at", "post_path", "deleted_at"}):
            self._table.update_item(**update_kwargs)
            return

        current = self._table.get_item(Key={"id": post_uuid}, ConsistentRead=True).get(
            "Item"
        )
        if not current or current.get("deleted_at") is not None:
            self._table.update_item(**update_kwargs)
            return

        writes = [("id", {"Update": update_kwargs})]
        for field in UNIQUE_POST_FIELDS:
            previous = current.get(field)
            next_value = None if data.get("deleted_at") else data.get(field, previous)
            condition_expression &= (
                Attr(field).not_exists()
                if field not in current
                else Attr(field).eq(previous)
            )
            if previous == next_value:
                continue
            if next_value:
                writes.append(
                    (field, self._claim_post_key(field, next_value, post_uuid))
                )
            if previous:
                writes.append(
                    (field, self._release_post_key(field, previous, post_uuid))
                )

        update_kwargs["ConditionExpression"] = condition_expression
        self._write_post_transaction(writes)

    def append_attachment(self, post_uuid: str, attachment: dict[str, Any]) -> None:
        current = self.get_post_by_uuid(post_uuid)
        if current is None:
            self._append_attachment_atomically(post_uuid, attachment)
            return
        if current.get("attachments") is None:
            try:
                self._table.update_item(
                    Key={"id": post_uuid},
                    UpdateExpression="SET attachments = :new",
                    ConditionExpression=(
                        Attr("id").exists()
                        & (
                            Attr("deleted_at").eq(None)
                            | Attr("deleted_at").not_exists()
                        )
                        & (
                            Attr("attachments").not_exists()
                            | Attr("attachments").attribute_type("NULL")
                        )
                    ),
                    ExpressionAttributeValues={":new": [attachment]},
                )
                return
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "ConditionalCheckFailedException":
                    raise

        self._append_attachment_atomically(post_uuid, attachment)

    def _append_attachment_atomically(
        self, post_uuid: str, attachment: dict[str, Any]
    ) -> None:
        self._table.update_item(
            Key={"id": post_uuid},
            UpdateExpression=(
                "SET attachments = list_append(if_not_exists(attachments, :empty), :new)"
            ),
            ConditionExpression=(
                Attr("id").exists()
                & (Attr("deleted_at").eq(None) | Attr("deleted_at").not_exists())
            ),
            ExpressionAttributeValues={":empty": [], ":new": [attachment]},
        )
