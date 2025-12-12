from fastapi import FastAPI, Depends, HTTPException, status, Request, BackgroundTasks
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import timedelta
from pydantic import BaseModel

from models import Student, User
from schemas import (
    StudentCreate, StudentUpdate, StudentResponse,
    UserCreate, Token, TokenData
)
from student_service import StudentService
from auth import (
    authenticate_user, create_access_token, create_refresh_token,
    decode_token, get_user_by_username
)
from cache import cache_get, cache_set, cache_key_from_request
import json
import os

# Инициализация сервиса
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///students.db")
student_service = StudentService(db_url=DATABASE_URL)

app = FastAPI(title="Student Management API with Auth", version="1.0")

# OAuth2 схема (для заголовка Authorization: Bearer ...)
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")

# Зависимость для получения сессии БД
def get_db():
    db_gen = student_service.get_db()
    db = next(db_gen)
    try:
        yield db
    finally:
        db.close()

# Зависимость: текущий пользователь из токена

def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> TokenData:
    payload = decode_token(token)
    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="Access token required")
    user_id = payload.get("user_id")
    username = payload.get("username")
    is_readonly = payload.get("is_readonly", True)
    if not user_id or not username:
        raise HTTPException(status_code=401, detail="Invalid token data")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return TokenData(user_id=user.id, username=user.username, is_readonly=user.is_readonly)

# Зависимость: требует прав на запись
def require_write_access(current_user: TokenData = Depends(get_current_user)):
    if current_user.is_readonly:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Только чтение разрешено для этого пользователя"
        )


# === Эндпоинты авторизации ===

@app.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(user: UserCreate, db: Session = Depends(get_db)):
    try:
        student_service.create_user(db, user.username, user.password, is_readonly=True)
        return {"message": "Пользователь успешно зарегистрирован"}
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

@app.post("/auth/login", response_model=Token)
def login(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Неверное имя пользователя или пароль",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(
        data={
            "user_id": user.id,
            "username": user.username,
            "is_readonly": user.is_readonly
        },
        expires_delta=timedelta(minutes=30)
    )
    refresh_token = create_refresh_token(
        data={"user_id": user.id, "username": user.username}
    )
    return {"access_token": access_token, "refresh_token": refresh_token}

class RefreshTokenRequest(BaseModel):
    refresh_token: str

@app.post("/auth/refresh", response_model=Token)
def refresh_token(request: RefreshTokenRequest, db: Session = Depends(get_db)):
    refresh_token = request.refresh_token
    payload = decode_token(refresh_token)
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=400, detail="Invalid refresh token")
    user_id = payload.get("user_id")
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    new_access = create_access_token(
        data={"user_id": user.id, "username": user.username, "is_readonly": user.is_readonly},
        expires_delta=timedelta(minutes=30)
    )
    return {"access_token": new_access, "refresh_token": refresh_token}

# === Корень (удалить 404 при открытии / )===
@app.get("/")
def root():
    return {"message": "Student API with Auth. Docs: /docs"}

# === Эндпоинт: загрузка CSV (фон) ===
@app.post("/students/load-csv")
def load_csv_background(
    csv_path: str,
    background_tasks: BackgroundTasks,
    current_user: TokenData = Depends(require_write_access)
):
    background_tasks.add_task(student_service.load_from_csv_background, csv_path)
    return {"message": f"Загрузка из {csv_path} запущена в фоне"}

# === Эндпоинт: массовое удаление (фон) ===
class DeleteStudentsRequest(BaseModel):
    student_ids: List[int]

@app.post("/students/delete-batch")
def delete_students_batch(
    request: DeleteStudentsRequest,
    background_tasks: BackgroundTasks,
    current_user: TokenData = Depends(require_write_access)
):
    background_tasks.add_task(student_service.delete_students_by_ids, request.student_ids)
    return {"message": f"Удаление {len(request.student_ids)} записей запущено в фоне"}

# === CRUD Students (защищены) ===

@app.post("/students/", response_model=StudentResponse, status_code=status.HTTP_201_CREATED)
def create_student(
    student: StudentCreate,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(require_write_access)
):
    return student_service.create_student(db, **student.model_dump())

@app.get("/students/", response_model=List[StudentResponse])
def read_all_students(
    request: Request,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user)
):
    cache_key = cache_key_from_request(request)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached
    
    result = student_service.get_all_students(db)
    cache_set(cache_key, [s.__dict__ for s in result])
    return result

@app.get("/students/{student_id}", response_model=StudentResponse)
def read_student(
    student_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user)
):
    cache_key = cache_key_from_request(request)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    student = student_service.get_student(db, student_id)
    if not student:
        raise HTTPException(status_code=404, detail="Student not found")
    cache_set(cache_key, student.__dict__)
    return student

@app.put("/students/{student_id}", response_model=StudentResponse)
def update_student(
    student_id: int,
    student_update: StudentUpdate,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(require_write_access)
):
    updated = student_service.update_student(db, student_id, **student_update.model_dump(exclude_unset=True))
    if not updated:
        raise HTTPException(status_code=404, detail="Student not found")
    return updated

@app.delete("/students/{student_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_student(
    student_id: int,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(require_write_access)
):
    success = student_service.delete_student(db, student_id)
    if not success:
        raise HTTPException(status_code=404, detail="Student not found")
    return

app.get("/students/faculty/{faculty_name}", response_model=List[StudentResponse])
def students_by_faculty(
    faculty_name: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user)
):
    cache_key = cache_key_from_request(request)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    result = student_service.get_students_by_faculty(db, faculty_name)
    cache_set(cache_key, [s.__dict__ for s in result])
    return result

@app.get("/courses/unique")
def unique_courses(
    request: Request,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user)
):
    cache_key = cache_key_from_request(request)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    result = student_service.get_unique_courses(db)
    cache_set(cache_key, result)
    return result

@app.get("/faculty/{faculty_name}/average")
def average_grade(
    faculty_name: str,
    request: Request,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user)
):
    cache_key = cache_key_from_request(request)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    avg = student_service.get_average_grade_by_faculty(db, faculty_name)
    if avg is None:
        raise HTTPException(status_code=404, detail="Faculty not found")
    result = {"faculty": faculty_name, "average_grade": avg}
    cache_set(cache_key, result)
    return result

@app.get("/students/course/{course_name}/low")
def low_grade_students(
    course_name: str,
    request: Request,
    threshold: float = 30,
    db: Session = Depends(get_db),
    current_user: TokenData = Depends(get_current_user)    
):
    cache_key = cache_key_from_request(request)
    cached = cache_get(cache_key)
    if cached is not None:
        return cached

    result = student_service.get_students_by_course_with_low_grade(db, course_name, threshold)
    cache_set(cache_key, [s.__dict__ for s in result])
    return result

#  === Вспомогательная функция для кеширования GET-запросов ===
def cached_endpoint(expire: int = 300):
    def wrapper(func):
        async def inner(request: Request, *args, **kwargs):
            cache_key = cache_key_from_request(request)
            cached = cache_get(cache_key)
            if cached is not None:
                return cached

            # Выполняем функцию
            result = func(*args, **kwargs, request=request)

            # Кешируем результат
            if isinstance(result, list):
                cache_set(cache_key, [r.dict() if hasattr(r, 'dict') else r for r in result], expire)
            elif hasattr(result, 'dict'):
                cache_set(cache_key, result.dict(), expire)
            else:
                cache_set(cache_key, result, expire)

            return result
        return inner
    return wrapper
