# 多对多关联表（无实体类，仅用于relationship的secondary参数）
from sqlalchemy import Column, String, ForeignKeyConstraint, Index, Table
from .base import Base

# 订单与物流关联表
t_order_logistics = Table(
    'order_logistics', Base.metadata,
    Column('order_id', String(50), primary_key=True, comment='订单ID'),
    Column('logistics_id', String(50), primary_key=True, comment='物流ID'),
    ForeignKeyConstraint(['logistics_id'], ['logistics.logistics_id'], name='order_logistics_ibfk_2'),
    ForeignKeyConstraint(['order_id'], ['order_info.order_id'], name='order_logistics_ibfk_1'),
    Index('logistics_id', 'logistics_id'),
    comment='订单与物流关联表'
)

# 售后与物流关联表
t_postsale_logistics = Table(
    'postsale_logistics', Base.metadata,
    Column('postsale_id', String(50), primary_key=True, comment='售后ID'),
    Column('logistics_id', String(50), primary_key=True, comment='物流ID'),
    ForeignKeyConstraint(['logistics_id'], ['logistics.logistics_id'], name='postsale_logistics_ibfk_2'),
    ForeignKeyConstraint(['postsale_id'], ['postsale.postsale_id'], name='postsale_logistics_ibfk_1'),
    Index('logistics_id', 'logistics_id'),
    comment='售后与物流关联表'
)
