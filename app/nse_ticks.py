"""NSE equity tick sizes. Since 2025 the tick depends on the share price band:
below ₹250 -> ₹0.01, ₹250-1,000 -> ₹0.05, ₹1,000-5,000 -> ₹0.10, ₹5,000-10,000 -> ₹0.50,
₹10,000-20,000 -> ₹1.00, ₹20,000 and above -> ₹5.00. NSE assigns the band from the previous close;
the current price is used here, which differs only for a stock that crossed a band edge today."""
from decimal import ROUND_HALF_UP, Decimal

BANDS = ((250, '0.01'), (1000, '0.05'), (5000, '0.10'), (10000, '0.50'), (20000, '1.00'), (float('inf'), '5.00'))


def tick_size(price) -> Decimal:
    p = float(price)
    return next(Decimal(t) for limit, t in BANDS if p < limit)


def round_tick(price) -> float:
    """Nearest valid NSE price."""
    tick = tick_size(price)
    return float((Decimal(str(price)) / tick).quantize(Decimal('1'), ROUND_HALF_UP) * tick)


def on_tick(price) -> bool:
    return Decimal(str(price)) % tick_size(price) == 0
