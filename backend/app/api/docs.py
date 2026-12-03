from fastapi import APIRouter
from fastapi.responses import HTMLResponse

router = APIRouter()


@router.get("/docs", include_in_schema=False, response_class=HTMLResponse)
async def swagger_docs():
    return """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>News Intelligence API - Swagger UI</title>
  <link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css">
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    SwaggerUIBundle({
      url: "/openapi.json",
      dom_id: "#swagger-ui",
      deepLinking: true,
      validatorUrl: null,
      requestInterceptor(request) {
        const target = new URL(request.url, window.location.href);
        if (target.pathname.startsWith("/api/")) {
          if (target.origin !== window.location.origin) {
            throw new Error("Swagger API requests must use the origin of this page.");
          }
          request.headers["X-Local-Client"] = "1";
        } else if (target.origin === window.location.origin && target.pathname === "/openapi.json") {
          request.cache = "no-store";
        }
        return request;
      }
    });
  </script>
</body>
</html>"""
