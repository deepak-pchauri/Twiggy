from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse
from starlette.datastructures import Headers
from backend.app.db import identify
from backend.app.commerce import tools, actor

server = FastMCP("Twiggy", stateless_http=True, json_response=True)
for fn in tools.values():
    server.add_tool(fn)
transport = server.streamable_http_app()


async def app(scope, receive, send):
    if scope["type"] != "http":
        return await transport(scope, receive, send)
    try:
        user = identify(Headers(scope=scope).get("authorization", ""))
    except ValueError:
        return await JSONResponse(
            {"error": "Bearer token required"},
            401,
            headers={"WWW-Authenticate": "Bearer"},
        )(scope, receive, send)
    token = actor.set(user)
    try:
        await transport(scope, receive, send)
    finally:
        actor.reset(token)
