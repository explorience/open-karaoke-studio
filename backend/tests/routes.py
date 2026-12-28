"""The app's API routes, for tests that check every one of them."""

from fastapi import routing
from fastapi.routing import APIRoute

from app.main import app


def api_routes() -> list:
    """Every API route, with its full path and all its dependencies.

    Newer FastAPI versions keep an included router as a single entry in
    `app.routes`, and `iter_route_contexts` lists the routes inside it. Older
    ones copy each route into `app.routes`.
    """
    if hasattr(routing, "iter_route_contexts"):
        found = [
            context
            for context in routing.iter_route_contexts(app.routes)
            if isinstance(context.original_route, APIRoute)
        ]
    else:
        found = [route for route in app.routes if isinstance(route, APIRoute)]
    # A check over no routes would pass without checking anything.
    assert found, "Found no API routes; has FastAPI changed how it lists them?"
    return found
