"""Integration tests for FastAPI REST endpoints."""


def test_health_and_system_endpoints(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    r2 = client.get("/api/system/health")
    assert r2.status_code == 200
    body = r2.json()
    assert "webcam" in body
    assert "ai_model" in body
    assert "arduino" in body
    assert "email" in body

    r3 = client.get("/api/model/status")
    assert r3.status_code == 200


def test_driver_crud_api(client):
    # Create
    r = client.post("/api/drivers", json={
        "name": "Alice Driver",
        "license_number": "DL-12345",
        "phone": "555-0100",
    })
    assert r.status_code == 200
    driver = r.json()
    did = driver["id"]
    assert driver["name"] == "Alice Driver"

    # List
    r = client.get("/api/drivers")
    assert r.status_code == 200
    assert any(d["id"] == did for d in r.json())

    # Get
    r = client.get(f"/api/drivers/{did}")
    assert r.status_code == 200

    # Update
    r = client.put(f"/api/drivers/{did}", json={"phone": "555-9999"})
    assert r.status_code == 200
    assert r.json()["phone"] == "555-9999"

    # Delete
    r = client.delete(f"/api/drivers/{did}")
    assert r.status_code == 200
    assert client.get(f"/api/drivers/{did}").status_code == 404


def test_contact_crud_and_email_validation(client):
    d = client.post("/api/drivers", json={"name": "Bob", "license_number": "DL-999"}).json()
    did = d["id"]

    # Invalid email rejected
    bad = client.post(f"/api/drivers/{did}/contacts", json={
        "name": "Bad Contact",
        "email": "not-an-email",
    })
    assert bad.status_code == 422

    # Valid contact
    c = client.post(f"/api/drivers/{did}/contacts", json={
        "name": "Jane Doe",
        "email": "jane@example.com",
        "relationship": "Spouse",
    })
    assert c.status_code == 200
    cid = c.json()["id"]

    # List
    lst = client.get(f"/api/drivers/{did}/contacts").json()
    assert len(lst) == 1

    # Update
    upd = client.put(f"/api/contacts/{cid}", json={"relationship": "Sister"})
    assert upd.status_code == 200
    assert upd.json()["relationship"] == "Sister"

    # Delete
    assert client.delete(f"/api/contacts/{cid}").status_code == 200


def test_incidents_and_monitoring_status(client):
    assert client.get("/api/incidents").status_code == 200
    assert client.get("/api/monitoring/status").status_code == 200
    assert client.get("/api/hardware/status").status_code == 200
