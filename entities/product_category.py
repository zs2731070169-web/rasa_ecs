from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base


# 商品类别
class ProductCategory(Base):
    __tablename__ = 'product_category'
    __table_args__ = {'comment': '商品类别表'}

    product_category: Mapped[str] = mapped_column(String(20), primary_key=True, comment='商品类别')

    postsale_reason: Mapped[list['PostsaleReason']] = relationship('PostsaleReason', back_populates='product_category_')
    sku_info: Mapped[list['SkuInfo']] = relationship('SkuInfo', back_populates='product_category')
