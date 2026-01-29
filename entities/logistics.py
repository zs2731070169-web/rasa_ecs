from typing import Optional, List
import datetime
from sqlalchemy import String, TIMESTAMP, Enum, Index, ForeignKeyConstraint, BigInteger
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .association_tables import t_order_logistics, t_postsale_logistics



# 物流投诉记录
class LogisticsComplaintsRecord(Base):
    __tablename__ = 'logistics_complaints_record'
    __table_args__ = (
        ForeignKeyConstraint(['logistics_id'], ['logistics.logistics_id'], name='logistics_complaints_record_ibfk_2'),
        ForeignKeyConstraint(['user_id'], ['user_info.user_id'], name='logistics_complaints_record_ibfk_1'),
        Index('logistics_id', 'logistics_id'),
        Index('user_id', 'user_id'),
        {'comment': '物流投诉记录表'}
    )

    record_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, comment='投诉记录ID')
    logistics_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='物流ID')
    logistics_complaint: Mapped[str] = mapped_column(String(500), nullable=False, comment='物流投诉内容')
    complaint_time: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, nullable=False, comment='投诉时间')
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='用户ID')

    logistics: Mapped['Logistics'] = relationship('Logistics', back_populates='logistics_complaints_record')
    user: Mapped['UserInfo'] = relationship('UserInfo', back_populates='logistics_complaints_record')


# 物流
class Logistics(Base):
    __tablename__ = 'logistics'
    __table_args__ = {'comment': '物流表'}

    logistics_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='物流ID')
    create_time: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, nullable=False, comment='创建时间')
    delivered_time: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP, comment='签收时间')
    logistics_tracking: Mapped[Optional[str]] = mapped_column(String(500), comment='物流明细')
    logistics_category: Mapped[Optional[str]] = mapped_column(Enum('退货', '换货退货', '换货发货'), comment='物流类别')

    # 多对多关联（引用关联表，back_populates对应关联实体的属性）
    order: Mapped[List['OrderInfo']] = relationship('OrderInfo', secondary=t_order_logistics, back_populates='logistics')
    postsale: Mapped[List['Postsale']] = relationship('Postsale', secondary=t_postsale_logistics,
                                                    back_populates='logistics')
    # 一对多关联
    logistics_complaints_record: Mapped[List[LogisticsComplaintsRecord]] = relationship('LogisticsComplaintsRecord',
                                                                                        back_populates='logistics')


# 物流公司
class LogisticsCompany(Base):
    __tablename__ = 'logistics_company'
    __table_args__ = {'comment': '物流公司表'}

    company_name: Mapped[str] = mapped_column(String(20), primary_key=True, comment='物流公司名称')


# 物流投诉
class LogisticsComplaint(Base):
    __tablename__ = 'logistics_complaint'
    __table_args__ = {'comment': '物流投诉内容对照表'}

    logistics_status: Mapped[str] = mapped_column(String(20), primary_key=True, comment='物流状态')
    logistics_complaint: Mapped[str] = mapped_column(String(100), primary_key=True, comment='物流投诉内容')
