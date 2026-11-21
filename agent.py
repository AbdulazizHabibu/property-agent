"""Validate flexible search preferences before querying live Haven listings."""
import math
from property_data import get_properties


def search_properties(area=None, bedrooms=None, max_price=None, listing_intent=None,
                      price_period=None, min_price=None, min_bedrooms=None,
                      location=None, city=None, state=None):
    filters = dict(area=area, location=location, city=city, state=state,
                   listing_intent=listing_intent, price_period=price_period,
                   min_price=min_price, max_price=max_price, min_bedrooms=min_bedrooms)
    for name in ("area", "location", "city", "state"):
        value = filters[name]
        if value is not None:
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{name} must be nonempty text or null.")
            filters[name] = value.strip()
    if listing_intent not in (None, "rent", "sale"):
        raise ValueError("Choose rent or sale, or leave intent unspecified.")
    if price_period not in (None, "monthly", "annual", "one_time"):
        raise ValueError("Choose monthly, annual, or one_time.")
    if listing_intent == "sale":
        if price_period not in (None, "one_time"):
            raise ValueError("Sale prices must be one_time.")
        filters["price_period"] = "one_time"
    elif listing_intent == "rent" and price_period == "one_time":
        raise ValueError("Rent must be monthly or annual.")
    for name, value in (("bedrooms", bedrooms), ("min_bedrooms", min_bedrooms)):
        if value is not None and (type(value) is not int or value < 0):
            raise ValueError(f"{name} must be a nonnegative whole number or null.")
    if bedrooms is not None and min_bedrooms is not None:
        raise ValueError("Specify exact bedrooms or minimum bedrooms, not both.")
    for name in ("min_price", "max_price"):
        value = filters[name]
        if value is not None and (type(value) not in (int, float) or not math.isfinite(value) or value < 0):
            raise ValueError(f"{name} must be a nonnegative number or null.")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValueError("Minimum price cannot exceed maximum price.")
    # Do not compare a budget against unrelated monthly, annual and sale prices.
    if min_price is not None or max_price is not None:
        if listing_intent is None:
            raise ValueError("Would you like to rent or buy?")
        if listing_intent == "rent" and price_period is None:
            raise ValueError("Is that rental budget per month or per year?")
    if bedrooms is not None:
        filters["min_bedrooms"] = bedrooms
    rows = get_properties(**filters)
    matches = []
    for row in rows:
        if not row["available"] or row["currency"] != "NGN":
            continue
        if bedrooms is not None and row["bedrooms"] != bedrooms:
            continue
        if filters["min_bedrooms"] is not None and row["bedrooms"] < filters["min_bedrooms"]:
            continue
        if listing_intent is not None and row["listing_intent"] != listing_intent:
            continue
        if filters["price_period"] is not None and row["price_period"] != filters["price_period"]:
            continue
        if min_price is not None and row["price"] < min_price:
            continue
        if max_price is not None and row["price"] > max_price:
            continue
        matches.append(row)
    return matches


if __name__ == "__main__":
    from chat import main
    main()
