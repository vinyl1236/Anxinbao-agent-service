from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.product.models import Product
from app.modules.product.repository import ProductRepository
from app.modules.product.schemas import ProductResponse

class ProductService:
    def __init__(self, session: AsyncSession):
        self.session = session
        #Repository = 专门负责和数据库打交道的类
        self.repository = ProductRepository(session)

    async def list_products(
        self,
        category: str | None = None,
    ) -> list[Product]:
        return await self.repository.find_by_category(category)

    async def list_candidates(
        self,
        categories: list[str],
        premium_min: Decimal | None = None,
        limit_per_category: int = 5,
    ) -> list[Product]:
        """查询候选产品，每个险种最多返回 limit_per_category 个（保费低的优先）。"""
        # 1.仓库层已经把「险种 + 最低保费升序」排好了
        products = await self.repository.find_candidates(categories, premium_min)

        # 2.按险种分组（分组后组内顺序仍然是保费从低到高）
        grouped: dict[str, list[Product]] = {}
        for product in products:
            grouped.setdefault(product.category, []).append(product)

        # 3.每个险种只保留前 N 个
        limit = max(limit_per_category, 0)
        return [
            product
            for items in grouped.values()
            for product in items[:limit]
        ]