"""Order domain services and real-time event broker."""

from backend.app.services.orders.realtime import OrderEventBroker
from backend.app.services.orders.service import (
    InvalidOrderTransitionError,
    OrderAuthError,
    OrderForbiddenError,
    OrderItemInput,
    OrderItemStatus,
    OrderNotFoundError,
    OrderStatus,
    OrderValidationError,
    close_order,
    create_public_order,
    get_active_table_order,
    list_restaurant_orders,
    normalize_table_key,
    serialize_chef_order,
    serialize_owner_order,
    transition_kitchen_order,
    transition_kitchen_order_item,
)

__all__ = [
    "InvalidOrderTransitionError",
    "OrderAuthError",
    "OrderEventBroker",
    "OrderForbiddenError",
    "OrderItemInput",
    "OrderItemStatus",
    "OrderNotFoundError",
    "OrderStatus",
    "OrderValidationError",
    "close_order",
    "create_public_order",
    "get_active_table_order",
    "list_restaurant_orders",
    "normalize_table_key",
    "serialize_chef_order",
    "serialize_owner_order",
    "transition_kitchen_order",
    "transition_kitchen_order_item",
]
