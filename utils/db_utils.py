from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

db_host = "localhost"
db_port = 3306
db_name = "ecs"
db_user_name = "root"
db_password = "123456"
url = f"mysql+pymysql://{db_user_name}:{db_password}@{db_host}:{db_port}/{db_name}?charset=utf8"

# 创建数据库引擎
engin = create_engine(
    url=url,
    echo=True,  # 输出sql日志
    pool_size=10,  # 连接池大小（默认为5）
    max_overflow=20,  # 最大连接数（默认是10）
    pool_timeout=30,  # 连接超时时间（默认是30）
    pool_recycle=3600,  # 空闲连接回收时间 单位是秒 -1永不回收
    pool_pre_ping=True,  # 检查连接是否可用（默认为False）
)

# 创建session工厂
SessionFactory = sessionmaker(
    bind=engin,  # 指定数据库连接引擎
    expire_on_commit=False,  # 是否执行提交之后让当前session失效（默认是True）
    class_=Session,  # 使用默认Session类
    autoflush=True,  # 在每次执行查询之前，会自动先将当前会话未提交的数据同步到数据库（默认是True）
    autocommit=False,  # 关闭自动提交（默认是False）
)
