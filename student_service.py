import csv
from typing import List, Optional
from sqlalchemy import create_engine, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
from models import Base, Student, User
from auth import get_password_hash, get_user_by_username

class StudentService:
    def __init__(self, db_url='sqlite:///students.db'):
        self.engine = create_engine(
            db_url,
            connect_args={"check_same_thread": False}
        )
        Base.metadata.create_all(self.engine)
        self.SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)

    def get_db(self):
        db = self.SessionLocal()
        try:
            yield db
        finally:
            db.close()

    # --- CRUD-методы ---

    def create_student(self, db, last_name: str, first_name: str, faculty: str, course: str, grade: float) -> Student:
        student = Student(
            last_name=last_name,
            first_name=first_name,
            faculty=faculty,
            course=course,
            grade=grade
        )
        db.add(student)
        db.commit()
        db.refresh(student)
        return student

    def get_student(self, db, student_id: int) -> Optional[Student]:
        return db.query(Student).filter(Student.id == student_id).first()

    def get_all_students(self, db) -> List[Student]:
        return db.query(Student).all()

    def update_student(self, db, student_id: int, **kwargs) -> Optional[Student]:
        student = self.get_student(db, student_id)
        if not student:
            return None
        for key, value in kwargs.items():
            if value is not None:
                setattr(student, key, value)
        db.commit()
        db.refresh(student)
        return student

    def delete_student(self, db, student_id: int) -> bool:
        student = self.get_student(db, student_id)
        if not student:
            return False
        db.delete(student)
        db.commit()
        return True
# --- User management ---
    def create_user(self, db, username: str, password: str, is_readonly: bool = True) -> User:
        if get_user_by_username(db, username):
            raise ValueError("User already exists")
        hashed = get_password_hash(password)
        user = User(username=username, hashed_password=hashed, is_readonly=is_readonly)
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    
    def load_from_csv_background(self, csv_path: str):
        """Фоновая функция для загрузки CSV (вызывается из BackgroundTasks)"""
        db = self.SessionLocal()
        try:
            self.load_from_csv(csv_path, db=db)  # передаём сессию
        finally:
            db.close()

    def load_from_csv(self, csv_path: str, db=None):
        close_later = False
        if db is None:
            db = self.SessionLocal()
            close_later = True
        try:
            with open(csv_path, newline='', encoding='utf-8') as csvfile:
                reader = csv.DictReader(csvfile)
                for row in reader:
                    student = Student(
                        last_name=row['Фамилия'].strip(),
                        first_name=row['Имя'].strip(),
                        faculty=row['Факультет'].strip(),
                        course=row['Курс'].strip(),
                        grade=float(row['Оценка'])
                    )
                    db.add(student)
                db.commit()
            print(f"✅ Данные загружены из {csv_path}")
        finally:
            if close_later:
                db.close()

    def get_students_by_faculty(self, db, faculty_name: str):
        return db.query(Student).filter(Student.faculty == faculty_name).all()

    def get_unique_courses(self, db):
        return [c[0] for c in db.query(Student.course).distinct().all()]

    def get_average_grade_by_faculty(self, db, faculty_name: str):
        avg = db.query(func.avg(Student.grade)).filter(Student.faculty == faculty_name).scalar()
        return round(avg, 2) if avg else None

    def get_students_by_course_with_low_grade(self, db, course_name: str, threshold=30):
        return db.query(Student).filter(Student.course == course_name, Student.grade < threshold).all()
    def delete_students_by_ids(self, student_ids: list):
        """Фоновое удаление студентов по списку ID"""
        db = self.SessionLocal()
        try:
            db.query(Student).filter(Student.id.in_(student_ids)).delete(synchronize_session=False)
            db.commit()
            print(f"✅ Удалено {len(student_ids)} студентов")
        finally:
            db.close()