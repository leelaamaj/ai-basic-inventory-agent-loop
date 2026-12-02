import csv
import os
from contextlib import contextmanager
from decimal import Decimal
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from fcntl import LOCK_EX, flock


@contextmanager
def file_lock(path: Path):
    """Lock a sibling file so replacing the data file keeps the lock valid."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(f"{path.name}.lock").open("a") as lock:
        flock(lock, LOCK_EX)
        yield


class ProductNotFound(Exception):
    pass


class InventoryConflict(Exception):
    pass


class Inventory:
    fields = ("id", "name", "quantity", "unit")

    def __init__(self, path: Path):
        self.path = path

    def _read(self):
        if not self.path.exists():
            return []
        with self.path.open(encoding="utf-8", newline="") as file:
            return [
                {**row, "id": int(row["id"]), "quantity": float(row["quantity"])}
                for row in csv.DictReader(file)
            ]

    def _write(self, products):
        temporary = None
        try:
            with NamedTemporaryFile(
                mode="w", dir=self.path.parent, encoding="utf-8", newline="", delete=False
            ) as file:
                temporary = Path(file.name)
                writer = csv.DictWriter(file, fieldnames=self.fields)
                writer.writeheader()
                writer.writerows(products)
                file.flush()
                os.fsync(file.fileno())
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def list(self):
        with file_lock(self.path):
            return self._read()

    def add(self, product):
        with file_lock(self.path):
            products = self._read()
            if any(row["name"].casefold() == product["name"].casefold() for row in products):
                raise InventoryConflict(f'A product named {product["name"]} already exists.')
            product = {"id": max((row["id"] for row in products), default=0) + 1, **product}
            products.append(product)
            self._write(products)
            return product

    def adjust(self, product_id, delta):
        with file_lock(self.path):
            products = self._read()
            product = next((row for row in products if row["id"] == product_id), None)
            if product is None:
                raise ProductNotFound(f"Product {product_id} does not exist.")
            quantity = Decimal(str(product["quantity"])) + Decimal(str(delta))
            if quantity < 0:
                raise InventoryConflict(f'Insufficient stock for {product["name"]}.')
            new_quantity = float(quantity)
            if not isfinite(new_quantity):
                raise InventoryConflict("The resulting quantity is too large.")
            product["quantity"] = new_quantity
            self._write(products)
            return product
