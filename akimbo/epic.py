"""Epic Games integration via legendary CLI."""

import json
from pathlib import Path
import subprocess
import sys
from typing import Any

import requests

from .display import COLORS, log_verbose
from .models import Game


_GRAPHQL_ENDPOINTS = [
    "https://store.epicgames.com/graphql",
    "https://www.epicgames.com/graphql",
    "https://graphql.epicgames.com/graphql",
]

def get_owned_games() -> list[Game]:
    """Use `legendary list-games --json` to get Epic library."""
    c = COLORS
    try:
        result = subprocess.run(
            ["legendary", "list-games", "--json"],
            capture_output=True,
            text=True,
            check=True,
        )
    except FileNotFoundError:
        print(
            f"{c['red']}ERROR:{c['reset']} `legendary` not found.\n"
            "  pip install legendary-gl\n"
            "  legendary auth"
        )
        sys.exit(1)
    except subprocess.CalledProcessError as e:
        print(f"{c['red']}ERROR running legendary:{c['reset']} {e.stderr}")
        sys.exit(1)

    data = json.loads(result.stdout)
    return [
        Game(
            title=g.get("title", g.get("app_title", "Unknown")),
            source="epic",
            app_id=g.get("app_name", ""),
        )
        for g in data
    ]



def _get_legendary_auth() -> dict[str, Any] | None:
    user_json = Path.home() / ".config" / "legendary" / "user.json"
    if not user_json.exists():
        return None
    try:
        with open(user_json, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _extract_access_token(auth: dict[str, Any]) -> str | None:
    # common locations/keys
    for key in ("access_token", "token", "oauth_token"):
        tok = auth.get(key)
        if isinstance(tok, str) and tok:
            return tok

    oauth = auth.get("oauth")
    if isinstance(oauth, dict):
        tok = oauth.get("access_token")
        if isinstance(tok, str) and tok:
            return tok

    return None


# Full wishlist (all items). Epic's getWishlist does not use $country.
WISHLIST_ITEMS_QUERY = """
query getWishlist($locale: String, $start: Int, $count: Int) {
  Wishlist {
    wishlistItems(start: $start, count: $count) {
      elements {
        offerId
        namespace
        offer(locale: $locale) {
          title
          id
          namespace
        }
      }
    }
  }
}
"""

# Toast: items on sale or with release-cycle updates (exact query from store).
# Persisted query hash sent in extensions so the API accepts the request.
WISHLIST_TOAST_QUERY = """
query getWishlistToast($country: String!, $locale: String) {
  Wishlist {
    wishlistToast {
      offers {
        releaseCycle {
          namespace
          offerId
          currentStatus
          previousStatus
          offer(locale: $locale) {
            productSlug
            urlSlug
            title
            id
            namespace
            offerType
            expiryDate
            status
            isCodeRedemptionOnly
            description
            effectiveDate
            pcReleaseDate
            releaseDate
            prePurchase
            keyImages {
              type
              url
            }
            seller {
              id
              name
            }
            productSlug
            urlSlug
            items {
              id
              namespace
            }
            customAttributes {
              key
              value
            }
            developerDisplayName
            publisherDisplayName
            catalogNs {
              mappings(pageType: "productHome") {
                pageSlug
                pageType
              }
            }
            offerMappings {
              pageSlug
              pageType
            }
            categories {
              path
            }
            tags {
              id
              groupName
              name
            }
            price(country: $country) {
              totalPrice {
                discountPrice
                originalPrice
                voucherDiscount
                discount
                fmtPrice(locale: $locale) {
                  originalPrice
                  discountPrice
                  intermediatePrice
                }
                currencyCode
                currencyInfo {
                  decimals
                  symbol
                }
              }
              lineOffers {
                appliedRules {
                  id
                  endDate
                }
              }
            }
          }
        }
        onSale {
          namespace
          offerId
          promotionRuleId
          saleExpirationDate
          offer(locale: $locale) {
            productSlug
            urlSlug
            title
            id
            namespace
            offerType
            expiryDate
            status
            isCodeRedemptionOnly
            description
            effectiveDate
            pcReleaseDate
            releaseDate
            prePurchase
            keyImages {
              type
              url
            }
            seller {
              id
              name
            }
            productSlug
            urlSlug
            items {
              id
              namespace
            }
            customAttributes {
              key
              value
            }
            developerDisplayName
            publisherDisplayName
            catalogNs {
              mappings(pageType: "productHome") {
                pageSlug
                pageType
              }
            }
            offerMappings {
              pageSlug
              pageType
            }
            categories {
              path
            }
            tags {
              id
              groupName
              name
            }
            price(country: $country) {
              totalPrice {
                discountPrice
                originalPrice
                voucherDiscount
                discount
                fmtPrice(locale: $locale) {
                  originalPrice
                  discountPrice
                  intermediatePrice
                }
                currencyCode
                currencyInfo {
                  decimals
                  symbol
                }
              }
              lineOffers {
                appliedRules {
                  id
                  endDate
                }
              }
            }
          }
        }
      }
    }
  }
}
"""


def get_wishlist(country: str = "US", locale: str = "en-US") -> list[Game]:
    """
    Fetch Epic wishlist via Epic Store GraphQL (getWishlistToast) using Legendary's token.
    Returns Game(title=offer.title, source="epic", app_id=offerId).
    """
    c = COLORS

    auth = _get_legendary_auth() or {}
    token = _extract_access_token(auth)

    if not token:
        log_verbose(
            f"  {c['yellow']}NOTE:{c['reset']} No Epic auth token found. "
            f"Run `legendary auth` first. Skipping Epic wishlist.\n"
        )
        return []

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "Mozilla/5.0 (X11; Linux x86_64; rv:133.0) Gecko/20100101 Firefox/133.0",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://store.epicgames.com",
        "Referer": "https://store.epicgames.com/",
        "Cookie": f"EPIC_BEARER_TOKEN={token}",
    }

    def _log_epic(label: str, *parts: str) -> None:
        """Print Epic API debug to stderr when debug is enabled."""
        for s in parts:
            log_verbose(f"  [Epic API] {label}: {s}", file=sys.stderr)

    def _post(
        payload: dict,
    ) -> tuple[dict | None, Exception | None, str | None]:
        op = payload.get("operationName", "?")
        vars_str = json.dumps(payload.get("variables", {}), sort_keys=True)
        has_ext = "extensions" in payload
        _log_epic("REQUEST", f"operationName={op} variables={vars_str} extensions={has_ext}")
        last_err: Exception | None = None
        for endpoint in _GRAPHQL_ENDPOINTS:
            try:
                r = requests.post(
                    endpoint,
                    json=payload,
                    headers=headers,
                    timeout=20,
                )
                try:
                    body = r.json()
                    body_str = json.dumps(body, indent=2)
                except Exception:
                    body_str = r.text or "(empty)"
                    body = None
                _log_epic("RESPONSE", f"url={endpoint} status={r.status_code}")
                _log_epic("BODY", body_str[:4000] + ("…" if len(body_str) > 4000 else ""))
                if r.status_code == 404:
                    continue
                r.raise_for_status()
                return (body if body is not None else r.json()), None, endpoint
            except requests.HTTPError as e:
                last_err = e
                if e.response is not None:
                    try:
                        _log_epic("ERROR BODY", json.dumps(e.response.json(), indent=2))
                    except Exception:
                        _log_epic("ERROR TEXT", (e.response.text or "")[:2000])
                if e.response is not None and e.response.status_code == 400:
                    return None, e, endpoint
            except Exception as e:
                last_err = e
                _log_epic("EXCEPTION", str(e))
        return None, last_err, None

    # 1) Try full wishlist (wishlistItems) — returns all items
    start = 0
    count = 100
    out: list[Game] = []
    while True:
        payload = {
            "operationName": "getWishlist",
            "query": WISHLIST_ITEMS_QUERY,
            "variables": {
                "locale": locale,
                "start": start,
                "count": count,
            },
        }
        data, err, used_endpoint = _post(payload)
        if data is None:
            break
        if isinstance(data.get("errors"), list) and data["errors"]:
            break  # e.g. "Field 'wishlistItems' doesn't exist" -> try toast
        elements = (
            data.get("data", {})
            .get("Wishlist", {})
            .get("wishlistItems", {})
            .get("elements", [])
        )
        if not elements:
            break
        for el in elements:
            offer = el.get("offer") or {}
            title = offer.get("title") or "Unknown"
            offer_id = el.get("offerId") or offer.get("id") or ""
            out.append(Game(title=title, source="epic", app_id=str(offer_id)))
        if len(elements) < count:
            break
        start += count

    # 2) If full list not available, use toast (on-sale / release-cycle only)
    if not out:
        # Send full query only; persistedQuery hash never matches Epic's stored hash
        payload = {
            "operationName": "getWishlistToast",
            "query": WISHLIST_TOAST_QUERY,
            "variables": {"country": country, "locale": locale},
        }
        data, err, used_endpoint = _post(payload)
        if data is None:
            err_msg = str(err) if err else "Unknown error"
            if err is not None and getattr(err, "response", None) is not None:
                try:
                    body = err.response.text
                    if body and len(body) < 500:
                        err_msg = f"{err_msg} — {body}"
                except Exception:
                    pass
            log_verbose(
                f"  {c['yellow']}NOTE:{c['reset']} Could not fetch "
                f"Epic wishlist: {err_msg}. Skipping.\n"
            )
            return []
        if isinstance(data.get("errors"), list) and data["errors"]:
            msg = data["errors"][0].get("message", "Unknown GraphQL error")
            log_verbose(
                f"  {c['yellow']}NOTE:{c['reset']} Epic wishlist GraphQL error "
                f"from {used_endpoint}: {msg}. Skipping.\n"
            )
            return []
        offers_root = (
            data.get("data", {})
            .get("Wishlist", {})
            .get("wishlistToast", {})
            .get("offers", {})
        )
        release_cycle = offers_root.get("releaseCycle") or []
        on_sale = offers_root.get("onSale") or []
        seen: set[str] = set()
        for el in release_cycle + on_sale:
            offer_id = el.get("offerId") or ""
            if not offer_id or offer_id in seen:
                continue
            seen.add(offer_id)
            offer = el.get("offer") or {}
            title = offer.get("title") or "Unknown"
            out.append(Game(title=title, source="epic", app_id=str(offer_id)))

    if not out:
        log_verbose(
            f"  {c['yellow']}NOTE:{c['reset']} Epic wishlist is empty or the API returned no items. "
            "Epic only exposes on-sale/release-cycle items via GraphQL.\n"
        )
    else:
        log_verbose(f"  {c['green']}Epic wishlist ({len(out)}):{c['reset']}")
        for g in out:
            log_verbose(f"    · {g.title}")
        log_verbose()
    return out