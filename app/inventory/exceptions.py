"""
app/inventory/exceptions.py

Domain exceptions for inventory operations.
"""


class InventoryError(Exception):
    """Base exception for inventory domain errors."""
    pass


class InsufficientStockError(InventoryError):
    """Raised when an operation attempts to dispatch or transfer more stock than available."""
    def __init__(self, message: str = "Insufficient stock available."):
        super().__init__(message)


class WarehouseNotFoundError(InventoryError):
    """Raised when a warehouse is not found or inactive."""
    def __init__(self, message: str = "Warehouse not found or inactive."):
        super().__init__(message)


class ProductNotFoundError(InventoryError):
    """Raised when a product is not found or inactive."""
    def __init__(self, message: str = "Product not found or inactive."):
        super().__init__(message)


class BatchNotFoundError(InventoryError):
    """Raised when a specified batch is not found."""
    def __init__(self, message: str = "Product batch not found."):
        super().__init__(message)


class BatchExpiredError(InventoryError):
    """Raised when trying to dispatch stock from an expired batch."""
    def __init__(self, message: str = "Cannot dispatch stock from an expired batch."):
        super().__init__(message)


class DuplicateSKUError(InventoryError):
    """Raised when a SKU already exists for the tenant."""
    def __init__(self, message: str = "A product with this SKU already exists."):
        super().__init__(message)


class InvalidUOMError(InventoryError):
    """Raised when a requested unit of measure is invalid or has no conversion."""
    def __init__(self, message: str = "Invalid unit of measure conversion."):
        super().__init__(message)


class StockAdjustmentForbiddenError(InventoryError):
    """Raised when an adjustment or write-off violates business rules (e.g. missing reason)."""
    def __init__(self, message: str = "Stock adjustment requires a valid justification reason."):
        super().__init__(message)


class SupplierNotFoundError(InventoryError):
    """Raised when a specified supplier is not found or inactive."""
    def __init__(self, message: str = "Supplier not found or inactive."):
        super().__init__(message)


class PurchaseOrderNotFoundError(InventoryError):
    """Raised when a specified purchase order is not found."""
    def __init__(self, message: str = "Purchase order not found."):
        super().__init__(message)
