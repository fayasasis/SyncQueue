from rest_framework.exceptions import ValidationError
from rest_framework.pagination import BasePagination
from rest_framework.response import Response


class CursorById(BasePagination):
    page_size = 50

    def paginate_queryset(self, queryset, request, view=None):
        raw_after_id = request.query_params.get("after_id", "0")
        try:
            after_id = int(raw_after_id)
        except ValueError as exc:
            raise ValidationError({"after_id": "Must be an integer."}) from exc
        if after_id < 0:
            raise ValidationError({"after_id": "Must be zero or greater."})

        rows = list(queryset.filter(pk__gt=after_id).order_by("pk")[: self.page_size + 1])
        self.has_next = len(rows) > self.page_size
        self.page = rows[: self.page_size]
        self.next_after_id = self.page[-1].pk if self.has_next and self.page else None
        return self.page

    def get_paginated_response(self, data):
        return Response({"results": data, "next_after_id": self.next_after_id})
