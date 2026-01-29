from typing import List
import decimal
from sqlalchemy import String, Integer, DECIMAL, ForeignKeyConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


# 商品信息表
class SkuInfo(Base):
    __tablename__ = 'sku_info'
    __table_args__ = (
        ForeignKeyConstraint(['sku_category'], ['product_category.product_category'], name='sku_info_ibfk_1'),
        Index('sku_category', 'sku_category'),
        {'comment': '商品信息表'}
    )

    sku_id: Mapped[str] = mapped_column(String(50), primary_key=True, comment='商品ID')
    sku_name: Mapped[str] = mapped_column(String(100), nullable=False, comment='商品名称')
    sku_price: Mapped[decimal.Decimal] = mapped_column(DECIMAL(10, 2), nullable=False, comment='商品单价')
    sku_category: Mapped[str] = mapped_column(String(20), nullable=False, comment='商品类别')
    sku_count: Mapped[int] = mapped_column(Integer, nullable=False, comment='商品库存')

    product_category: Mapped['ProductCategory'] = relationship('ProductCategory', back_populates='sku_info')
    order_detail: Mapped[List['OrderDetail']] = relationship('OrderDetail', back_populates='sku')
