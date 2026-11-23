"""Declare UTF-8 on JSON responses so Windows PowerShell 5.1 decodes Korean correctly."""


class JsonCharsetMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def patched(message):
            if message["type"] == "http.response.start":
                headers = [
                    (name, b"application/json; charset=utf-8")
                    if name.lower() == b"content-type" and value == b"application/json"
                    else (name, value)
                    for name, value in message.get("headers", [])
                ]
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, patched)
