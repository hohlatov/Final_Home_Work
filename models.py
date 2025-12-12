from sqlalchemy import create_engine, Column, Integer, String, Boolean, Float
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass

class Student(Base):
    __tablename__ = 'students'

    id = Column(Integer, primary_key=True, autoincrement=True)
    last_name = Column(String, nullable=False)      
    first_name = Column(String, nullable=False)     
    faculty = Column(String, nullable=False)        
    course = Column(String, nullable=False)         
    grade = Column(Float, nullable=False)        

class User(Base):
    __tablename__ = 'users'

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    is_readonly = Column(Boolean, default=True)  # True = только чтение