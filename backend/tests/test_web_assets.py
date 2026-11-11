def test_web_clients_load_before_sign_in(env):
    _, client, _ = env
    client.headers.pop("Authorization", None)

    for path in ("/", "/app"):
        page = client.get(path)
        assert page.status_code == 200
        assert 'id="view-home"' in page.text
        assert page.headers["Permissions-Policy"] == "camera=(self), microphone=(self)"
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]

    for file in ("app.js", "mobile.js", "mobile.css", "worldlens.svg", "worldlens.webmanifest"):
        assert client.get(f"/static/{file}").status_code == 200

    dashboard = client.get("/dashboard")
    assert dashboard.status_code == 200
    assert 'id="viewer-controls"' in dashboard.text
    for file in ("dashboard.css", "dashboard.js"):
        assert client.get(f"/static/{file}").status_code == 200

    assert client.get("/static/unlisted/index.html").status_code == 401
    assert client.get("/status").status_code == 401
