from rest_framework import status
from rest_framework.exceptions import APIException, NotAuthenticated
from rest_framework.views import exception_handler as drf_handler


class Conflict(APIException):
    """The record changed, or is no longer in a state that allows this action."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "This record has changed. Reload and try again."
    default_code = "conflict"


def exception_handler(exc, context):
    """Every error has a readable `detail`; validation errors also list `fields`."""
    response = drf_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, NotAuthenticated):
        response.status_code = 401  # lets the UI tell "signed out" from "not allowed"
    if response.status_code == 400:
        data = response.data
        if isinstance(data, list):
            response.data = {"detail": " ".join(str(d) for d in data), "fields": {}}
        elif isinstance(data, dict) and set(data) != {"detail"}:
            general = data.pop("non_field_errors", None)
            detail = " ".join(str(d) for d in general) if general else "Please check the highlighted fields."
            response.data = {"detail": detail, "fields": data}
    return response
