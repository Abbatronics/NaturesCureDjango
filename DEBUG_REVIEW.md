# Nature's Cure store project — debugging review

## Scope and preservation

The original app names, URL prefixes, model structure, HTML page structure, CSS, and visual styling have been preserved. Corrections are limited to Python logic, URL routing, cart/checkout data flow, form handling, and the JavaScript that connected those features.

## Bugs found and corrected in this bundle

1. **The root URL rendered the wrong home view.** `config/urls.py` included `accounts.urls` at `/`, and that URLconf had its own `home` route. The root now calls `store.views.home`; existing `/store/...` routes remain available.
2. **The cart had two different sources of truth.** Product details wrote to `localStorage`, while the cart page read the Django session. Checkout also read `localStorage`. Items could therefore appear to be added but be missing from the cart or checkout. Product details, cart, and checkout now use the Django session cart API.
3. **Checkout trusted browser-supplied prices and product details.** A customer could alter prices, quantities, or product data in the browser. Checkout now re-reads products and prices from the database and calculates totals on the server.
4. **Order creation could fail on `product_id`.** Cart IDs were product slugs, but `OrderItem.product_id` is an integer field. Checkout now stores the actual database primary key.
5. **The product page bypassed the session cart.** Its add-to-cart function now calls the same API as the cart page.
6. **Clear cart removed only one item.** The clear button now calls the existing clear-cart endpoint.
7. **The checkout offered OPay, but the model did not list it as a payment method.** OPay has been added to the choices, with migration `0008_order_add_opay_payment_method.py`.
8. **Coupon start dates were ignored.** `Coupon.is_valid()` now checks `valid_from`, expiry, usage limit, and minimum spend using Decimal values.
9. **Fixed coupon discounts could exceed the subtotal.** The checkout calculation now caps discounts at the subtotal.
10. **Cart API input errors could raise server errors.** Invalid JSON, quantities, and item indexes now return JSON errors rather than uncaught exceptions.
11. **Cart mutation endpoints were CSRF-exempt.** CSRF protection is restored; storefront pages set the CSRF cookie for the existing JavaScript requests.
12. **International phone login could fail.** Phone comparison now strips formatting consistently, including the `+` prefix.
13. **The OTP flow kept the raw password in the session.** It now stores a password hash in the session. OTP generation uses a cryptographically secure random source, and failed email delivery cleans up the pending OTP/session values.
14. **The social adapter set an `is_verified` attribute that is not a field on the custom User model.** That ineffective assignment has been removed; allauth's own email verification model remains responsible for verification.
15. **Production host settings were overly broad.** `ALLOWED_HOSTS` is now read from the environment, with local development defaults. `DEBUG` parsing is case-insensitive, and GET-based logout has been disabled.

## Important items that could not be fully verified

The uploaded ZIP is not a complete runnable Django project. It does not contain the following files referenced by the uploaded code:

- `manage.py`
- `requirements.txt`
- `templates/base.html`
- `templates/home.html`
- `templates/dashboard.html`
- `templates/account/send_otp.html`
- `templates/account/verify_otp.html`

The existing templates under `store/templates/store/` extend `base.html`, and the views render the other missing templates. Those files are necessary to run the pages. They were not recreated because doing so would mean inventing or changing the layout you explicitly asked me to preserve.

## Remaining functional issues requiring a product decision or the missing files

- The Paystack, Flutterwave, OPay, and bank-transfer choices currently create an order marked `unpaid`; this code does not initiate or verify a gateway payment. Do not treat a selected “Pay Now” option as a completed payment.
- Product stock is not decremented or reserved when an order is placed. The project has both `Product.stock` and `ProductVariant.stock`; the intended source of stock truth needs to be confirmed before changing inventory behaviour.
- `image_search` is filename/keyword matching, not actual visual image recognition. The uploaded image's filename is used to form a text query.
- The uploaded ZIP does not include the shared/base templates, so JavaScript dependencies and CSRF cookie behaviour on those missing pages could not be inspected.

## Checks performed

- All supplied Python files compile successfully with Python's bytecode compiler.
- Inline JavaScript in the supplied store templates passes `node --check` after the cart/checkout corrections.
- A full Django `check`, migration check, and browser test could not be run in this environment: the ZIP contains a Windows virtual environment, while the review runtime does not have Django installed; additionally, the required templates and `manage.py` are absent.

## Applying the corrections

Copy the corrected files in this bundle over the matching files in your project. Then run:

```bash
python manage.py makemigrations store
python manage.py migrate
python manage.py check
python manage.py runserver
```

The supplied migration already adds the OPay choice. If your local database has not applied migration `0008`, run `python manage.py migrate`. Do not delete existing migrations or your database.

Before deploying, set a strong `SECRET_KEY`, `DEBUG=False`, and `ALLOWED_HOSTS` to your real domain(s) in your environment. Configure exactly one email transport mode: SSL (normally port 465) or TLS (normally port 587).
