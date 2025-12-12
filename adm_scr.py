from student_service import StudentService

db = StudentService().SessionLocal()
try:
    service = StudentService()
    service.create_user(db, "admin", "password", is_readonly=False)
    print("Succesful")
except Exception as e:
    print("Error")

finally:
    db.close()