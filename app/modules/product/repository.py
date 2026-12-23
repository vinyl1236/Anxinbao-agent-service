from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.product.models import Product

#Repository = 专门负责和数据库打交道的类
class ProductRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def find_by_category(
        self,
        category: str | None = None,
    ) -> list[Product]:
        # 1.组装查询条件
        # 1.1.默认只查询active状态的产品
        conditions = [Product.status == "active"]
        # 1.2.如果有category，则添加category过滤
        if category:
            conditions.append(Product.category == category)

        # 2.查询产品列表
        products = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(Product.id.asc())
        )
        return products.all()

    async def find_candidates(
        self,
        categories: list[str],
        premium_min: Decimal | None = None,
    ) -> list[Product]:
        """按险种批量查询可推荐的产品（只取 active 状态）。

        返回结果按「险种 + 最低保费升序」排好序，方便上层直接按险种截取前 N 个。
        """
        # 1.组装查询条件：状态 + 险种
        conditions = [
            Product.status == "active",
            Product.category.in_(categories),
        ]
        # 1.1.premium_min 表示用户能接受的保费上限，只保留「最低保费不超过它」的产品
        if premium_min is not None:
            conditions.append(Product.min_premium <= premium_min)

        # 2.查询：同一险种内保费低的排前面，没填保费的排最后
        products = await self.session.scalars(
            select(Product)
            .where(*conditions)
            .order_by(
                Product.category.asc(),
                Product.min_premium.asc().nulls_last(),
                Product.id.asc(),
            )
        )
        return list(products.all())