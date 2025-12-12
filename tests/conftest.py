import pytest
import os
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from models import Base

# Указываем тестовую БД
TEST_DB = "sqlite:///./test.db"
os.environ["DATABASE_URL"] = TEST_DB  # подменяем БД для main.py

# Создаём engine только для очистки
engine = create_engine("sqlite:///./test.db", connect_args={"check_same_thread": False})

@pytest.fixture(scope="session", autouse=True)
def setup_test_db():
    """Очистка и создание тестовой БД один раз за сессию"""
    Base.metadata.drop_all(bind=engine)
    Base  .metadata.create_all(bind=engine)
    yield

@pytest.fixture(scope="module")
def client():
    from main import app  # импортируем ПОСЛЕ установки DATABASE_URL
    with TestClient(app) as c:
        yield c

@pytest.fixture(scope="module")
def admin_token(client):
    from student_service import StudentService
    service = StudentService(db_url=TEST_DB)
    db = service.SessionLocal()
    try:
        service.create_user(db, "testadmin", "adminpass", is_readonly=False)
    except ValueError:
        pass
    finally:
        db.close()

    response = client.post("/auth/login", data={"username": "testadmin", "password": "adminpass"})
    assert response.status_code == 200, f"Login failed: {response.json()}"
    return response.json()["access_token"]

@pytest.fixture(scope="module")
def user_token(client):
    from student_service import StudentService
    service = StudentService(db_url=TEST_DB)
    db = service.SessionLocal()
    try:
        service.create_user(db, "testuser", "userpass", is_readonly=True)
    except ValueError:
        pass
    finally:
        db.close()

    response = client.post("/auth/login", data={"username": "testuser", "password": "userpass"})
    assert response.status_code == 200, f"Login failed: {response.json()}"
    return response.json()["access_token"]