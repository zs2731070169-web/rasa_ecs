from typing import List, Optional
import datetime
import decimal
from sqlalchemy import String, TIMESTAMP, DECIMAL, Enum, ForeignKeyConstraint, Index, text, Integer
from sqlalchemy.dialects.mysql import TINYINT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base
from .association_tables import t_postsale_logistics


# 售后表
class Postsale(Base):
    __tablename__ = 'postsale'
    __table_args__ = (
        ForeignKeyConstraint(['order_detail_id'], ['order_detail.order_detail_id'], name='postsale_ibfk_2'),
        ForeignKeyConstraint(['postsale_status'], ['postsale_status.postsale_status'], name='postsale_ibfk_3'),
        ForeignKeyConstraint(['receive_id'], ['receive_info.receive_id'], name='postsale_ibfk_1'),
        Index('order_detail_id', 'order_detail_id'),
        Index('postsale_status', 'postsale_status'),
        Index('receive_id', 'receive_id'),
        {'comment': '售后表'}
    )

    postsale_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='售后ID')
    create_time: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, nullable=False, comment='创建时间')
    order_detail_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='订单明细ID')
    postsale_reason: Mapped[str] = mapped_column(String(500), nullable=False, comment='售后原因')
    postsale_status: Mapped[str] = mapped_column(String(20), nullable=False, comment='售后状态')
    receive_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货信息ID')
    complete_time: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP, comment='完成时间')
    refund_amount: Mapped[Optional[decimal.Decimal]] = mapped_column(DECIMAL(10, 2), server_default=text("'0.00'"),
                                                                     comment='退款金额')
    postsale_type: Mapped[Optional[str]] = mapped_column(Enum('退款', '退货', '换货'), comment='售后类型')

    logistics: Mapped[List['Logistics']] = relationship('Logistics', secondary=t_postsale_logistics,
                                                        back_populates='postsale')
    order_detail: Mapped['OrderDetail'] = relationship('OrderDetail', back_populates='postsale')
    postsale_status_: Mapped['PostsaleStatus'] = relationship('PostsaleStatus', back_populates='postsale')
    receive: Mapped['ReceiveInfo'] = relationship('ReceiveInfo', back_populates='postsale')


# 售后原因表
class PostsaleReason(Base):
    __tablename__ = 'postsale_reason'
    __table_args__ = (
        ForeignKeyConstraint(['product_category'], ['product_category.product_category'],
                             name='postsale_reason_ibfk_1'),
        Index('product_category', 'product_category'),
        {'comment': '售后原因表'}
    )

    postsale_reason: Mapped[str] = mapped_column(String(100), primary_key=True, comment='售后原因')
    product_category: Mapped[Optional[str]] = mapped_column(String(20), comment='商品类别')

    product_category_: Mapped[Optional['ProductCategory']] = relationship('ProductCategory',
                                                                          back_populates='postsale_reason')


# 售后状态表
class PostsaleStatus(Base):
    __tablename__ = 'postsale_status'
    __table_args__ = {'comment': '售后状态表'}

    postsale_status: Mapped[str] = mapped_column(String(20), primary_key=True, comment='售后状态')
    is_refund: Mapped[int] = mapped_column(TINYINT(1), nullable=False, comment='是否退款')
    is_return: Mapped[int] = mapped_column(TINYINT(1), nullable=False, comment='是否退货')
    is_exchange: Mapped[int] = mapped_column(TINYINT(1), nullable=False, comment='是否换货')
    status_code: Mapped[int] = mapped_column(Integer, comment='状态码')

    postsale: Mapped[list['Postsale']] = relationship('Postsale', back_populates='postsale_status_')
