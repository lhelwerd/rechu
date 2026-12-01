"""
Tests for products matching metadata file handling.
"""

import unittest
from io import StringIO
from itertools import zip_longest
from pathlib import Path
from typing import Required, cast, final

import yaml
from typing_extensions import TypedDict, override

from rechu.io.products import ProductsReader, ProductsWriter
from rechu.models.base import GTIN, Price, Quantity
from rechu.models.product import DiscountMatch, LabelMatch, PriceMatch, Product


class _ProductData(TypedDict, total=False):
    shop: Required[str]
    labels: list[str]
    prices: list[Price] | dict[str, Price]
    bonuses: list[str]
    category: str | None
    type: str | None
    description: str
    portions: int
    weight: Quantity
    sku: str
    gtin: GTIN
    range: list["_ProductData"]


class _Products(TypedDict, total=False):
    shop: Required[str]
    products: Required[list[_ProductData]]


EXPECTED: list[_ProductData] = [
    {
        "shop": "id",
        "labels": ["weigh"],
        "category": "vegetables",
        "type": "broccoli",
    },
    {
        "shop": "id",
        "labels": ["due"],
        "prices": {"minimum": Price("0.89"), "maximum": Price("0.99")},
        "category": "bread",
        "portions": 22,
        "weight": Quantity("150g"),
        "gtin": GTIN(1234567890123),
    },
    {
        "shop": "id",
        "prices": [Price("2.00"), Price("2.50"), Price("3.00")],
        "bonuses": ["disco"],
        "type": "chocolate",
        "sku": "abc123",
        "range": [
            {
                "shop": "id",
                "prices": [Price("2.00")],
                "bonuses": [],
                "description": "Small",
                "sku": "abc123s",
            },
            {
                "shop": "id",
                "prices": [Price("2.50")],
                "description": "Medium size",
                "sku": "abc123-m",
            },
        ],
    },
]


@final
class ProductsReaderTest(unittest.TestCase):
    """
    Tests for products metadata file reader.
    """

    def _check_product(self, product: Product, expected: _ProductData) -> None:
        self.assertEqual(product.shop, expected["shop"])

        labels = expected.get("labels", [])
        self.assertEqual(len(product.labels), len(labels))
        for label, matcher in zip(product.labels, labels, strict=True):
            self.assertEqual(label.name, matcher)

        prices = expected.get("prices", {})
        self.assertEqual(len(product.prices), len(prices))
        if isinstance(prices, dict):
            for price, (key, value) in zip(
                product.prices, prices.items(), strict=True
            ):
                self.assertEqual(price.value, value)
                self.assertEqual(price.indicator, key)
        else:
            for price, value in zip(product.prices, prices, strict=True):
                self.assertEqual(price.value, value)
                self.assertIsNone(price.indicator)

        bonuses = expected.get("bonuses", [])
        self.assertEqual(len(product.discounts), len(bonuses))
        for discount, bonus in zip(product.discounts, bonuses, strict=True):
            self.assertEqual(discount.label, bonus)

        self.assertEqual(product.category, expected.get("category"))
        self.assertEqual(product.type, expected.get("type"))
        self.assertEqual(product.description, expected.get("description"))
        self.assertEqual(product.portions, expected.get("portions"))
        self.assertEqual(product.weight, expected.get("weight"))
        self.assertEqual(product.sku, expected.get("sku"))
        self.assertEqual(product.gtin, expected.get("gtin"))

    def _check_product_range(
        self, product: Product, expected: _ProductData
    ) -> None:
        expected_range = expected.get("range", [])
        self.assertEqual(len(product.range), len(expected_range))
        for sub, (sub_product, sub_expected) in enumerate(
            zip(product.range, expected_range, strict=True)
        ):
            with self.subTest(sub_product=sub):
                combined = expected.copy()
                combined.update(sub_expected)
                _ = combined.pop("range")
                self._check_product(sub_product, combined)
                self.assertEqual(sub_product.range, [])

    def test_parse(self) -> None:
        """
        Test parsing an open file and yielding product models from it.
        """

        path = Path("samples/products-id.yml")
        with path.open("r", encoding="utf-8") as file:
            index = -1
            for index, product in enumerate(ProductsReader(path).parse(file)):
                with self.subTest(product=index):
                    self._check_product_range(product, EXPECTED[index])

            self.assertEqual(index, len(EXPECTED) - 1)

    def test_parse_invalid(self) -> None:
        """
        Test parsing an open file and raising type errors from it.
        """

        tests = [
            ("number.yml", "File '.*' does not contain .*dict"),
            ("products.yml", "File '.*' is missing 'products'"),
            ("products-number.yml", "File '.*' is missing 'products' list"),
            ("product-other.yml", "Product is not a mapping: 45"),
            ("product-shop.yml", "A shop must be provided for product"),
        ]

        for filename, pattern in tests:
            with self.subTest(filename=filename):
                path = Path("samples/invalid-products") / filename
                reader = ProductsReader(path)
                with path.open("r", encoding="utf-8") as file:
                    with self.assertRaisesRegex(TypeError, pattern):
                        self.assertIsNone(next(reader.parse(file)))

    def test_parse_gtin_octal(self) -> None:
        """
        Test parsing an open file with GTIN values that look like octals.
        """

        path = Path("samples/product-gtin-octal.yml")
        with path.open("r", encoding="utf-8") as file:
            products = list(ProductsReader(path).parse(file))
            self.assertEqual(len(products), 2)
            self.assertEqual(products[0].gtin, GTIN(555555_555555))
            self.assertEqual(products[1].gtin, GTIN(int("12345671234567", 8)))

    def test_parse_duplicate(self) -> None:
        """
        Test parsing an open file with duplicate matchers.
        """

        path = Path("samples/product-duplicate.yml")
        with path.open("r", encoding="utf-8") as file:
            index = -1
            for index, product in enumerate(ProductsReader(path).parse(file)):
                with self.subTest(product=index):
                    self._check_product_range(product, EXPECTED[index])

            self.assertEqual(index, len(EXPECTED) - 1)


@final
class ProductsWriterTest(unittest.TestCase):
    """
    Tests for products metadata file writer.
    """

    @override
    def setUp(self) -> None:
        self.path = Path("samples/products-id.yml")
        self.models = (
            Product(
                shop="id",
                labels=[LabelMatch(name="weigh")],
                category="vegetables",
                type="broccoli",
            ),
            Product(
                shop="id",
                labels=[LabelMatch(name="due")],
                prices=[
                    PriceMatch(value=Price("0.89"), indicator="minimum"),
                    PriceMatch(value=Price("0.99"), indicator="maximum"),
                ],
                category="bread",
                portions=22,
                weight=Quantity("150g"),
                gtin=GTIN(1234567890123),
            ),
            Product(
                shop="id",
                prices=[
                    PriceMatch(value=Price("2.00")),
                    PriceMatch(value=Price("2.50")),
                    PriceMatch(value=Price("3.00")),
                ],
                discounts=[DiscountMatch(label="disco")],
                type="chocolate",
                sku="abc123",
                range=[
                    Product(
                        shop="id",
                        prices=[PriceMatch(value=Price("2.00"))],
                        discounts=[],
                        description="Small",
                        type="chocolate",
                        sku="abc123s",
                    ),
                    Product(
                        shop="id",
                        prices=[PriceMatch(value=Price("2.50"))],
                        discounts=[DiscountMatch(label="disco")],
                        description="Medium size",
                        type="chocolate",
                        sku="abc123-m",
                    ),
                ],
            ),
        )

    def _check_product(
        self, actual_product: _ProductData, product: _ProductData
    ) -> None:
        self.assertNotIn("shop", actual_product)

        self.assertEqual(
            actual_product.get("labels", []), product.get("labels", [])
        )

        actual_prices = actual_product.get("prices", {})
        prices = product.get("prices", {})
        self.assertEqual(len(actual_prices), len(prices))
        self.assertEqual(type(actual_prices), type(prices))
        if isinstance(prices, dict):
            if not isinstance(actual_prices, dict):  # pragma: no cover
                self.fail("Type unexpectedly not a dict")
            for (end, price), (key, value) in zip(
                actual_prices.items(), prices.items(), strict=True
            ):
                self.assertEqual(end, key)
                self.assertEqual(price, float(value))
        else:
            if not isinstance(actual_prices, list):  # pragma: no cover
                self.fail("Type unexpectedly not a list")
            for price, value in zip(actual_prices, prices, strict=True):
                self.assertEqual(price, float(value))

        self.assertEqual(
            actual_product.get("bonuses", []), product.get("bonuses", [])
        )

        self.assertEqual(
            actual_product.get("category"), product.get("category")
        )
        self.assertEqual(actual_product.get("type"), product.get("type"))
        self.assertEqual(
            actual_product.get("description"), product.get("description")
        )
        self.assertEqual(
            actual_product.get("portions"), product.get("portions")
        )
        if "weight" not in actual_product:
            self.assertNotIn("weight", product)
        else:
            self.assertEqual(
                Quantity(actual_product["weight"]), product.get("weight")
            )
        self.assertEqual(actual_product.get("sku"), product.get("sku"))
        if "gtin" not in actual_product:
            self.assertNotIn("gtin", product)
        else:
            self.assertEqual(GTIN(actual_product["gtin"]), product.get("gtin"))

    def test_serialize(self) -> None:
        """
        Test writing a serialized variant of models to an open file.
        """

        writer = ProductsWriter(self.path, self.models)
        file = StringIO()
        writer.serialize(file)

        _ = file.seek(0)
        actual = cast(_Products, yaml.safe_load("\n".join(file.readlines())))

        self.assertEqual(actual["shop"], "id")
        self.assertEqual(len(actual["products"]), len(EXPECTED))
        for index, product in enumerate(EXPECTED):
            with self.subTest(product=index):
                actual_product = actual["products"][index]
                self._check_product(actual_product, product)
                if "range" not in actual_product:
                    self.assertNotIn("range", product)
                else:
                    self.assertEqual(
                        len(actual_product["range"]),
                        len(product.get("range", [])),
                    )
                    for sub_actual, sub_product in zip(
                        actual_product["range"],
                        product.get("range", []),
                        strict=True,
                    ):
                        self._check_product(sub_actual, sub_product)
                        self.assertNotIn("range", sub_actual)

    def test_serialize_roundtrip(self) -> None:
        """
        Test writing a serialized variant of models to an open file and
        checking its serialization format.
        """

        writer = ProductsWriter(self.path, self.models)
        file = StringIO()
        writer.serialize(file)
        _ = file.seek(0)
        lines = file.readlines()

        # Serialization should look the same way, including price precisions
        # and GTIN number format.
        with self.path.open("r", encoding="utf-8") as original_file:
            for line, (original, new) in enumerate(
                zip_longest(original_file, lines)
            ):
                with self.subTest(line=line):
                    self.assertEqual(original, new)

    def test_serialize_common(self) -> None:
        """
        Test writing a serialized variant of models with common attributes to
        an open file.
        """

        # Writing models with more common attributes
        for model in self.models:
            model.type = "foo"

        writer = ProductsWriter(self.path, self.models)
        file = StringIO()
        writer.serialize(file)

        _ = file.seek(0)
        actual = cast(_Products, yaml.safe_load("\n".join(file.readlines())))
        self.assertEqual(actual.get("type"), "foo")

    def test_serialize_common_not_shared(self) -> None:
        """
        Test writing a serialized variant of models with common attributes but
        no shared fields to an open file.
        """

        for model in self.models:
            model.type = "foo"

        # If the common attribute is not in the shared fields, then it is added
        # to the models themselves.
        writer = ProductsWriter(self.path, self.models, shared_fields=())
        file = StringIO()
        writer.serialize(file)

        _ = file.seek(0)
        actual = cast(_Products, yaml.safe_load("\n".join(file.readlines())))
        self.assertNotIn("shop", actual)
        self.assertNotIn("type", actual)
        for index, product in enumerate(actual["products"]):
            with self.subTest(index=index):
                self.assertEqual(product["shop"], "id")
                self.assertEqual(product.get("type"), "foo")

    def test_serialize_invalid(self) -> None:
        """
        Test writing a serialized variant of invalid models to an open file.
        """

        writer = ProductsWriter(self.path, [])
        file = StringIO()
        with self.assertRaisesRegex(
            ValueError, "Not all products are from the same shop"
        ):
            writer.serialize(file)

        writer = ProductsWriter(
            self.path, (*self.models, self.models[-1].range[-1])
        )

        with self.assertRaisesRegex(
            ValueError, "Product .* is not generic but range"
        ):
            writer.serialize(file)

        self.models[-1].prices[0].indicator = "oops"
        writer = ProductsWriter(self.path, self.models)

        with self.assertRaisesRegex(
            ValueError, "Not all price matchers have indicators"
        ):
            writer.serialize(file)
