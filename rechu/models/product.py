"""
Models for product metadata.
"""

import logging
from collections.abc import (
    Collection,
    Hashable,
    Iterable,
    MutableSequence,
    Sequence,
)
from enum import StrEnum
from itertools import zip_longest
from typing import (
    Any,
    cast,
    final,
    overload,
)

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.orm import (
    MappedColumn,
    Relationship,
    mapped_column,
    relationship,
    validates,
)
from sqlalchemy.sql.elements import KeyedColumnElement
from typing_extensions import TypeVar, override

from .base import GTIN, Base, Price, Quantity
from .shop import Shop

T = TypeVar("T")
Indicators = dict[str | Price | None, "PriceMatch"]

LOGGER = logging.getLogger(__name__)

_CASCADE_OPTIONS = "all, delete-orphan"
_PRODUCT_REF = "product.id"


class Indicator(StrEnum):
    """
    Price matcher indicators that are not dates or units.
    """

    MINIMUM = "minimum"
    MAXIMUM = "maximum"


class Match:  # pylint: disable=too-few-public-methods
    """
    Model that matches a field of a product.
    """


MT = TypeVar("MT", bound=Match, default=Match)


class MatchList(MutableSequence[MT]):
    """
    Unique list of match models.
    """

    __emulates__: type[Collection[MT]] = list

    def __init__(
        self,
        items: Sequence[MT] = (),
        *,
        unique_by: tuple[str, ...],
        discriminators: tuple[str, ...] = (),
    ) -> None:
        super().__init__()
        self._unique_by: tuple[str, ...] = unique_by
        self._discriminators: tuple[str, ...] = discriminators
        self._keys: set[tuple[Hashable, ...]] = set()
        self._items: list[MT] = []

        for item in items:
            self.append(item)

    def _key(self, item: MT) -> tuple[Hashable, ...]:
        key = tuple(getattr(item, attr) for attr in self._unique_by)
        if self._discriminators and set(key) == {None}:
            key = tuple(getattr(item, attr) for attr in self._discriminators)

        return key

    def _key_slice(self, index: int | slice) -> set[tuple[Hashable, ...]]:
        match self._items[index]:
            case Match() as model:
                existing = [model]
            case other:
                existing = other

        return {self._key(model) for model in existing}

    @overload
    def __getitem__(self, index: int) -> MT: ...
    @overload
    def __getitem__(self, index: slice) -> MutableSequence[MT]: ...
    @override
    def __getitem__(self, index: int | slice) -> MT | MutableSequence[MT]:
        return self._items[index]

    @overload
    def __setitem__(self, index: int, value: MT) -> None: ...
    @overload
    def __setitem__(self, index: slice, value: Iterable[MT]) -> None: ...
    @override
    def __setitem__(self, index: int | slice, value: MT | Iterable[MT]) -> None:
        self.replace(index, value)

    def replace(self, index: int | slice, value: MT | Iterable[MT]) -> None:
        """
        Replace existing items in the list with new values, taking into account
        the existing keys that would not be replaced.
        """

        values = [value] if isinstance(value, Match) else list(value)
        self._keys -= self._key_slice(index)

        new_values: list[MT] = []
        for item in values:
            key = self._key(item)
            if key not in self._keys:
                self._keys.add(key)
                new_values.append(item)

        match index:
            case int():
                self._items[index : index + 1] = new_values
            case _:
                self._items[index] = new_values

    @overload
    def __delitem__(self, index: int) -> None: ...
    @overload
    def __delitem__(self, index: slice) -> None: ...
    @override
    def __delitem__(self, index: int | slice) -> None:
        self._keys -= self._key_slice(index)
        del self._items[index]

    @override
    def __len__(self) -> int:
        return len(self._items)

    @override
    def insert(self, index: int, value: MT) -> None:
        key = self._key(value)
        if key not in self._keys:
            self._keys.add(key)
            self._items.insert(index, value)

    @override
    def __eq__(self, other: object) -> bool:
        if isinstance(other, (list, MatchList)):
            return list(self) == other

        return False

    @override
    def __repr__(self) -> str:
        return repr(self._items)


@final
class Product(Base):
    # pylint: disable=too-many-instance-attributes
    """
    Product model for metadata.
    """

    __tablename__ = "product"

    id: MappedColumn[int] = mapped_column(primary_key=True, autoincrement=True)
    shop: MappedColumn[str] = mapped_column(ForeignKey("shop.key"))
    shop_meta: Relationship[Shop] = relationship()

    # Matchers
    labels: Relationship[list["LabelMatch"]] = relationship(
        back_populates="product",
        cascade=_CASCADE_OPTIONS,
        passive_deletes=True,
        lazy="selectin",
        order_by="LabelMatch.id",
        collection_class=lambda: MatchList["LabelMatch"](unique_by=("name",)),
    )
    prices: Relationship[list["PriceMatch"]] = relationship(
        back_populates="product",
        cascade=_CASCADE_OPTIONS,
        passive_deletes=True,
        lazy="selectin",
        order_by="PriceMatch.id",
        collection_class=lambda: MatchList["PriceMatch"](
            unique_by=("indicator",), discriminators=("value",)
        ),
    )
    discounts: Relationship[list["DiscountMatch"]] = relationship(
        back_populates="product",
        cascade=_CASCADE_OPTIONS,
        passive_deletes=True,
        lazy="selectin",
        order_by="DiscountMatch.id",
        collection_class=lambda: MatchList["DiscountMatch"](
            unique_by=("label",)
        ),
    )

    # Descriptors
    brand: MappedColumn[str | None] = mapped_column()
    description: MappedColumn[str | None] = mapped_column()

    # Taxonomy
    category: MappedColumn[str | None] = mapped_column()
    type: MappedColumn[str | None] = mapped_column()

    # Trade item properties
    portions: MappedColumn[int | None] = mapped_column()
    weight: MappedColumn[Quantity | None] = mapped_column()
    volume: MappedColumn[Quantity | None] = mapped_column()
    alcohol: MappedColumn[str | None] = mapped_column()

    # Shop-specific and globally unique identifiers
    sku: MappedColumn[str | None] = mapped_column()
    gtin: MappedColumn[GTIN | None] = mapped_column()

    # Product range differentiation
    range: Relationship[list["Product"]] = relationship(
        back_populates="generic",
        cascade=_CASCADE_OPTIONS,
        passive_deletes=True,
        order_by="Product.id",
        lazy="selectin",
        join_depth=2,
    )
    generic_id: MappedColumn[int | None] = mapped_column(
        ForeignKey(_PRODUCT_REF, ondelete="CASCADE")
    )
    generic: Relationship["Product | None"] = relationship(
        back_populates="range",
        remote_side=[id],  # noqa: A003
        lazy="selectin",
        join_depth=2,
    )

    def matchers_equals(self, other: "Product") -> bool:
        """
        Determine whether this product has the exact same label, price and
        discount matchers as the other product.
        """

        if {label.name for label in self.labels} != {
            other_label.name for other_label in other.labels
        } or {discount.label for discount in self.discounts} != {
            other_discount.label for other_discount in other.discounts
        }:
            return False

        prices, plain = self.make_price_indicators()
        other_prices, other_plain = other.make_price_indicators()
        if (
            plain != other_plain
            or prices.keys() != other_prices.keys()
            or any(
                not price.equals(other_prices[key])
                for key, price in prices.items()
            )
        ):
            return False

        try:
            if any(
                not range_product.equals(other_range)
                for range_product, other_range in zip(
                    self.range, other.range, strict=True
                )
            ):
                return False
        except ValueError:
            return False

        return True

    def equals(self, other: "Product") -> bool:
        """
        Determine whether this product has the exact same fields as the other
        product. Primary keys and foreign key IDs are ignored, but fields are
        compared deeply.
        """

        if not self.matchers_equals(other):
            return False

        for column, meta in self.__table__.c.items():
            if (
                not meta.primary_key
                and not meta.foreign_keys
                and getattr(self, column, None) != getattr(other, column, None)
            ):
                return False

        return True

    def clear(self) -> None:
        """
        Remove all matchers, properties, identifiers and range products, but
        not the generic product or its properties that we inherit now.
        """

        self.labels = []
        self.prices = []
        self.discounts = []
        self.range = []
        for column, meta in self.__table__.c.items():
            if cast(bool, meta.nullable) and not meta.foreign_keys:
                setattr(self, column, None)

        # Obtain inherited default properties
        if self.generic is not None:
            _ = self.merge(self.generic)
            self.sku = None
            self.gtin = None

    def replace(self, new: "Product") -> bool:
        """
        Replace all matchers, properties, identifiers and range products with
        those defined in the `new` product, or with the generic product's
        inherited properties; the original generic product is kept.

        Returns whether the new product is not empty.
        """

        self.clear()

        # Clear matchers obtained from generic product in favor of overrides
        if self.generic is not None:
            if new.labels:
                self.labels = []
            if new.prices:
                self.prices = []
            if new.discounts:
                self.discounts = []

        return self.merge(new)

    def copy(self) -> "Product":
        """
        Copy the product.
        """

        copy = Product(shop=self.shop)
        _ = copy.merge(self)
        return copy

    def check_merge(self, other: "Product") -> None:
        """
        Check if the other product is compatible with merging into this product.
        """

        if self.shop != other.shop:
            raise ValueError(
                "Both products must be for the same shop: "
                + f"{self.shop!r} != {other.shop!r}"
            )

        # Check if existing products in range are compatible when merging
        for product_range, other_range in zip(
            self.range, other.range, strict=False
        ):
            product_range.check_merge(other_range)

    def _merge_range(self, other: "Product", replace: bool = True) -> bool:
        changed = False
        if self.generic is None:
            for sub_range, other_range in zip_longest(self.range, other.range):
                if sub_range is None:
                    LOGGER.debug("Adding range product %r", other_range)
                    self.range.append(other_range.copy())
                    changed = True
                elif other_range is not None and sub_range.merge(
                    other_range, replace=replace
                ):
                    LOGGER.debug("Merged range products")
                    changed = True

        return changed

    def _merge_field(
        self,
        column: str,
        values: tuple[T | None, T | None],
        meta: KeyedColumnElement[Any],
        replace: bool = True,
    ) -> bool:
        current, target = values
        if meta.foreign_keys or (current is not None and not replace):
            LOGGER.debug("Not updating field %s (%r)", column, current)
            return False

        if (
            (
                cast(bool, meta.nullable)
                or (meta.primary_key and current is None)
            )
            and target is not None
            and current != target
        ):
            LOGGER.debug(
                "Updating field %s from %r to %r", column, current, target
            )
            setattr(self, column, target)
            return not meta.primary_key

        return False

    def _merge_fields(self, other: "Product", replace: bool = True) -> bool:
        changed = False
        for column, meta in self.__table__.c.items():
            changed = (
                self._merge_field(
                    column,
                    (getattr(self, column, None), getattr(other, column, None)),
                    meta,
                    replace=replace,
                )
                or changed
            )

        return changed

    def _merge_price(
        self,
        other: "Product",
        price: "PriceMatch",
        indicators: Indicators,
        plain: bool,
    ) -> tuple[bool, bool]:
        changed = False
        indicator = price.indicator
        if indicator is None:
            if plain:
                changed = self._merge_price_indicators(
                    PriceMatch(indicator=None, value=Price(price.value)),
                    indicators,
                )
            else:
                # Adjust price to have indicator based on existing indicators
                for adjust in self._adjust_price(price.value, indicators):
                    changed = (
                        self._merge_price_indicators(adjust, indicators)
                        or changed
                    )
        else:
            if plain:
                # Adjust prices to have indicators based on other indicators
                changed = self._adjust_prices(other, indicators)
                plain = False

            changed = self._merge_price_indicators(price, indicators) or changed

        return changed, plain

    @staticmethod
    def _get_price_indicator(price: "PriceMatch") -> tuple[str | Price, bool]:
        indicator: str | None = price.indicator
        if indicator is None:
            return price.value, True

        return indicator, False

    def make_price_indicators(self) -> tuple[Indicators, bool]:
        """
        Retrieve a mapping of price matchers based on either their value or
        indicator, depending on whether they have one, as well as a flag
        indicating whether there are no price matchers with indicators.
        """

        indicators: Indicators = {}
        plain = True
        for price in self.prices:
            key, plain_price = self._get_price_indicator(price)
            indicators[key] = price
            plain = plain and plain_price

        return indicators, plain

    def _merge_price_indicators(
        self, price: "PriceMatch", indicators: Indicators
    ) -> bool:
        indicator = price.indicator
        if indicator in indicators:
            merge = indicators[indicator]
            # Avoid duplicate indicator by merging ranges (if different)
            match (indicator, price.value):
                case (_, merge.value):
                    return False
                case (Indicator.MAXIMUM, _):
                    merge.value = max(merge.value, price.value)
                case (Indicator.MINIMUM, _):
                    merge.value = min(merge.value, price.value)
                case _:
                    LOGGER.warning(
                        "Overriding price matcher %r=%r with %r",
                        indicator,
                        merge.value,
                        price.value,
                    )
                    merge.value = price.value

            return True

        if indicator is not None or price.value not in indicators:
            LOGGER.debug(
                "Adding price matcher %r (indicator: %r not in %r)",
                price.value,
                indicator,
                indicators,
            )
            match = PriceMatch(indicator=indicator, value=Price(price.value))
            self.prices.append(match)
            indicators[self._get_price_indicator(match)[0]] = match
            return True

        return False

    def _adjust_prices(self, other: "Product", indicators: Indicators) -> bool:
        new_prices = (
            self._adjust_price(
                own.value,
                {other.indicator: other for other in other.prices},
            )
            for own in self.prices
        )
        self.prices = []
        indicators.clear()
        changed = False
        for new_price in new_prices:
            for new in new_price:
                changed = (
                    self._merge_price_indicators(new, indicators) or changed
                )
        return changed

    def _adjust_price(
        self, price: Price, indicators: Indicators
    ) -> list["PriceMatch"]:
        price = Price(price)
        if Indicator.MINIMUM in indicators:
            return [
                PriceMatch(
                    indicator=Indicator.MAXIMUM.value
                    if price > indicators[Indicator.MINIMUM].value
                    else Indicator.MINIMUM.value,
                    value=price,
                )
            ]
        if Indicator.MAXIMUM in indicators:
            return [
                PriceMatch(
                    indicator=Indicator.MINIMUM.value
                    if price < indicators[Indicator.MAXIMUM].value
                    else Indicator.MAXIMUM.value,
                    value=price,
                )
            ]

        return [
            PriceMatch(indicator=Indicator.MINIMUM.value, value=price),
            PriceMatch(indicator=Indicator.MAXIMUM.value, value=price),
        ]

    def merge(self, other: "Product", replace: bool = True) -> bool:
        """
        Merge attributes of the other product into this one.

        This replaces values and the primary key in this product, except for the
        shop identifier (which must be the same) and the matchers (where unique
        matchers from the other product are added).

        If the other product is missing a field, then it is not deleted from
        this merged product.

        This is similar to a session merge except no database changes are done
        and the matchers are more deeply merged.

        If `replace` is disabled, then simple property fields that already have
        a value are not changed. Matchers are always updated.

        Returns whether the product has changed, with new matchers or different
        values.
        """

        self.check_merge(other)

        LOGGER.debug("Performing merge into %r from %r", self, other)
        changed = False
        labels = {label.name for label in self.labels}
        for label in other.labels:
            if label.name not in labels:
                LOGGER.debug("Adding label matcher %s", label.name)
                self.labels.append(LabelMatch(name=label.name))
                changed = True

        indicators, plain = self.make_price_indicators()
        for price in other.prices:
            price_changed, plain = self._merge_price(
                other, price, indicators, plain
            )
            changed = changed or price_changed

        discounts = {discount.label for discount in self.discounts}
        for discount in other.discounts:
            if discount.label not in discounts:
                LOGGER.debug("Adding discount matcher %r", discount.label)
                self.discounts.append(DiscountMatch(label=discount.label))
                changed = True

        if self._merge_range(other, replace=replace):
            changed = True

        if self._merge_fields(other, replace=replace):
            changed = True

        LOGGER.debug("Merged products: %r (%r)", changed, self)
        return changed

    def merge_ids(self, other: "Product") -> bool:
        """
        Copy over primary key identifiers from the other product and its
        matchers and range products, under the assumption that the other product
        represents the same product as the current product.
        """

        changed = False
        if self.id != other.id:
            self.id = other.id
            changed = True
        if self.generic_id != other.generic_id:
            self.generic_id = other.generic_id
            changed = True

        labels = {matcher.name: matcher.id for matcher in other.labels}
        for label in self.labels:
            if label.id != (label_id := labels.get(label.name, label.id)):
                label.id = label_id
                changed = True

        prices, _ = other.make_price_indicators()
        for price in self.prices:
            key, _ = self._get_price_indicator(price)
            if price.id != (other_price := prices.get(key, price)).id:
                price.id = other_price.id
                changed = True

        discounts = {matcher.label: matcher.id for matcher in other.discounts}
        for discount in self.discounts:
            if discount.id != (
                discount_id := discounts.get(discount.label, discount.id)
            ):
                discount.id = discount_id
                changed = True

        for sub_range, other_range in zip(
            self.range, other.range, strict=False
        ):
            changed = sub_range.merge_ids(other_range) or changed

        return changed

    @property
    def has_patterns(self) -> bool:
        """
        Determine whether any of the label or discount matchers have regular
        expressions to match receipt product and discount labels against,
        rather than plain strings.
        """

        return any(label.is_pattern for label in self.labels) or any(
            discount.is_pattern for discount in self.discounts
        )

    @override
    def __repr__(self) -> str:
        weight = str(self.weight) if self.weight is not None else None
        volume = str(self.volume) if self.volume is not None else None
        sub_range = f", range={self.range!r}" if self.generic is None else ""
        return (
            f"Product(id={self.id!r}, shop={self.shop!r}, "
            f"labels={self.labels!r}, prices={self.prices!r}, "
            f"discounts={self.discounts!r}, brand={self.brand!r}, "
            f"description={self.description!r}, "
            f"category={self.category!r}, type={self.type!r}, "
            f"portions={self.portions!r}, weight={weight!r}, "
            f"volume={volume!r}, alcohol={self.alcohol!r}, "
            f"sku={self.sku!r}, gtin={self.gtin!r}{sub_range})"
        )


@final
class LabelMatch(Base, Match):  # pylint: disable=too-few-public-methods
    """
    Label model for a product matching string.
    """

    __tablename__ = "product_label_match"

    id: MappedColumn[int] = mapped_column(primary_key=True)
    product_id: MappedColumn[int] = mapped_column(
        ForeignKey(_PRODUCT_REF, ondelete="CASCADE")
    )
    product: Relationship[Product] = relationship(back_populates="labels")
    name: MappedColumn[str] = mapped_column()
    is_pattern: MappedColumn[bool] = mapped_column(default=False)

    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("product_id", "name"),
    )

    def equals(self, other: "LabelMatch") -> bool:
        """
        Check if the label matcher is the same as another.
        """

        return self.name == other.name

    @validates("name")
    def set_is_pattern(self, key: str, value: str) -> str:
        """
        Determine if the label name is a regular expression matcher.
        """

        if key != "name":
            raise KeyError("Expected name input")
        self.is_pattern = value.startswith("^")
        return value

    @override
    def __repr__(self) -> str:
        return repr(self.name)


@final
class PriceMatch(Base, Match):  # pylint: disable=too-few-public-methods
    """
    Price model for a product matching value, which may be part of a value range
    or time interval.
    """

    __tablename__ = "product_price_match"

    id: MappedColumn[int] = mapped_column(primary_key=True)
    product_id: MappedColumn[int] = mapped_column(
        ForeignKey(_PRODUCT_REF, ondelete="CASCADE")
    )
    product: Relationship[Product] = relationship(back_populates="prices")
    value: MappedColumn[Price] = mapped_column()
    indicator: MappedColumn[str | None] = mapped_column()

    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("product_id", "indicator"),
    )

    def equals(self, other: "PriceMatch") -> bool:
        """
        Check if the price matcher is the same as another.
        """

        return self.value == other.value and self.indicator == other.indicator

    @override
    def __repr__(self) -> str:
        return (
            str(self.value)
            if self.indicator is None
            else f"({self.indicator!r}, {self.value!s})"
        )


@final
class DiscountMatch(Base, Match):  # pylint: disable=too-few-public-methods
    """
    Discount label model for a product matching string.
    """

    __tablename__ = "product_discount_match"

    id: MappedColumn[int] = mapped_column(primary_key=True)
    product_id: MappedColumn[int] = mapped_column(
        ForeignKey(_PRODUCT_REF, ondelete="CASCADE")
    )
    product: Relationship[Product] = relationship(back_populates="discounts")
    label: MappedColumn[str] = mapped_column()
    is_pattern: MappedColumn[bool] = mapped_column(default=False)

    __table_args__: tuple[UniqueConstraint, ...] = (
        UniqueConstraint("product_id", "label"),
    )

    def equals(self, other: "DiscountMatch") -> bool:
        """
        Check if the discount matcher is the same as another.
        """

        return self.label == other.label

    @validates("label")
    def set_is_pattern(self, key: str, value: str) -> str:
        """
        Determine if the discount label is a regular expression matcher.
        """

        if key != "label":
            raise KeyError("Expected label input")
        self.is_pattern = value.startswith("^")
        return value

    @override
    def __repr__(self) -> str:
        return repr(self.label)
