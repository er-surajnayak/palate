from backend.app.api.main import create_app
from backend.app.core.config import Settings

def test_service_request_routes_registered():
    app = create_app(settings=Settings(PALATE_ENV="local"))
    paths = app.openapi()["paths"]
    assert "/api/v1/restaurants/{restaurant_id}/service-requests" in paths
    assert "/api/v1/restaurants/{restaurant_id}/service-requests/{request_id}" in paths
    methods = paths["/api/v1/restaurants/{restaurant_id}/service-requests"]
    assert "post" in methods and "get" in methods
