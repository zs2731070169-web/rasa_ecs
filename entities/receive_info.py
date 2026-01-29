from typing import List
from sqlalchemy import String, ForeignKeyConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


# 收货信息
class ReceiveInfo(Base):
    __tablename__ = 'receive_info'
    __table_args__ = (
        ForeignKeyConstraint(['receive_province', 'receive_city', 'receive_district'],
                             ['region.province', 'region.city', 'region.district'], name='receive_info_ibfk_2'),
        ForeignKeyConstraint(['user_id'], ['user_info.user_id'], name='receive_info_ibfk_1'),
        Index('receive_province', 'receive_province', 'receive_city', 'receive_district'),
        Index('user_id', 'user_id', 'receiver_name', 'receiver_phone', 'receive_province', 'receive_city',
              'receive_district', 'receive_street_address', unique=True),
        {'comment': '收货信息表'}
    )

    receive_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='收货信息ID')
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='用户ID')
    receiver_name: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货人姓名')
    receiver_phone: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货人电话')
    receive_province: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货省')
    receive_city: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货市')
    receive_district: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货区')
    receive_street_address: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货详细地址')

    region: Mapped['Region'] = relationship('Region', back_populates='receive_info')
    user: Mapped['UserInfo'] = relationship('UserInfo', back_populates='receive_info')
    order_info: Mapped[List['OrderInfo']] = relationship('OrderInfo', back_populates='receive')
    postsale: Mapped[List['Postsale']] = relationship('Postsale', back_populates='receive')
