"""Live Haven property access. No sample listings or offline fallback."""
import json
import math
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from config import get_haven_api_key

BASE_URL = "https://haven-rentals-api.onrender.com/api/v1/agent"


class PropertyAPIError(Exception):
    """Safe, user-facing error without credentials or raw server responses."""


class NoRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get_properties(**filters):
    key = get_haven_api_key()
    if not key:
        raise PropertyAPIError("Add HAVEN_AGENT_API_KEY to .env before searching live properties.")
    allowed = {"area", "location", "city", "state", "listing_intent", "price_period",
               "min_price", "max_price", "min_bedrooms"}
    if set(filters) - allowed:
        raise ValueError("Unsupported Haven search filter.")
    query = urlencode({"status": "available", **{
        name: value for name, value in filters.items() if value is not None
    }})
    request = Request(BASE_URL + "/properties?" + query,
                      headers={"X-Agent-API-Key": key, "Accept": "application/json"})
    try:
        with build_opener(NoRedirects()).open(request, timeout=60) as response:
            payload = json.load(response)
    except HTTPError as error:
        if error.code in (401, 403):
            raise PropertyAPIError("Haven denied access. Check the website key and properties:read permission.") from None
        raise PropertyAPIError(f"Haven property search failed (HTTP {error.code}). Please try again later.") from None
    except (URLError, TimeoutError, OSError):
        raise PropertyAPIError("Could not reach Haven. Please retry; no offline listings were used.") from None
    except (ValueError, UnicodeError):
        raise PropertyAPIError("Haven returned an unreadable property response.") from None
    if not isinstance(payload, dict) or payload.get("success") is not True or not isinstance(payload.get("data"), list):
        raise PropertyAPIError("Haven returned an unexpected property response format.")
    # The observed endpoint returns {success: true, data: [...]} without pagination.
    try:
        return [normalize_property(row) for row in payload["data"]]
    except (ValueError, TypeError, AttributeError, KeyError):
        raise PropertyAPIError("Haven returned a listing with missing or invalid fields; search could not be completed.") from None


def normalize_property(listing):
    """Translate database fields into the names used by our search and UI.

    Use explicit intent and period; missing legacy fields mean annual rentals.
    Only public listing facts are returned, not landlord or agent identifiers.
    Descriptions are omitted because some contradict the structured fields.
    """
    address = listing.get("address") or {}
    identifier = listing.get("_id", {})
    identifier = identifier.get("$oid") if isinstance(identifier, dict) else identifier
    rent = listing.get("valuation")
    intent = listing.get("listing_intent", "rent")
    period = listing.get("price_period", "one_time" if intent == "sale" else "annual")
    if intent not in ("rent", "sale") or (intent == "sale" and period != "one_time") or (intent == "rent" and period not in ("monthly", "annual")):
        raise ValueError("Invalid listing intent or price period.")
    bedrooms = listing.get("bedrooms")
    area = address.get("area", "").strip()
    if not identifier or not area:
        raise ValueError("A property is missing its ID or address area.")
    if type(rent) not in (int, float) or not math.isfinite(rent) or rent <= 0:
        raise ValueError(f"Property {identifier} needs a positive valuation.")
    if type(bedrooms) is not int or bedrooms < 0:
        raise ValueError(f"Property {identifier} has an invalid bedroom count.")
    formatted = address.get("formatted_address") or ", ".join(
        str(address[field]) for field in
        ("estate_name", "address_line", "area", "city", "state", "country")
        if address.get(field)
    )
    return {
        "id": str(identifier),
        "listing_kind": listing.get("listing_kind") if listing.get("listing_kind") in ("property", "house") else "property",
        "title": listing.get("name") or "Untitled property",
        "property_type": listing.get("type"),
        "area": area,
        "address": formatted,
        "bedrooms": bedrooms,
        "bathrooms": listing.get("bathrooms"),
        "price": rent,
        "listing_intent": intent,
        "price_period": period,
        "currency": listing.get("currency") or "NGN",
        "available": listing.get("status", "").strip().lower() == "available",
        "status": listing.get("status", "unknown"),
        "amenities": [item for item in (listing.get("amenities") or []) if item],
        "nearby_landmarks": [item for item in (listing.get("nearby_landmarks") or []) if item],
        "images": [item for item in (listing.get("images") or []) if item],
        "map_url": listing.get("map_url") or None,
    }


def format_price(property):
    suffix = {"monthly": "/ month", "annual": "/ year", "one_time": "purchase price"}
    return f"{property['currency']} {property['price']:,.0f} {suffix[property['price_period']]}"
