"""
Products step of new subcommand.
"""

import logging
import re
from dataclasses import dataclass
from typing import ClassVar

from sqlalchemy import inspect, select
from sqlalchemy.sql.functions import count
from typing_extensions import override

from ....matcher.product import ProductMatcher
from ....models.base import Price, Quantity
from ....models.product import Product
from ....models.receipt import ProductItem
from .base import DatabaseStep, Option, Pairs, ResultMeta, ReturnToMenu
from .meta import Option as MetaOption, ProductMeta

LOGGER = logging.getLogger(__name__)


@dataclass
class Products(DatabaseStep):
    """
    Step to add products.
    """

    matcher: ProductMatcher
    PROMPT: ClassVar[str] = (
        f"Quantity (empty or {Option.STOP} to end products, "
        f"{Option.HELP} to menu, {Option.CANCEL} cancels)"
    )

    @override
    def run(self) -> ResultMeta:
        self.matcher.discounts = bool(self.receipt.discounts)
        ok = True
        first = True
        while ok:
            ok = self.add_product(first)
            first = False

        return ResultMeta()

    def add_product(self, first: bool = False) -> bool:
        """
        Request fields for a product and add it to the receipt.
        """

        product: Product | None = None
        existing = False
        if self.receipt.products and not first:
            previous = self.receipt.products[-1]
            # Check if the previous product item has a product metadata match
            # If not, we might want to create one right now
            with self.database as session:
                pairs = tuple(
                    self.matcher.find_candidates(
                        session, (previous,), self._get_products_meta(session)
                    )
                )
                product, match_prompt = self._make_meta_prompt(pairs)
            existing = product is not None
            amount = self._make_meta(previous, product, match_prompt)
        else:
            amount = self.input.get_input(self.PROMPT, str)

        if amount in {Option.END, Option.STOP}:
            return False
        if amount == Option.HELP:
            raise ReturnToMenu
        if amount == Option.CANCEL:
            self._remove_previous(existing)
            return True

        try:
            quantity = Quantity(amount)
        except (ValueError, AssertionError):
            LOGGER.exception("Could not validate quantity: %s", amount)
            return True

        label = self.input.get_input(
            f"Label (empty or {Option.CANCEL} cancels)", str, options="products"
        )
        if label in {Option.END, Option.CANCEL}:
            return True

        self._update_suggestions(label)
        price = self.input.get_input(
            "Price (negative cancels)", Price, options="prices"
        )
        if price < 0:
            return True

        discount = self.input.get_input(
            f"Discount indicator ({Option.CANCEL} cancels)",
            str,
            options="discount_indicators",
        )
        if discount != Option.CANCEL:
            position = len(self.receipt.products)
            item = ProductItem(
                quantity=quantity,
                label=label,
                price=price,
                discount_indicator=(discount if discount != "" else None),
                position=position,
                amount=quantity.amount,
                unit=quantity.unit,
            )
            self.receipt.products.append(item)
        return True

    def _update_suggestions(self, label: str) -> None:
        with self.database as session:
            prices = session.scalars(
                select(ProductItem.price)
                .where(ProductItem.label == label)
                .group_by(ProductItem.price)
                .order_by(count())
            )
            discount_indicators: list[str] = [
                str(indicator)
                for indicator in session.scalars(
                    select(ProductItem.discount_indicator)
                    .where(ProductItem.label == label)
                    .where(ProductItem.discount_indicator.is_not(None))
                    .order_by(ProductItem.discount_indicator)
                    .distinct()
                )
            ]
            if not discount_indicators:
                discount_indicators = [
                    indicator.pattern
                    for indicator in self.receipt.shop_meta.discount_indicators
                    if re.escape(indicator.pattern) == indicator.pattern
                ]
            self.input.update_suggestions(
                {
                    "prices": [str(price) for price in prices],
                    "discount_indicators": discount_indicators,
                }
            )

    @staticmethod
    def _overlap_discounts(pairs: Pairs) -> bool:
        discounts: set[str] = set()
        seen: set[Product] = set()
        for pair in pairs:
            labels = {discount.label for discount in pair[0].discounts}
            if not discounts.isdisjoint(labels) and (
                (generic := pair[0].generic) is None
                or labels != {discount.label for discount in generic.discounts}
            ):
                return True
            discounts.update(labels)
            seen.add(pair[0])

        return False

    def _make_meta_prompt(self, pairs: Pairs) -> tuple[Product | None, str]:
        match_prompt = "No metadata yet"
        product: Product | None = None
        dedupe = tuple(self.matcher.filter_duplicate_candidates(pairs))
        if dedupe:
            if not self.matcher.discounts and dedupe[0][0].discounts:
                LOGGER.info(
                    "Matched with %r assuming later discounts", dedupe[0][0]
                )
            else:
                LOGGER.info("Matched with %r", dedupe[0][0])

            if dedupe[0][0].generic is None:
                product = self._desessionate(dedupe[0][0])
                match_prompt = "Matched metadata can be augmented"
            else:
                match_prompt = "New metadata accepted, may merge as range"
        elif len(pairs) > 1:
            products = [pair[0] for pair in pairs]
            if self.matcher.discounts or self._overlap_discounts(pairs):
                message = "Multiple metadata matches:"
                log_level = logging.WARNING
            else:
                message = (
                    "Matched with one of the following product metadata items, "
                    "assuming later discounts:"
                )
                log_level = logging.INFO
            self._view_products_meta(
                message,
                products,
                log_level=log_level,
                shared_fields=(),
            )
            match_prompt = "New metadata accepted, may merge to deduplicate"

        return product, match_prompt

    def _desessionate(self, product: Product) -> Product | None:
        desessionated, _ = self.matcher.check_map(product)
        generic = self._get_root_product(
            desessionated if desessionated is not None else product
        )
        return generic if inspect(generic).session is None else None

    def _make_meta(
        self,
        item: ProductItem,
        product: Product | None,
        match_prompt: str,
    ) -> str | Quantity:
        add_product = True
        while add_product:
            meta_prompt = f"{match_prompt}. Next {self.PROMPT.lower()} or key"
            meta = ProductMeta(
                receipt=self.receipt,
                input=self.input,
                database=self.database,
                matcher=self.matcher,
            )
            key = meta.get_choice(
                meta_prompt,
                options=[]
                if product is None
                else [MetaOption.RANGE, MetaOption.SPLIT],
            )
            if (
                key in {MetaOption.END, MetaOption.HELP, MetaOption.CANCEL}
                or key[0].isnumeric()
            ):
                # Quantity (discrete/fraction) or other product item command
                return key

            add_product = meta.add_product(
                item=item, initial_key=key, product=product
            ).loop

        return self.input.get_input(self.PROMPT, str)

    def _remove_previous(self, existing: bool) -> None:
        if self.receipt.products:
            product = self.receipt.products[-1].product
            LOGGER.info(
                "Removing previous product: %r", self.receipt.products[-1]
            )
            self.receipt.products[-1:] = []
            if product is not None and not existing:
                LOGGER.info("Removing new product metadata: %r", product)
                _ = self.matcher.discard_map(self._get_root_product(product))
        else:
            LOGGER.warning("No products on receipt to remove")

    @property
    @override
    def description(self) -> str:
        return "Add products to receipt"
