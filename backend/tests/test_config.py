from app.config import Settings


def test_database_url_escapes_special_characters_in_password() -> None:
    settings = Settings(postgres_password="p@ss:w/rd", postgres_host="db")

    url = settings.database_url

    assert url.password == "p@ss:w/rd"
    assert url.host == "db"
    assert "p%40ss%3Aw%2Frd@db" in url.render_as_string(hide_password=False)


def test_password_is_hidden_in_repr() -> None:
    settings = Settings(postgres_password="top-secret")

    assert "top-secret" not in repr(settings)
