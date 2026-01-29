from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


# 区域表
class Region(Base):
    __tablename__ = 'region'
    __table_args__ = {'comment': '区域表'}

    province: Mapped[str] = mapped_column(String(20), primary_key=True, comment='省')
    city: Mapped[str] = mapped_column(String(20), primary_key=True, comment='市')
    district: Mapped[str] = mapped_column(String(20), primary_key=True, comment='区')

    receive_info: Mapped[list['ReceiveInfo']] = relationship('ReceiveInfo', back_populates='region')
