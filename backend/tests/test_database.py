"""Unit tests for SQLite/SQLAlchemy CRUD operations."""

from app.database import crud


def test_driver_and_contact_cascade_delete(db_session):
    driver = crud.create_driver(db_session, "John Doe", "LIC-001", "555-1234")
    assert driver.id is not None

    c1 = crud.create_emergency_contact(db_session, driver.id, "Mary", "mary@example.com")
    assert c1.driver_id == driver.id

    inc = crud.create_incident(
        db_session,
        driver_id=driver.id,
        predicted_state="NEEDS_ATTENTION",
        confidence=0.88,
        ear_value=0.21,
        mar_value=0.45,
        perclos_value=0.22,
        hardware_command_sent="SET_STATE:ATTENTION",
    )
    assert inc.acknowledged is False

    updated = crud.update_incident_acknowledgement(db_session, inc.id)
    assert updated.acknowledged is True
    assert updated.acknowledged_at is not None

    filtered = crud.get_incidents(db_session, driver_id=driver.id, state="NEEDS_ATTENTION")
    assert len(filtered) == 1

    # Cascade delete removes contacts & incidents
    assert crud.delete_driver(db_session, driver.id) is True
    assert crud.get_emergency_contacts(db_session, driver.id) == []
    assert crud.get_incidents(db_session, driver_id=driver.id) == []
