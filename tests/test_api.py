import pytest
from fastapi.testclient import TestClient

# Эндпоинты для тестирования:
# 1. POST /auth/login
# 2. POST /students/ (создание)
# 3. GET /students/ (чтение)
# 4. DELETE /students/{id} (удаление)
# 5. POST /students/load-csv (фоновая загрузка)

def test_login_success(client):
    """Успешный вход"""
    from student_service import StudentService
    service = StudentService(db_url="sqlite:///./test.db")
    db = service.SessionLocal()
    try:
        service.create_user(db, "testadmin", "adminpass", is_readonly=False)
    except ValueError:
        pass
    finally:
        db.close()
            
    response = client.post("/auth/login", data={"username": "testadmin", "password": "adminpass"})
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"

def test_login_invalid_credentials(client):
    """Неверный пароль"""
    response = client.post("/auth/login", data={"username": "testadmin", "password": "wrong"})
    assert response.status_code == 401
    assert "detail" in response.json()

def test_create_student_success(client, admin_token):
    """Создание студента админом — успешно"""
    headers = {"Authorization": f"Bearer {admin_token}"}
    student_data = {
        "last_name": "Иванов",
        "first_name": "Иван",
        "faculty": "ФПМИ",
        "course": "Мат. Анализ",
        "grade": 85.0
    }
    response = client.post("/students/", json=student_data, headers=headers)
    assert response.status_code == 201
    data = response.json()
    assert data["last_name"] == "Иванов"
    assert "id" in data

def test_create_student_forbidden_for_readonly(client, user_token):
    """Пользователь с правами только на чтение не может создавать"""
    headers = {"Authorization": f"Bearer {user_token}"}
    student_data = {
        "last_name": "Петров",
        "first_name": "Пётр",
        "faculty": "АВТФ",
        "course": "Физика",
        "grade": 70.0
    }
    response = client.post("/students/", json=student_data, headers=headers)
    assert response.status_code == 403
    assert response.json()["detail"] == "Только чтение разрешено для этого пользователя"

def test_get_students_success(client, user_token):
    """Чтение студентов — разрешено даже readonly-пользователю"""
    headers = {"Authorization": f"Bearer {user_token}"}
    response = client.get("/students/", headers=headers)
    assert response.status_code == 200
    assert isinstance(response.json(), list)

def test_get_students_unauthorized(client):
    """Попытка чтения без токена — 401"""
    response = client.get("/students/")
    assert response.status_code == 401

def test_delete_student_success(client, admin_token):
    """Удаление студента админом"""
    # Сначала создадим студента
    headers = {"Authorization": f"Bearer {admin_token}"}
    student_data = {"last_name": "Сидоров", "first_name": "Алексей", "faculty": "РЭФ", "course": "Информатика", "grade": 90}
    create_resp = client.post("/students/", json=student_data, headers=headers)
    student_id = create_resp.json()["id"]

    # Удалим
    del_resp = client.delete(f"/students/{student_id}", headers=headers)
    assert del_resp.status_code == 204

def test_delete_student_forbidden_for_readonly(client, user_token):
    """Пользователь без прав не может удалять"""
    # Создадим студента через админа (в другом тесте или фикстуре)
    # Для простоты — попробуем удалить несуществующий, но с правами
    headers = {"Authorization": f"Bearer {user_token}"}
    response = client.delete("/students/999999", headers=headers)
    assert response.status_code == 403

def test_load_csv_background_success(client, admin_token):
    """Запуск фоновой загрузки CSV — успешно (файл существует)"""
    headers = {"Authorization": f"Bearer {admin_token}"}
    response = client.post("/students/load-csv?csv_path=students.csv", headers=headers)
    # Даже если файла нет — эндпоинт возвращает 200, потому что задача фоновая
    assert response.status_code == 200
    assert "запущена в фоне" in response.json()["message"]

def test_load_csv_background_unauthorized(client):
    """Попытка загрузки без токена — 401"""
    response = client.post("/students/load-csv?csv_path=students.csv")
    assert response.status_code == 401