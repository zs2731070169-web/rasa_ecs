# 公共基础类，统一继承DeclarativeBase（SQLAlchemy 2.0+ 规范）
from sqlalchemy.orm import DeclarativeBase

class Base(DeclarativeBase):
    pass