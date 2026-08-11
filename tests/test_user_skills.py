from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models.user import User, UserSkill


def _register_and_login(client: TestClient, username: str) -> dict[str, str]:
    email = f"{username}@example.com"
    registration = {
        "username": username,
        "email": email,
        "password": "safe-password-123",
    }
    assert client.post("/auth/register", json=registration).status_code == 201
    tokens = client.post(
        "/auth/login",
        json={"email": email, "password": registration["password"]},
    ).json()
    return {"Authorization": f"Bearer {tokens['access_token']}"}


def test_user_can_replace_and_list_own_skills() -> None:
    with TestClient(app) as client:
        headers = _register_and_login(client, "skill_owner")

        empty_response = client.get("/users/me/skills", headers=headers)
        update_response = client.put(
            "/users/me/skills",
            json={"skills": ["  Python  ", "Machine   Learning"]},
            headers=headers,
        )
        list_response = client.get("/users/me/skills", headers=headers)

    assert empty_response.status_code == 200
    assert empty_response.json() == {"skills": []}
    assert update_response.status_code == 200
    assert update_response.json() == {"skills": ["Machine Learning", "Python"]}
    assert list_response.json() == update_response.json()

    with SessionLocal() as db:
        user_id = db.scalar(select(User.id).where(User.username == "skill_owner"))
        normalized_names = list(
            db.scalars(
                select(UserSkill.normalized_name)
                .where(UserSkill.user_id == user_id)
                .order_by(UserSkill.normalized_name)
            )
        )
    assert normalized_names == ["machine learning", "python"]


def test_replacing_skills_removes_previous_values() -> None:
    with TestClient(app) as client:
        headers = _register_and_login(client, "skill_replacer")
        assert client.put(
            "/users/me/skills", json={"skills": ["Python", "SQL"]}, headers=headers
        ).status_code == 200

        response = client.put(
            "/users/me/skills", json={"skills": ["Rust"]}, headers=headers
        )

    assert response.status_code == 200
    assert response.json() == {"skills": ["Rust"]}


def test_invalid_skill_update_does_not_change_existing_skills() -> None:
    with TestClient(app) as client:
        headers = _register_and_login(client, "skill_validation")
        assert client.put(
            "/users/me/skills", json={"skills": ["Python"]}, headers=headers
        ).status_code == 200

        duplicate_response = client.put(
            "/users/me/skills",
            json={"skills": ["Python", "  pYTHON "]},
            headers=headers,
        )
        unicode_duplicate_response = client.put(
            "/users/me/skills",
            json={"skills": ["Kubernetes", "Ｋubernetes"]},
            headers=headers,
        )
        blank_response = client.put(
            "/users/me/skills", json={"skills": ["   "]}, headers=headers
        )
        long_response = client.put(
            "/users/me/skills", json={"skills": ["x" * 101]}, headers=headers
        )
        many_response = client.put(
            "/users/me/skills",
            json={"skills": [f"skill-{index}" for index in range(51)]},
            headers=headers,
        )
        current_response = client.get("/users/me/skills", headers=headers)

    assert duplicate_response.status_code == 422
    assert unicode_duplicate_response.status_code == 422
    assert blank_response.status_code == 422
    assert long_response.status_code == 422
    assert many_response.status_code == 422
    assert current_response.json() == {"skills": ["Python"]}


def test_users_only_see_and_edit_their_own_skills() -> None:
    with TestClient(app) as client:
        first_headers = _register_and_login(client, "first_skilled_user")
        second_headers = _register_and_login(client, "second_skilled_user")

        assert client.put(
            "/users/me/skills", json={"skills": ["Python"]}, headers=first_headers
        ).status_code == 200
        assert client.put(
            "/users/me/skills", json={"skills": ["Go"]}, headers=second_headers
        ).status_code == 200

        first_response = client.get("/users/me/skills", headers=first_headers)
        second_response = client.get("/users/me/skills", headers=second_headers)

    assert first_response.json() == {"skills": ["Python"]}
    assert second_response.json() == {"skills": ["Go"]}


def test_skill_endpoints_require_authentication() -> None:
    with TestClient(app) as client:
        get_response = client.get("/users/me/skills")
        put_response = client.put("/users/me/skills", json={"skills": ["Python"]})

    assert get_response.status_code in {401, 403}
    assert put_response.status_code in {401, 403}
