# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/)
and we adhere to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.0.4] - 2026-12-01

### Added

- Some subcommands now exit with a non-zero status code in exceptional cases: 
  the `config` subcommand if a missing key or section is requested or if 
  a section is requested, but only a configuration key with that name exists; 
  the `delete` subcommand if not all database entries or files were found and 
  deleted, unless the new `--force` argument is provided to squelch this; and 
  the `new` subcommand if a receipt at the target path or database entry already 
  exists, unless the new `--force` argument is provided to override the receipt.
- Support for Python 3.15 added.

### Changed

- Discard newly created product metadata in `new` subcommand when the receipt 
  product item associated with it is canceled with `!`.
- SQLAchemy 2.1 is now used with the psycopg (version 3) library instead of 
  psycopg2, which may need a different database connection URI 
  (`postgresql+psycopg://` instead of `postgresql+psycopg2://`).

### Fixed

- Product metadata that is being created with duplicate matchers (label names, 
  prices with the same indicator or value and discount labels) no longer cause 
  constraint violations
- Avoid errors when products with clashing matchers (labels/prices/discounts) or 
  identifiers are read from the YAML inventory files to update the database, 
  which could also lead to deleting some of the candidate products from the 
  database in the `read` subcommand.
- Avoid database conflict when product metadata was merged and edited.
- Avoid error when editing product metadata to remove a range, and return to the 
  generic product if the removed range product was being created.
- Avoid reading bare numbers with leading zeroes and no 8 or 9 in YAML product 
  inventories as octal numbers, to support writing GTIN in this way.
- GTIN from YAML product inventories is validated using the final check digit; 
  if invalid, an attempt is made to correct octal conversion for the former but 
  otherwise left untouched.

## [0.0.3] - 2026-05-15

### Changed

- Display which products are being updated and deleted when a change to the 
  products inventory is detected at the start of the `new` subcommand.
- Allow product metadata range to be created or updated when the parent generic 
  product or sibling range products match, but only when the range product also
  matches but is simply overshadowed by its siblings.
- Allow product metadata review and edit after all receipt products are matched
  and the `--more` argument was not used for the `new` subcommand.
- Indicate if pending product metadata that is not matching any products on the 
  receipt and is thus going to be lost after an edit, match or write in the 
  `new` subcommand, using YAML format.
- Allow product metadata price matchers to only match product items on receipts 
  from a specific year and month combination, by formatting the year and month 
  in the indicator with a dash in between.
- Allow product metadata label and discount matchers to contain regular 
  expressions starting with a caret (`^`) which matches product items no other 
  metadata matches.
- Allow product metadata to match when it has just one of the price matchers 
  with minimum/maximum interval end indicators, making it match all receipt 
  products with prices from or until the bound, respectively.
- Merge product metadata with price matchers with and without indicators by 
  turning a price without indicator into one with indicators based on the other 
  product's indicators and combining minimum/maximum intervals.

### Fixed

- Avoid committing modifications to the database when an exception occurs, and 
  instead rollback any transactions.
- Correct saving products to database when they are based on an existing product 
  and then edited in `new` subcommand, including when a range product is edited.
- Edited existing products are no longer lost during matching to receipt items 
  due to overshadows of existing products in `new` subcommand.
- Do not lose changes to existing product metadata in `new` subcommand.
- Do not lose pending product metadata where a range product matches after edit 
  of receipt in `new` subcommand.
- Do not lose pending product metadata after edit of multiple products in `new` 
  subcommand.
- Avoid using a range product metadata for augmentation if we initially 
  indicate we select the generic product.
- Avoid conflict with existing product metadata when splitting range products
- Create directories when writing receipt/metadata files in `new` subcommand.
- Correct spaces between options in meta prompt of `new` subcommand.
- Update suggestions for indicators and prices from products added to the 
  receipt for meta step of `new` subcommand.

## [0.0.2] - 2025-11-15

### Added

- Support for Python 3.14 added.
- Shop inventory metadata added.
- Shop metadata definition for discrete discount indicators allows for more 
  matches with discounted products.
- Mention how many product items have been matched with discounts and product 
  metadata during their respective steps in `new` subcommand.
- Mention total price and discount of receipt in `new` subcommand.
- String representations for global tride item numbers (GTIN) added.

### Changed

- Cancel adding product item in `new` subcommand during label, price or 
  discount indicator input, similar to discount items and product metadata. 
  When an existing product was matched, then a cancel allows creating fresh 
  metadata.
- Do not display metadata matching status of previous product item in `new` 
  subcommand if reaching the product step from the menu.
- Limit addition of discounts and product metadata in `new` subcommand unless 
  `--more` argument is used, while accepting more specific metadata when there 
  are multiple or partial matches.
- Suggestions for discounted products are filtered when they have been used in 
  `new` subcommand unless `--more` argument is used.
- Augment, deduplicate or split off existing product metadata fields during 
  `new` subcommand.
- Show the generic product when the metadata view substep is used in the `new` 
  subcommand.
- Display all prepared product metadata when the view step is used multiple 
  times in the `new` subcommand.
- Edit all prepared product metadata when the edit substep is used for the meta 
  step from the menu of the `new` subcommand, matching all with the products on 
  the receipt.
- Product metadata fields and substeps like view, edit, range and split are now 
  autocompleted when a prefix is unput during the `new` subcommand, with 
  preference for substeps when available in context and mentioned in prompt.

### Removed

- Support for Python 3.9 dropped.

### Fixed

- Load products with generic and range fields with higher join depth.
- Avoid losing matched metadata for product items due to updates to products 
  without changes.
- Do not suggest to merge existing product with itself in `new` subcommand.
- Improve missing or invalid inventory files and invalid inputs for quantities 
  more gracefully.

## [0.0.1] - 2025-08-02

### Added

- Settings configuration generation through a subcommand added.
- Product inventory and receipt database dump through a subcommand added.
- Support for PostgreSQL added.
- Receipt file and database entry deletion through a subcommand added.
- Database migration support using Alembic through a subcommand added.
- Initial version with database schema creation and YAML file reading and 
  writing (interactive step-based with fallback menu) for database import of 
  receipts and product metadata with assortment specifiers of product ranges.

### Changed

- Read and new commands keep product metadata in sync between YAML files and 
  database inventories, thus they delete stale database entities as well.
- Prices of products on receipts are compared against prices in product 
  metadata after dividing the former by the amount of the item, if possible; 
  for quantities with units, the product item must have the normalized unit.
- Add cascade deletes for receipt products/discounts.

### Fixed

- Correct precision of prices during serialization

[Unreleased]: https://github.com/lhelwerd/rechu/compare/v0.0.4...HEAD
[0.0.4]: https://github.com/lhelwerd/rechu/releases/tag/v0.0.4
[0.0.3]: https://github.com/lhelwerd/rechu/releases/tag/v0.0.3
[0.0.2]: https://github.com/lhelwerd/rechu/releases/tag/v0.0.2
[0.0.1]: https://github.com/lhelwerd/rechu/releases/tag/v0.0.1
