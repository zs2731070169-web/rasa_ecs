from typing import List
from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


# 用户信息表
class UserInfo(Base):
    __tablename__ = 'user_info'
    __table_args__ = {'comment': '用户信息表'}

    user_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='用户ID')

    # 一对多关联（back_populates对应关联实体的属性）
    logistics_complaints_record: Mapped[List['LogisticsComplaintsRecord']] = relationship('LogisticsComplaintsRecord',
                                                                                          back_populates='user')
    receive_info: Mapped[List['ReceiveInfo']] = relationship('ReceiveInfo', back_populates='user')
    order_info: Mapped[List['OrderInfo']] = relationship('OrderInfo', back_populates='user')
