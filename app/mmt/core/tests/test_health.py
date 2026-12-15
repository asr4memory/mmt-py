# Without the db fixture, a database query in this test raises an error.
def test_health_returns_empty_response(client):
    response = client.get('/health')

    assert response.status_code == 204
    assert response.content == b''
