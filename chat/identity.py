"""Who is asking, carried from the chat service to the MCP server without the model ever seeing it.

The chat service puts the visitor's session token into a context variable for the duration of a turn. Every request the
MCP client makes during that turn gets it as the X-Session-Token header. The MCP tools read the header and call the
listings API with it, so the model cannot pick, see or forge an identity: no tool takes a user argument.
"""

from contextvars import ContextVar

import httpx

HEADER = "X-Session-Token"
COOKIE = "listings_session"
session_token: ContextVar[str | None] = ContextVar("session_token", default=None)


class ContextAuth(httpx.Auth):
    """httpx auth for the MCP client: adds the current turn's token, if there is one."""

    def auth_flow(self, request: httpx.Request):
        token = session_token.get()
        if token:
            request.headers[HEADER] = token
        yield request
