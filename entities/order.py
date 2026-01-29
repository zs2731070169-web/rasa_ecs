import datetime
from typing import List, Optional
import decimal
from sqlalchemy import String, Integer, DECIMAL, ForeignKeyConstraint, Index, text, TIMESTAMP
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .association_tables import t_order_logistics
from .base import Base


# 订单表
class OrderInfo(Base):
    __tablename__ = 'order_info'
    __table_args__ = (
        ForeignKeyConstraint(['order_status'], ['order_status.order_status'], name='order_info_ibfk_3'),
        ForeignKeyConstraint(['receive_id'], ['receive_info.receive_id'], name='order_info_ibfk_2'),
        ForeignKeyConstraint(['user_id'], ['user_info.user_id'], name='order_info_ibfk_1'),
        Index('order_status', 'order_status'),
        Index('receive_id', 'receive_id'),
        Index('user_id', 'user_id'),
        {'comment': '订单表'}
    )

    order_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='订单ID')
    create_time: Mapped[datetime.datetime] = mapped_column(TIMESTAMP, nullable=False, comment='创建时间')
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='用户ID')
    receive_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='收货信息ID')
    order_status: Mapped[str] = mapped_column(String(20), nullable=False, comment='订单状态')
    payment_time: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP, comment='支付时间')
    delivered_time: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP, comment='签收时间')
    complete_time: Mapped[Optional[datetime.datetime]] = mapped_column(TIMESTAMP, comment='完成时间')

    logistics: Mapped[List['Logistics']] = relationship('Logistics', secondary=t_order_logistics,
                                                        back_populates='order')

    receive: Mapped['ReceiveInfo'] = relationship('ReceiveInfo', back_populates='order_info')
    user: Mapped['UserInfo'] = relationship('UserInfo', back_populates='order_info')
    order_detail: Mapped[List['OrderDetail']] = relationship('OrderDetail', back_populates='order')


# 订单明细表
class OrderDetail(Base):
    __tablename__ = 'order_detail'
    __table_args__ = (
        ForeignKeyConstraint(['order_id'], ['order_info.order_id'], name='order_detail_ibfk_2'),
        ForeignKeyConstraint(['sku_id'], ['sku_info.sku_id'], name='order_detail_ibfk_1'),
        Index('order_id', 'order_id'),
        Index('sku_id', 'sku_id'),
        {'comment': '订单明细表'}
    )

    order_detail_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='订单明细ID')
    order_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='订单ID')
    sku_id: Mapped[str] = mapped_column(String(50), nullable=False, comment='商品ID')
    sku_name: Mapped[str] = mapped_column(String(100), nullable=False, comment='商品名称')
    sku_count: Mapped[int] = mapped_column(Integer, nullable=False, comment='商品数量')
    total_amount: Mapped[decimal.Decimal] = mapped_column(DECIMAL(10, 2), nullable=False, comment='总计金额')
    final_amount: Mapped[decimal.Decimal] = mapped_column(DECIMAL(10, 2), nullable=False, comment='实付金额')
    discount_amount: Mapped[Optional[decimal.Decimal]] = mapped_column(DECIMAL(10, 2), server_default=text("'0.00'"),
                                                                       comment='优惠金额')

    order: Mapped['OrderInfo'] = relationship('OrderInfo', back_populates='order_detail')
    sku: Mapped['SkuInfo'] = relationship('SkuInfo', back_populates='order_detail')
    postsale: Mapped[List['Postsale']] = relationship('Postsale', back_populates='order_detail')


# 订单状态表
class OrderStatus(Base):
    __tablename__ = 'order_status'
    __table_args__ = {'comment': '订单状态表'}

    order_status: Mapped[str] = mapped_column(String(20), primary_key=True, comment='订单状态')
    status_code: Mapped[Optional[int]] = mapped_column(Integer, comment='状态码')
